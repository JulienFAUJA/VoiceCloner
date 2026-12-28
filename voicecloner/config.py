import hashlib
import json
import os
import tempfile
from pathlib import Path
from uuid import uuid4

HOME = (
    Path(os.environ.get("VC_HOME") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "VoiceCloner")
    .expanduser()
    .resolve()
)
MODELS = Path(os.environ.get("VC_MODELS") or HOME / "models").resolve()
THREADS = max(1, min(12, int(os.environ.get("VC_THREADS") or 1)))
SPEECH_THREADS = THREADS if os.getenv("VC_THREADS") else min(4, os.cpu_count() or 1)


def speech_acceleration():
    return os.environ.get("VC_NATIVE_SPEECH") != "0"


def can_preload(online, precise, device, install_speech):
    return (
        online and precise and device == "cpu" and not install_speech
        and SPEECH_THREADS == 4 and speech_acceleration()
    )


def setup():
    HOME.mkdir(exist_ok=True, parents=True)
    for k in ("HF_HOME", "TORCH_HOME", "NUMBA_CACHE_DIR", "MPLCONFIGDIR", "XDG_CACHE_HOME"):
        os.environ[k] = str(HOME / "cache" / k)
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        OMP_NUM_THREADS=str(THREADS),
        MKL_NUM_THREADS=str(THREADS),
        TOKENIZERS_PARALLELISM="false",
        OMP_WAIT_POLICY="PASSIVE",
        KMP_BLOCKTIME="0",
        OPENBLAS_NUM_THREADS=str(THREADS),
    )
    temp = HOME / "temp"
    temp.mkdir(exist_ok=True)
    tempfile.tempdir = str(temp)


def uid():
    return uuid4().hex


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def staged_digest(stream):
    """Read back the bytes actually staged, reusing the original open handle."""
    stream.flush()
    stream.seek(0)
    return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, data):
    tmp = path.with_name(uid() + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def safe(root, rel):
    path = (root / rel).resolve()
    if not path.is_relative_to(root.resolve()) or path == root.resolve():
        raise ValueError("Chemin invalide / Invalid path")
    return path
