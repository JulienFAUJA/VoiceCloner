"""Pinned downloads. Never upload clips or send account credentials."""

import json
import ssl
import tarfile
from pathlib import Path
from urllib.request import Request, urlopen

import certifi

from .config import MODELS, digest

CATALOG = json.loads(Path(__file__).with_name("catalog.json").read_text())
ONNX = "d582f4b4c6b48205de7e0643c57df0df5615a3c176189be3fc461e9d18827b5d"
SEGMENTATION = "speech/segmentation.int8.onnx"


def files(group):
    if group not in ("speech", "chatter"):
        raise ValueError(group)
    return {k: v for k, v in CATALOG.items() if k.startswith(group + "/")}


def ready(group, full=False):
    for name, (_, size, sha) in files(group).items():
        if name.endswith(".bz2"):
            name, size, sha = SEGMENTATION, 1540506, ONNX
        p = MODELS / name
        if not p.is_file() or p.stat().st_size != size or (full and digest(p) != sha):
            return False
    return True


def require(group):
    if not ready(group, True):
        raise RuntimeError(f"{group} · Modèles absents ou altérés / Missing or damaged models")


def install(group, report):
    tls = ssl.create_default_context()
    tls.load_verify_locations(certifi.where())
    entries = files(group)
    total = sum(v[1] for v in entries.values())
    done = 0
    for name, (url, size, sha) in entries.items():
        p = MODELS / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists() or digest(p) != sha:
            part = p.with_suffix(p.suffix + ".part")
            offset = part.stat().st_size if part.exists() else 0
            if offset >= size:
                offset = 0
            req = Request(url, headers={"Range": f"bytes={offset}-"} if offset else {})
            with urlopen(req, timeout=90, context=tls) as stream:
                if stream.status != 206:
                    offset = 0
                with part.open("ab" if offset else "wb") as out:
                    while block := stream.read(1024**2):
                        out.write(block)
                        report(100 * (done + out.tell()) // total, name)
            if part.stat().st_size != size:
                raise OSError("Téléchargement interrompu / Incomplete download")
            if digest(part) != sha:
                part.unlink()
                raise OSError("SHA-256 · " + name)
            part.replace(p)
        if name.endswith(".bz2"):
            with tarfile.open(p, "r:bz2") as bundle:
                data = bundle.extractfile("sherpa-onnx-pyannote-segmentation-3-0/model.int8.onnx").read()
            pending = MODELS / (SEGMENTATION + ".tmp")
            pending.write_bytes(data)
            if digest(pending) != ONNX:
                raise OSError("SHA-256 ONNX")
            pending.replace(MODELS / SEGMENTATION)
        done += size
    require(group)
    return group
