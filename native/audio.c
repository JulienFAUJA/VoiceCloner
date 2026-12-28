/* VoiceCloner CPU audio primitives. All caller buffers belong to Python.
 * The resampler uses only the public FFmpeg API, with an opaque context per clip.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <emmintrin.h>

#define EXPORT __declspec(dllexport)
#define MAX_BYTES (16u * 1024u * 1024u)

EXPORT unsigned vc_audio_abi(void) { return 3; }

typedef struct SwrContext SwrContext;
typedef struct {
    SwrContext *(*swr_alloc)(void);
    int (*swr_init)(SwrContext *);
    void (*swr_free)(SwrContext **);
    int (*swr_convert)(SwrContext *, uint8_t *const *, int, const uint8_t *const *, int);
    int (*av_opt_set)(void *, const char *, const char *, int);
} Resampler;

/* Resolve from the exact modules held alive by the caller. Never search PATH.
 * No mutable global function table, even when two workers enter concurrently.
 */
static int resolve(Resampler *api, HMODULE util, HMODULE swr) {
    if (!util || !swr) return 0;
#define LOAD(module, name) do { \
    FARPROC pointer = GetProcAddress(module, #name); \
    if (!pointer) return 0; \
    memcpy(&api->name, &pointer, sizeof(pointer)); \
} while (0)
    LOAD(util, av_opt_set);
    LOAD(swr, swr_alloc);
    LOAD(swr, swr_init);
    LOAD(swr, swr_free);
    LOAD(swr, swr_convert);
#undef LOAD
    return 1;
}

static int configure(const Resampler *api, SwrContext *s, unsigned channels,
                     unsigned source_rate, unsigned target_rate) {
    char source[12], target[12];
    snprintf(source, sizeof source, "%u", source_rate);
    snprintf(target, sizeof target, "%u", target_rate);
    return api->av_opt_set(s, "in_chlayout", channels == 1 ? "mono" : "stereo", 0) >= 0 &&
           api->av_opt_set(s, "out_chlayout", "mono", 0) >= 0 &&
           api->av_opt_set(s, "in_sample_rate", source, 0) >= 0 &&
           api->av_opt_set(s, "out_sample_rate", target, 0) >= 0 &&
           api->av_opt_set(s, "in_sample_fmt", "s16", 0) >= 0 &&
           api->av_opt_set(s, "out_sample_fmt", "s16", 0) >= 0 &&
           api->swr_init(s) >= 0;
}

/* Sizes are bytes on both sides of the ABI. A negative return discards the
 * entire clip. No partial data can reach the assembled reference on fallback.
 */
EXPORT int vc_resample(HMODULE util, HMODULE swr, const uint8_t *src, size_t bytes,
                       unsigned channels, unsigned rate, unsigned target_rate,
                       uint8_t *dst, size_t capacity) {
    if (!src || !dst || bytes == 0 || bytes > MAX_BYTES || capacity < 2 ||
        capacity > MAX_BYTES || capacity % 2 || (channels != 1 && channels != 2) ||
        bytes % (channels * 2) || rate < 8000 || rate > 192000 ||
        (target_rate != 16000 && target_rate != 24000)) return -1;
    Resampler api;
    if (!resolve(&api, util, swr)) return -1;
    SwrContext *s = api.swr_alloc();
    if (!s) return -1;
    int result = -1;
    if (!configure(&api, s, channels, rate, target_rate)) goto done;
    int room = (int)(capacity / 2);
    int frames = (int)(bytes / (2 * channels));
    int written = api.swr_convert(s, &dst, room, &src, frames);
    while (written >= 0 && written < room) {
        uint8_t *tail = dst + (size_t)written * 2;
        int extra = api.swr_convert(s, &tail, room - written, NULL, 0);
        if (extra < 0 || extra > room - written) break;
        if (!extra) {
            result = written * 2;
            break;
        }
        written += extra;
    }
done:
    api.swr_free(&s);
    return result;
}

/* SSE2 is baseline on Windows x64. Preserve NaN propagation of numpy.maximum.at.
 * Reduce contiguous runs belonging to one bin, including incomplete edge bins.
 */
static float maximum_abs(const float *samples, size_t count, float peak) {
    const __m128 sign = _mm_set1_ps(-0.0f);
    __m128 best = _mm_set1_ps(peak);
    __m128 missing = _mm_setzero_ps();
    if (isnan(peak)) return peak;
    while (count >= 4) {
        __m128 x = _mm_loadu_ps(samples);
        missing = _mm_or_ps(missing, _mm_cmpunord_ps(x, x));
        best = _mm_max_ps(best, _mm_andnot_ps(sign, x));
        samples += 4;
        count -= 4;
    }
    if (_mm_movemask_ps(missing)) return NAN;
    best = _mm_max_ps(best, _mm_movehl_ps(best, best));
    best = _mm_max_ss(best, _mm_shuffle_ps(best, best, 1));
    peak = _mm_cvtss_f32(best);
    for (size_t i = 0; i < count; ++i) {
        float sample = fabsf(samples[i]);
        if (isnan(sample) || sample > peak) peak = sample;
    }
    return peak;
}

/* For packed PCM16 only the extrema need conversion to float. Keep both signs
 * until widening so the magnitude of INT16_MIN remains exactly 32768.
 */
static float maximum_pcm16(const int16_t *samples, size_t count, float peak) {
    __m128i maximum = _mm_setzero_si128(), minimum = _mm_setzero_si128();
    while (count >= 8) {
        __m128i x = _mm_loadu_si128((const __m128i *)samples);
        maximum = _mm_max_epi16(maximum, x);
        minimum = _mm_min_epi16(minimum, x);
        samples += 8;
        count -= 8;
    }
    int16_t high[8], low[8];
    _mm_storeu_si128((__m128i *)high, maximum);
    _mm_storeu_si128((__m128i *)low, minimum);
    int best = 0;
    for (int i = 0; i < 8; ++i) {
        if (high[i] > best) best = high[i];
        if (-low[i] > best) best = -low[i];
    }
    for (size_t i = 0; i < count; ++i) {
        int value = samples[i] < 0 ? -samples[i] : samples[i];
        if (value > best) best = value;
    }
    float scaled = best * (1.0f / 32768.0f);
    return scaled > peak ? scaled : peak;
}

EXPORT int vc_peak_bins(const void *data, size_t samples, unsigned channels,
                        uint64_t offset, uint64_t total, float *peaks, unsigned bins, unsigned pcm16) {
    if (!data || !peaks || !channels || channels > 64 || !samples || samples % channels ||
        !bins || bins > 65536 || !total || total > (UINT64_MAX - bins) / bins ||
        offset > total || samples / channels > total - offset || pcm16 > 1) return 0;
    uint64_t stop = offset + samples / channels;
    while (offset < stop) {
        uint64_t bin = offset * bins / total;
        uint64_t next = ((bin + 1) * total + bins - 1) / bins;
        if (next > stop) next = stop;
        size_t count = (size_t)(next - offset) * channels;
        if (pcm16) {
            peaks[bin] = maximum_pcm16(data, count, peaks[bin]);
            data = (const int16_t *)data + count;
        } else {
            peaks[bin] = maximum_abs(data, count, peaks[bin]);
            data = (const float *)data + count;
        }
        offset = next;
    }
    return 1;
}

/* The precise branch has historically converted to signed PCM16 first, then
 * normalized to float32. Keeping that quantization is important for diarization.
 */
static void normalize(const int16_t *src, float *dst, int count) {
    const __m128 scale = _mm_set1_ps(1.0f / 32768.0f);
    int i = 0;
    for (; i + 8 <= count; i += 8) {
        __m128i x = _mm_loadu_si128((const __m128i *)(src + i));
        __m128i sign = _mm_srai_epi16(x, 15);
        __m128 lo = _mm_cvtepi32_ps(_mm_unpacklo_epi16(x, sign));
        __m128 hi = _mm_cvtepi32_ps(_mm_unpackhi_epi16(x, sign));
        _mm_storeu_ps(dst + i, _mm_mul_ps(lo, scale));
        _mm_storeu_ps(dst + i + 4, _mm_mul_ps(hi, scale));
    }
    for (; i < count; ++i) dst[i] = src[i] * (1.0f / 32768.0f);
}

/* Read an already validated, unbuffered mono 24 kHz handle at its data offset.
 * The only full-length allocation is the NumPy buffer owned by the caller.
 */
EXPORT int vc_speech(HMODULE util, HMODULE swr, HANDLE input, unsigned frames,
                     float *output, size_t capacity) {
    enum { BLOCK = 16384 };
    if (!input || input == INVALID_HANDLE_VALUE || frames == 0 || frames > INT32_MAX ||
        !output || !capacity || capacity > INT32_MAX) return -1;
    Resampler api;
    if (!resolve(&api, util, swr)) return -1;
    SwrContext *s = api.swr_alloc();
    if (!s) return -1;
    int result = -1;
    if (!configure(&api, s, 1, 24000, 16000)) goto done;
    uint8_t raw[2 * BLOCK];
    int16_t converted[BLOCK];
    size_t written = 0;
    for (;;) {
        DWORD got = 0;
        DWORD count = frames > BLOCK ? BLOCK : frames;
        if (count && (!ReadFile(input, raw, count * 2, &got, NULL) || got != count * 2)) break;
        const uint8_t *src = raw;
        uint8_t *dst = (uint8_t *)converted;
        int n = api.swr_convert(s, &dst, BLOCK, count ? &src : NULL, (int)count);
        if (n < 0 || n > BLOCK || (size_t)n > capacity - written) break;
        if (!count && !n) {
            result = (int)written;
            break;
        }
        normalize(converted, output + written, n);
        written += n;
        frames -= count;
    }
done:
    api.swr_free(&s);
    return result;
}

/* -35 dB on signed PCM16 is a strict comparison against 582. An event is
 * emitted at the start of 14,400 quiet frames (0.6 s at 24 kHz), then at
 * the first audible frame. The quiet count carries across read boundaries.
 */
EXPORT int vc_silences(const int16_t *data, size_t frames, uint64_t offset,
                       uint64_t *quiet, uint64_t *events, size_t capacity) {
    enum { MIN_QUIET = 14400, LIMIT = 582 };
    if (!data || !quiet || !events || frames > MAX_BYTES / 2 || offset > INT32_MAX ||
        *quiet > offset || capacity < 2 * (frames / MIN_QUIET + 2)) return -1;
    size_t i = 0;
    int emitted = 0;
    uint64_t run = *quiet;
    const __m128i upper = _mm_set1_epi16(LIMIT);
    const __m128i lower = _mm_set1_epi16(-LIMIT);
    while (i < frames) {
        unsigned step = 1;
        int silent = data[i] > -LIMIT && data[i] < LIMIT;
        if (i + 8 <= frames) {
            __m128i x = _mm_loadu_si128((const __m128i *)(data + i));
            int mask = _mm_movemask_epi8(_mm_and_si128(
                _mm_cmpgt_epi16(upper, x), _mm_cmpgt_epi16(x, lower)));
            if (mask == 0 || mask == 0xffff) step = 8;
        }
        if (silent) {
            if (run < MIN_QUIET && run + step >= MIN_QUIET)
                events[emitted++] = offset + i - run;
            run += step;
        } else {
            if (run >= MIN_QUIET) events[emitted++] = offset + i;
            run = 0;
        }
        i += step;
    }
    *quiet = run;
    return emitted;
}
