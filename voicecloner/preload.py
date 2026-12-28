"""Verify and initialize local CPU models while the same import retrieves its media."""

import os
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from . import models
from .config import MODELS, speech_acceleration


@dataclass
class Prepared:
    instance: object
    factory: type
    name: str
    options: dict
    stamp: tuple
    sessions: tuple | None = None


@dataclass
class _Import:
    task: Future | None
    ready: Prepared | None = None


_active = ContextVar("speech_setup", default=None)


def _identities():
    # Keep the full catalog hash check. Detect replacement between that check and use.
    result = []
    for key in models.files("speech"):
        path = MODELS / (models.SEGMENTATION if key.endswith(".bz2") else key)
        info = path.stat()
        result.append((key, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
    return tuple(result)


def configure_cpu():
    if speech_acceleration():
        # Set before importing CTranslate2. Respect an explicit smaller allocator cache.
        os.environ.setdefault("CT2_CPU_ALLOCATOR_CACHE_MB", "256")


def _load(stack):
    stamp = _identities()
    models.require("speech")
    configure_cpu()
    import sherpa_onnx
    from faster_whisper import WhisperModel

    from . import fast_diar

    root = MODELS / "speech"
    name = str(root / "whisper-base")
    options = dict(device="cpu", compute_type="int8", cpu_threads=1, num_workers=4, local_files_only=True)
    instance = WhisperModel(name, **options)
    prepared = Prepared(instance, WhisperModel, name, options, stamp)
    # A single loader constructs the two engines in sequence, without running inference.
    key = (sherpa_onnx, root / "segmentation.int8.onnx", root / "nemo_en_titanet_small.onnx", 1, 1)
    try:
        prepared.sessions = (key, stack.enter_context(fast_diar.model(*key)), stack)
    except fast_diar.Unavailable:
        pass
    return prepared


@contextmanager
def prepare():
    if _active.get() is not None or not models.ready("speech"):
        yield
        return
    # Shutdown must join the loader before unwinding the native context, including on
    # a failed download. No model or result is cached between requests.
    with ExitStack() as stack, ThreadPoolExecutor(max_workers=1, thread_name_prefix="speech-load") as loader:
        token = _active.set(_Import(loader.submit(_load, stack)))
        try:
            yield
        finally:
            _active.reset(token)


def require(group):
    state = _active.get()
    if group != "speech" or state is None or state.task is None:
        return models.require(group)
    task, state.task = state.task, None
    try:
        prepared = task.result()
        if prepared.stamp == _identities():
            state.ready = prepared
            return
    except (OSError, RuntimeError, ImportError, ValueError, MemoryError):
        pass
    # Do not consume any session if its initialization or identity check failed.
    models.require(group)


@contextmanager
def sessions(factory, *args):
    state = _active.get()
    if state is not None and state.ready is not None and state.ready.sessions is not None:
        key, handles, stack = state.ready.sessions
        state.ready.sessions = None
        with stack:
            if key == args:
                yield handles
                return
    with factory(*args) as handles:
        yield handles


def recognizer(factory, path, **options):
    state = _active.get()
    if state is not None and state.ready is not None:
        ready, state.ready = state.ready, None
        if (factory is ready.factory and path == ready.name and options == ready.options
                and _identities() == ready.stamp):
            return ready.instance
        del ready
        models.require("speech")
    return factory(path, **options)
