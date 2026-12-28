"""Optional local Windows x64 audio kernels. No imports of Qt, torch or PyAV."""

import ctypes as ct
import os
import struct
import sys
from collections import deque
from contextlib import closing, contextmanager, nullcontext
from functools import lru_cache
from itertools import repeat
from pathlib import Path

_DLL = Path(__file__).resolve().parent / "_native" / "voicecloner_audio.dll"
_LIMIT = 16 * 1024 * 1024
_PCM = struct.Struct("<4sI4s4sIHHIIHH")
_CHUNK = struct.Struct("<4sI")
_LOAD_LOCAL = 0x900  # LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32


@lru_cache(maxsize=1)
def _library():
    if sys.platform != "win32" or ct.sizeof(ct.c_void_p) != 8:
        return None
    try:
        dll = ct.CDLL(str(_DLL), winmode=_LOAD_LOCAL)
        dll.vc_audio_abi.argtypes = []
        dll.vc_audio_abi.restype = ct.c_uint
        if dll.vc_audio_abi() != 3:
            return None
        dll.vc_resample.argtypes = [
            ct.c_void_p, ct.c_void_p, ct.c_char_p, ct.c_size_t, ct.c_uint,
            ct.c_uint, ct.c_uint, ct.c_void_p, ct.c_size_t,
        ]
        dll.vc_resample.restype = ct.c_int
        dll.vc_peak_bins.argtypes = [
            ct.c_void_p, ct.c_size_t, ct.c_uint, ct.c_uint64, ct.c_uint64, ct.c_void_p, ct.c_uint,
            ct.c_uint,
        ]
        dll.vc_peak_bins.restype = ct.c_int
        dll.vc_speech.argtypes = [
            ct.c_void_p, ct.c_void_p, ct.c_void_p, ct.c_uint, ct.c_void_p, ct.c_size_t,
        ]
        dll.vc_speech.restype = ct.c_int
        dll.vc_silences.argtypes = [
            ct.c_char_p, ct.c_size_t, ct.c_uint64, ct.POINTER(ct.c_uint64),
            ct.POINTER(ct.c_uint64), ct.c_size_t,
        ]
        dll.vc_silences.restype = ct.c_int
        return dll
    except (OSError, AttributeError):
        return None


def _enabled():
    return os.environ.get("VC_NATIVE_AUDIO") != "0" and _library() is not None


@lru_cache(maxsize=1)
def _resampler():
    """Only accept the tested library pair from the installed av 18.1.1 wheel."""
    import sysconfig

    folder = Path(sysconfig.get_path("platlib")) / "av.libs"
    try:
        (util_path,) = folder.glob("avutil-60-*.dll")
        (swr_path,) = folder.glob("swresample-6-*.dll")
        util = ct.CDLL(str(util_path), winmode=_LOAD_LOCAL)
        swr = ct.CDLL(str(swr_path), winmode=_LOAD_LOCAL)
        if util.avutil_version() == 0x3C1A67 and swr.swresample_version() == 0x060367:
            return util, swr
    except (OSError, AttributeError, ValueError):
        pass
    return None


def _pcm_header(stream):
    """Accept unambiguous packed PCM16 only. Leave unusual RIFF layouts to FFmpeg."""
    header = stream.read(_PCM.size)
    if len(header) != _PCM.size:
        return None
    riff, size, wave, fmt, length, codec, channels, rate, speed, block, bits = _PCM.unpack(header)
    if (
        (riff, wave, fmt, length, codec, bits) != (b"RIFF", b"WAVE", b"fmt ", 16, 1, 16)
        or channels not in (1, 2) or not 8000 <= rate <= 192000
        or block != 2 * channels or speed != rate * block
        or size + 8 != os.fstat(stream.fileno()).st_size
    ):
        return None
    for _ in range(8):
        chunk = stream.read(_CHUNK.size)
        if len(chunk) != _CHUNK.size:
            return None
        tag, count = _CHUNK.unpack(chunk)
        if tag == b"data":
            if count % block or count == 0 or stream.tell() + count != size + 8:
                return None
            return channels, rate, count
        if tag not in (b"LIST", b"JUNK") or count > 65536:
            return None
        stream.seek(count + count % 2, os.SEEK_CUR)
    return None


def _plain_pcm(source):
    with nullcontext(source) if hasattr(source, "read") else open(source, "rb") as stream:
        header = _pcm_header(stream)
        if header is not None and stream.tell() == 44:
            channels, rate, count = header
            return count // (2 * channels), rate
    return None


def pcm_duration(source):
    """Validate a path or the start of an open WAV, including its physical size."""
    plain = _plain_pcm(source)
    return plain[0] / plain[1] if plain else None


def probe_pcm(path):
    """Only plain PCM has exactly one stream and no language or extra metadata."""
    if not _enabled() or not (plain := _plain_pcm(path)):
        return None
    frames, rate = plain
    # FFprobe rounds half microseconds up, unlike round() on a Python float.
    seconds, us = divmod((frames * 1000000 + rate // 2) // rate, 1000000)
    duration = f"{seconds}.{us:06d}"
    return {"streams": [{"codec_name": "pcm_s16le", "duration": duration}], "format": {"duration": duration}}


def convert_wav(path, target_rate, *, limit=_LIMIT):
    """Convert one bounded clip in memory or return None for the legacy decoder."""
    if target_rate not in (16000, 24000) or not _enabled():
        return None
    modules = _resampler()
    if not modules:
        return None
    with open(path, "rb") as stream:
        header = _pcm_header(stream)
        if not header:
            return None
        channels, rate, count = header
        frames = count // (2 * channels)
        # Include filter delay and require room for a final empty flush.
        capacity = ((frames * target_rate + rate - 1) // rate + 256) * 2
        if max(count, capacity) > min(limit, _LIMIT):
            return None
        raw = stream.read(count)
        if len(raw) != count:
            return None
    if channels == 1 and rate == target_rate:
        return raw
    util, swr = modules
    output = bytearray(capacity)
    written = _library().vc_resample(
        util._handle, swr._handle, raw, count, channels, rate, target_rate,
        ct.byref(ct.c_ubyte.from_buffer(output)), capacity,
    )
    if written <= 0 or written > capacity or written % 2:
        return None
    return memoryview(output)[:written]


def _ordered(convert, sources, workers):
    """Keep a bounded window, with a result queue for each position in the selection."""
    from queue import SimpleQueue
    from threading import Thread

    tasks = SimpleQueue()

    def run():
        for path, response in iter(tasks.get, None):
            try:
                response.put(convert(path))
            except BaseException as error:
                # The caller must receive the exception at the right position.
                response.put(error)

    pending = deque()
    threads = []
    try:
        for _ in range(workers):
            thread = Thread(target=run, name="vc-pcm")
            thread.start()
            threads.append(thread)
        paths = iter(sources)
        while True:
            while len(pending) < workers:
                path = next(paths, None)
                if path is None:
                    break
                response = SimpleQueue()
                tasks.put((path, response))
                pending.append(response)
            if not pending:
                return
            result = pending.popleft().get()
            if isinstance(result, BaseException):
                raise result
            yield result
    finally:
        for _ in threads:
            tasks.put(None)
        for thread in threads:
            thread.join()


@contextmanager
def prepared_clips(sources):
    """Prefetch small WAVs only. FFmpeg, reporting and publication stay serial."""
    if not _enabled() or not _resampler():
        yield repeat(None)
        return
    from .config import THREADS

    budget = THREADS if os.environ.get("VC_THREADS") else os.cpu_count() or 1
    workers = min(4, budget, len(sources)) if len(sources) >= 4 else 1

    def convert(path):
        if path.suffix.lower() == ".wav":
            return convert_wav(path, 24000, limit=_LIMIT // workers)
        return None

    if workers == 1:
        yield map(convert, sources)
        return
    with closing(_ordered(convert, sources, workers)) as pending:
        yield pending


def peak_bins(data, offset, total, peaks):
    """Reduce PCM16 or normalized float32 in place without per-frame index arrays."""
    if not _enabled():
        return False
    import numpy as np

    if (
        data.ndim != 2 or peaks.ndim != 1 or data.dtype not in (np.float32, np.int16)
        or peaks.dtype != np.float32
        or not data.flags.c_contiguous or not peaks.flags.c_contiguous or not peaks.flags.writeable
        or not data.flags.aligned or not peaks.flags.aligned or np.may_share_memory(data, peaks)
        or not 0 <= offset < total <= 2**63 - 1 or offset + len(data) > total
        or not 1 <= data.shape[1] <= 64 or not 1 <= len(peaks) <= 65536
    ):
        return False
    return bool(_library().vc_peak_bins(
        data.ctypes.data, data.size, data.shape[1], offset, total, peaks.ctypes.data, len(peaks),
        int(data.dtype == np.int16),
    ))


def pcm_peaks(stream, peaks, cancelled):
    """Read plain PCM in blocks. On fallback the caller rewinds and resets the bins."""
    if not _enabled():
        return False
    header = _pcm_header(stream)
    if not header or stream.tell() != 44:
        return False
    import numpy as np

    channels, _, count = header
    frames = count // (2 * channels)
    for offset in range(0, frames, 65536):
        if cancelled():
            return True
        size = min(65536, frames - offset) * 2 * channels
        raw = stream.read(size)
        if len(raw) != size:
            return False
        block = np.frombuffer(raw, "<i2").reshape(-1, channels)
        if not peak_bins(block, offset, frames, peaks):
            return False
    return True


def speech_samples(path):
    """Make the original 16 kHz float32 model input, retaining signed PCM quantization."""
    if not _enabled() or not (modules := _resampler()):
        return None
    import msvcrt

    import numpy as np

    # No read-ahead. The Win32 handle must point at the first audio frame.
    with open(path, "rb", buffering=0) as stream:
        header = _pcm_header(stream)
        if not header or header[:2] != (1, 24000):
            return None
        frames = header[2] // 2
        samples = np.empty((frames * 2 + 2) // 3 + 256, dtype=np.float32)
        util, swr = modules
        length = _library().vc_speech(
            util._handle, swr._handle, msvcrt.get_osfhandle(stream.fileno()),
            frames, samples.ctypes.data, len(samples),
        )
    return samples[:length] if 0 < length <= len(samples) else None


def silence_ranges(path, duration):
    """Exact silence boundaries on decoded 24 kHz mono PCM, in microseconds."""
    if not _enabled():
        return None
    block = 262144
    quiet = ct.c_uint64()
    events = (ct.c_uint64 * (2 * (block // 14400 + 2)))()
    edges = [0]
    with open(path, "rb") as stream:
        header = _pcm_header(stream)
        if not header or header[:2] != (1, 24000):
            return None
        frames = header[2] // 2
        if round(frames * 1e6 / 24000) != round(duration * 1e6):
            return None
        for offset in range(0, frames, block):
            count = min(block, frames - offset)
            raw = stream.read(count * 2)
            if len(raw) != count * 2:
                return None
            n = _library().vc_silences(raw, count, offset, ct.byref(quiet), events, len(events))
            if not 0 <= n <= len(events):
                return None
            edges.extend(round(frame * 1e6 / 24000) for frame in events[:n])
    # A trailing silence has no matching end. Only a final speech run needs closing.
    if len(edges) % 2:
        edges.append(round(duration * 1e6))
    return [(a, b) for a, b in zip(edges[::2], edges[1::2], strict=True) if a < b]
