"""Bounded CPU inference for the pinned Pyannote/TitaNet pair.

Use the same ONNX Runtime, embedding extractor and FastClustering as Sherpa.
The caller can always rerun the original diarizer if this path is unavailable.
"""

import ctypes as c
import os
from collections import deque, namedtuple
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from .preload import sessions

# 10 s windows at 16 kHz, a 1 s step and a 270-sample frame hop.
WINDOW, STRIDE, FRAME = 160000, 16000, 270
# The model scores silence, three individual speakers and their three possible pairs.
CODES = np.array(
    [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 0], [1, 0, 1], [0, 1, 1]],
    dtype=np.uint8,
)
Segment = namedtuple("Segment", "start end speaker")
_DLL = Path(__file__).resolve().parent / "_native" / "voicecloner_turns.dll"


class Unavailable(Exception):
    """The original implementation remains the fallback."""


def schedule(length):
    return range(0, max(0, length - WINDOW) + STRIDE, STRIDE)


def ordered(run, values, workers, progress=None):
    """Restrict working space to at most one in-flight job per compute lane."""
    if workers < 1:
        raise ValueError("no worker")
    result = []
    items = iter(values)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = deque(pool.submit(run, x) for _, x in zip(range(workers), items))
        while pending:
            result.append(pending.popleft().result())
            if progress:
                progress(len(result), len(values))
            try:
                value = next(items)
            except StopIteration:
                continue
            pending.append(pool.submit(run, value))
    return result


@contextmanager
def model(sh, segment, embedding, intra, voice_intra):
    if (
        os.name != "nt" or c.sizeof(c.c_void_p) != 8
        or getattr(sh, "__version__", None) != "2.0.3"
        or getattr(sh, "git_sha1", None) != "38016c6e"
        or getattr(sh, "onnxruntime_version", None) != "1.28.2"
        or not getattr(sh, "__file__", None)
    ):
        raise Unavailable("runtime")
    folder = Path(sh.__file__).resolve().parent / "lib"
    try:
        runtime = c.CDLL(str(folder / "onnxruntime.dll"), winmode=0x900)
        sherpa = c.CDLL(str(folder / "sherpa-onnx-c-api.dll"), winmode=0x900)
        lib = c.CDLL(str(_DLL.resolve()), winmode=0x900)
        p, i, z = c.c_void_p, c.c_int, c.c_size_t
        lib.vc_turns_abi.argtypes = []
        lib.vc_turns_abi.restype = i
        if lib.vc_turns_abi() != 1:
            raise Unavailable("ABI")
        lib.vc_open_turns.argtypes = [p, p, c.c_wchar_p, c.c_char_p, i, i]
        lib.vc_open_turns.restype = p
        lib.vc_close_turns.argtypes = [p]
        lib.vc_close_turns.restype = None
        lib.vc_classify_window.argtypes = [p, p, z, p, z]
        lib.vc_classify_window.restype = i
        lib.vc_embedding.argtypes = [p, p, i, p, i, p, i]
        lib.vc_embedding.restype = i
    except (OSError, AttributeError) as err:
        raise Unavailable("library") from err
    handle = lib.vc_open_turns(
        runtime._handle, sherpa._handle, str(segment), str(embedding).encode("utf-8"), intra, voice_intra
    )
    if not handle:
        raise Unavailable("model")
    try:
        yield lib, handle
    finally:
        lib.vc_close_turns(handle)


def ranges(active):
    edges = np.flatnonzero(np.diff(active, prepend=0, append=0)).reshape(-1, 2)
    if len(edges) and edges[-1, 1] == len(active):
        edges[-1, 1] -= 1
    return edges


def clean_spans(labels, offset, length):
    """Use only non-overlapping frames to construct each speaker embedding."""
    single = labels.sum(axis=1) == 1
    for speaker, activity in enumerate(labels.T):
        active = single & (activity != 0)
        if active.sum() < 10:
            continue
        indices = ranges(active).astype(np.float32)
        indices /= np.float32(len(labels))
        indices *= np.float32(WINDOW)
        indices += np.float32(offset)
        yield speaker, np.minimum(indices, np.float32(length)).astype(np.int32)


def cluster(sh, vectors, lengths, speakers):
    if len(vectors) < max(2, speakers):
        raise Unavailable("too few embeddings")
    config = sh.FastClusteringConfig(threshold=0.5, num_clusters=max(0, speakers))
    native = sh.FastClustering(config)
    keep = np.flatnonzero(np.array(lengths) >= WINDOW // 5)
    if len(keep) == len(vectors) or len(keep) <= max(2, speakers):
        return np.asarray(native(vectors), dtype=np.int32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if (norms == 0).any():
        raise Unavailable("empty identity")
    unit = vectors / norms
    core = np.asarray(native(unit[keep]), dtype=np.int32)
    if core.size != keep.size or min(core) < 0 or max(core) >= 64:
        raise Unavailable("clustering")
    centroids = np.zeros((int(core.max()) + 1, vectors.shape[1]), dtype=np.float32)
    np.add.at(centroids, core, unit[keep])
    centers = np.linalg.norm(centroids, axis=1, keepdims=True)
    if (centers == 0).any():
        raise Unavailable("empty centroid")
    best = (unit @ (centroids / centers).T).argmax(axis=1)
    best[keep] = core
    return best


def consolidate(length, windows, groups):
    """Vote on the 270-sample grid, breaking ties in speaker index order."""
    total = (WINDOW + (len(windows) - 1) * STRIDE) // FRAME + 1
    if not groups:
        return []
    tracks = int(max(groups.values())) + 1
    if min(groups.values()) < 0 or not 1 <= tracks <= 64:
        raise Unavailable("cluster count")
    votes = np.zeros((total, tracks), np.int32)
    presence = np.zeros(total, np.int32)
    seen = np.zeros(total, np.int32)
    for i, labels in enumerate(windows):
        first = int(np.float32(i * STRIDE) / np.float32(FRAME) + 0.5)
        where = slice(first, first + len(labels))
        presence[where] += labels.sum(axis=1, dtype=np.int32)
        seen[where] += 1
        local = np.zeros((len(labels), tracks), np.uint8)
        for j, flags in enumerate(labels.T):
            identity = groups.get((i, j))
            if identity is not None:
                local[:, identity] |= flags
        votes[where] += local
    stop = min(total, length // FRAME + 1)
    active = (2 * presence[:stop] + seen[:stop]) // (2 * np.maximum(1, seen[:stop]))
    order = np.argsort(-votes[:stop], axis=1, kind="stable")
    selected = np.zeros((stop, tracks), np.uint8)
    np.put_along_axis(selected, order, (np.arange(tracks) < active[:, None]).astype(np.uint8), axis=1)
    return spans_to_segments(selected)


def spans_to_segments(active):
    result = []
    scale = np.float32(FRAME / 16000)
    shift = np.float32(991 / 32000)
    for speaker, signal in enumerate(active.T):
        merged = []
        for lo, hi in ranges(signal).astype(np.float32) * scale + shift:
            if merged and lo - merged[-1][1] < np.float32(0.15):
                merged[-1][1] = hi
            else:
                merged.append([lo, hi])
        result.extend(
            Segment(float(lo), float(hi), speaker) for lo, hi in merged if hi - lo > np.float32(0.2)
        )
    return sorted(result, key=lambda x: x.start)


def run(samples, sh, segment, embedding, speakers, progress, threads):
    if (
        not isinstance(samples, np.ndarray) or samples.ndim != 1 or samples.dtype != np.float32
        or not samples.flags.c_contiguous or not samples.flags.aligned
        or not WINDOW < len(samples) <= STRIDE * 600 or not 1 <= threads <= 4 or speakers > 64
    ):
        raise Unavailable("outside tested limits")

    with sessions(model, sh, segment, embedding, 1, 1) as (dll, ctx):
        def classify(begin):
            block = samples[begin : begin + WINDOW]
            if block.size != WINDOW:
                block = np.pad(block, (0, WINDOW - block.size))
            out = np.empty(600, np.uint8)
            count = dll.vc_classify_window(ctx, block.ctypes.data, block.size, out.ctypes.data, out.size)
            if not 0 < count <= WINDOW // FRAME or np.any(out[:count] >= len(CODES)):
                raise Unavailable("segmentation")
            return CODES[out[:count]]

        def compute(job):
            _, spans = job
            if (not spans.flags.c_contiguous or spans.dtype != np.int32
                    or spans.ndim != 2 or spans.shape[1] != 2):
                raise Unavailable("memory layout")
            vector = np.empty(192, np.float32)
            code = dll.vc_embedding(
                ctx, samples.ctypes.data, len(samples), spans.ctypes.data, len(spans),
                vector.ctypes.data, vector.size,
            )
            if code != 1:
                raise Unavailable("embedding")
            return vector

        starts = schedule(len(samples))
        windows = ordered(classify, starts, threads)
        jobs = [
            ((k, speaker), spans)
            for k, (begin, labels) in enumerate(zip(starts, windows))
            for speaker, spans in clean_spans(labels, begin, len(samples))
        ]
        if not jobs:
            raise Unavailable("no valid embeddings")
        values = ordered(compute, jobs, threads, progress)
    durations = [int(np.diff(spans, axis=1).sum()) for _, spans in jobs]
    ids = cluster(sh, np.stack(values), durations, speakers)
    if ids.shape != (len(jobs),):
        raise Unavailable("incomplete clustering")
    groups = {key: int(label) for (key, _), label in zip(jobs, ids, strict=True)}
    return consolidate(len(samples), windows, groups)
