/* VoiceCloner CPU diarization. Use the Sherpa installed C runtimes and model files.
 * Window and embedding jobs never share input/output buffers or feature streams.
 * The caller owns the module handles, the input PCM and the output arrays.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <onnxruntime_c_api.h>
#include <sherpa-onnx/c-api/c-api.h>

#define EXPORTED __declspec(dllexport)
#define SHERPA_FUNCTIONS(X) \
    X(CreateSpeakerEmbeddingExtractor) X(DestroySpeakerEmbeddingExtractor) \
    X(SpeakerEmbeddingExtractorDim) X(SpeakerEmbeddingExtractorCreateStream) \
    X(OnlineStreamAcceptWaveform) X(OnlineStreamInputFinished) X(SpeakerEmbeddingExtractorIsReady) \
    X(SpeakerEmbeddingExtractorComputeEmbedding) \
    X(SpeakerEmbeddingExtractorDestroyEmbedding) X(DestroyOnlineStream)

typedef struct {
    const OrtApi *api;
    OrtEnv *env;
    OrtSession *segment;
    OrtMemoryInfo *memory;
    const SherpaOnnxSpeakerEmbeddingExtractor *voice;
#define FIELD(name) __typeof__(&SherpaOnnx##name) name;
    SHERPA_FUNCTIONS(FIELD)
#undef FIELD
} Context;

static int load_fn(HMODULE mod, const char *name, void *target) {
    FARPROC f = GetProcAddress(mod, name);
    if (!f) return 0;
    memcpy(target, &f, sizeof f);
    return 1;
}

EXPORTED int vc_turns_abi(void) { return 1; }

EXPORTED void vc_close_turns(Context *ctx) {
    if (!ctx) return;
    if (ctx->voice) ctx->DestroySpeakerEmbeddingExtractor(ctx->voice);
    if (ctx->memory) ctx->api->ReleaseMemoryInfo(ctx->memory);
    if (ctx->segment) ctx->api->ReleaseSession(ctx->segment);
    if (ctx->env) ctx->api->ReleaseEnv(ctx->env);
    free(ctx);
}

static int ok(Context *ctx, OrtStatus *s) {
    if (s == NULL) return 1;
    ctx->api->ReleaseStatus(s);
    return 0;
}

EXPORTED Context *vc_open_turns(HMODULE runtime, HMODULE sherpa, const wchar_t *model,
                                 const char *embedding, int segment_threads, int voice_threads) {
    if (!runtime || !sherpa || !model || !embedding || segment_threads < 1 ||
        segment_threads > 4 || voice_threads < 1 || voice_threads > 4) return NULL;
    Context *ctx = calloc(1, sizeof *ctx);
    if (!ctx) return NULL;
    OrtSessionOptions *opts = NULL;
    __typeof__(&OrtGetApiBase) get_base;
    if (!load_fn(runtime, "OrtGetApiBase", &get_base)) goto fail;
    const OrtApiBase *base = get_base();
    if (!base || strcmp(base->GetVersionString(), "1.28.2") != 0) goto fail;
    const OrtApi *api = ctx->api = base->GetApi(ORT_API_VERSION);
    if (!api) goto fail;
#define LOAD(name) if (!load_fn(sherpa, "SherpaOnnx" #name, &ctx->name)) goto fail;
    SHERPA_FUNCTIONS(LOAD)
#undef LOAD
    if (!ok(ctx, api->CreateEnv(ORT_LOGGING_LEVEL_ERROR, "vc_cpu", &ctx->env)) ||
        !ok(ctx, api->CreateSessionOptions(&opts)) ||
        !ok(ctx, api->SetIntraOpNumThreads(opts, segment_threads)) ||
        !ok(ctx, api->SetInterOpNumThreads(opts, 1)) ||
        !ok(ctx, api->SetSessionGraphOptimizationLevel(opts, ORT_ENABLE_ALL)) ||
        !ok(ctx, api->AddSessionConfigEntry(opts, "session.intra_op.allow_spinning", "0")) ||
        !ok(ctx, api->CreateSession(ctx->env, model, opts, &ctx->segment)) ||
        !ok(ctx, api->CreateCpuMemoryInfo(OrtArenaAllocator, OrtMemTypeDefault, &ctx->memory)))
        goto fail;
    api->ReleaseSessionOptions(opts);
    opts = NULL;
    SherpaOnnxSpeakerEmbeddingExtractorConfig cfg = {0};
    cfg.model = embedding;
    cfg.provider = "cpu";
    cfg.num_threads = voice_threads;
    ctx->voice = ctx->CreateSpeakerEmbeddingExtractor(&cfg);
    if (!ctx->voice || ctx->SpeakerEmbeddingExtractorDim(ctx->voice) != 192) goto fail;
    return ctx;
fail:
    if (opts) ctx->api->ReleaseSessionOptions(opts);
    vc_close_turns(ctx);
    return NULL;
}

/* Return each row's actual native argmax. No threshold approximation. */
EXPORTED int vc_classify_window(Context *ctx, const float *pcm, size_t frames,
                                 uint8_t *classes, size_t capacity) {
    if (!ctx || !pcm || frames != 160000 || !classes || capacity < 1) return -1;
    const OrtApi *api = ctx->api;
    const int64_t shape[] = {1, 1, 160000};
    const char *inputs[] = {"x"}, *outputs[] = {"y"};
    OrtValue *x = NULL, *y = NULL;
    OrtTensorTypeAndShapeInfo *info = NULL;
    int64_t dims[3];
    size_t rank = 0;
    ONNXTensorElementDataType dtype;
    float *scores = NULL;
    int count = -2;
    if (!ok(ctx, api->CreateTensorWithDataAsOrtValue(ctx->memory, (void*)pcm,
            frames * sizeof(float), shape, 3, ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &x))) goto done;
    const OrtValue *args[] = {x};
    if (!ok(ctx, api->Run(ctx->segment, NULL, inputs, args, 1, outputs, 1, &y)) ||
        !ok(ctx, api->GetTensorTypeAndShape(y, &info)) ||
        !ok(ctx, api->GetTensorElementType(info, &dtype)) ||
        dtype != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT ||
        !ok(ctx, api->GetDimensionsCount(info, &rank)) || rank != 3 ||
        !ok(ctx, api->GetDimensions(info, dims, 3)) ||
        dims[0] != 1 || dims[1] < 1 || (size_t)dims[1] > capacity ||
        dims[1] > 600 || dims[2] != 7 ||
        !ok(ctx, api->GetTensorMutableData(y, (void**)&scores))) goto done;
    for (int i = 0; i < (int)dims[1]; ++i) {
        const float *p = scores + 7*i;
        int choice = 0;
        for (int k = 0; k < 7; ++k) {
            if (!isfinite(p[k])) goto done;
            if (p[k] > p[choice]) choice = k;
        }
        classes[i] = (uint8_t)choice;
    }
    count = (int)dims[1];
done:
    if (info) api->ReleaseTensorTypeAndShapeInfo(info);
    if (y) api->ReleaseValue(y);
    if (x) api->ReleaseValue(x);
    return count;
}

/* Forward all disjoint clean spans in order to the unmodified NeMo extractor.
 * A new stream per call preserves feature normalization and padding. */
EXPORTED int vc_embedding(Context *ctx, const float *pcm, int n,
                            const int32_t *spans, int pairs, float *out, int dim) {
    if (!ctx || !pcm || n < 1 || !spans || pairs <= 0 || pairs > 600 ||
        !out || dim != 192) return -1;
    int previous = 0;
    for (int i = 0; i < pairs; ++i) {
        int begin = spans[2*i], end = spans[2*i+1];
        if (begin < previous || end < begin || end > n) return -1;
        previous = end;
    }
    const SherpaOnnxOnlineStream *stream = ctx->SpeakerEmbeddingExtractorCreateStream(ctx->voice);
    if (!stream) return -2;
    for (int i = 0; i < pairs; ++i) {
        int begin = spans[2*i], end = spans[2*i+1];
        if (begin < end) ctx->OnlineStreamAcceptWaveform(stream, 16000, pcm+begin, end-begin);
    }
    ctx->OnlineStreamInputFinished(stream);
    int result = 0;
    if (ctx->SpeakerEmbeddingExtractorIsReady(ctx->voice, stream)) {
        const float *features = ctx->SpeakerEmbeddingExtractorComputeEmbedding(ctx->voice, stream);
        if (!features) result = -3;
        else {
            memcpy(out, features, dim*sizeof(float));
            result = 1;
            for (int i=0; i<dim; ++i)
                if (!isfinite(out[i])) { result = 0; break; }
            ctx->SpeakerEmbeddingExtractorDestroyEmbedding(features);
        }
    }
    ctx->DestroyOnlineStream(stream);
    return result;
}
