"""VoiceCloner v1 exchange. Only verified tensor data crosses the package boundary."""

import json
import os
import shutil
import wave
import zipfile
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from .config import digest, safe, uid, write_json
from .library import store_picture

INVALID = "Fichier .vcln invalide ou incompatible / Invalid or incompatible .vcln file"
AVATARS = {"avatar" + s for s in (".png", ".jpg", ".jpeg", ".webp", ".bmp")}
LIMITS = {
    "voice.json": 16384,
    "reference.wav": 2**32 - 1,  # PCM RIFF
    "chatterbox.safetensors": 2**20,
    **dict.fromkeys(AVATARS, 32 * 2**20),
}
SHAPES = {
    "t3.speaker_emb": (1, 256),
    "t3.cond_prompt_speech_tokens": (1, -1),
    "t3.emotion_adv": (1, 1, 1),
    "gen.prompt_token": (1, -1),
    "gen.prompt_token_len": (1,),
    "gen.prompt_feat": (1, -1, 80),
    "gen.embedding": (1, 192),
}


def validate_tensors(tensors):
    import torch

    if tensors.keys() != SHAPES.keys():
        raise ValueError(INVALID)
    for name, shape in SHAPES.items():
        t = tensors[name]
        if t.ndim != len(shape) or any(
            (a != b if b != -1 else not 1 <= a <= 510) for a, b in zip(t.shape, shape)
        ):
            raise ValueError(INVALID)
        if "token" in name:
            if t.dtype != torch.int64 or t.min() < 0 or t.max() > 6560:
                raise ValueError(INVALID)
        elif t.dtype != torch.float32 or not torch.isfinite(t).all() or t.abs().max() > 1000:
            raise ValueError(INVALID)
    if tensors["gen.prompt_token_len"].item() != tensors["gen.prompt_token"].shape[1]:
        raise ValueError(INVALID)
    if tensors["t3.cond_prompt_speech_tokens"].shape[1] > 150:
        raise ValueError(INVALID)


def encode_local(path):
    import torch
    from safetensors.torch import save

    local = torch.load(path, map_location="cpu", weights_only=True)
    tensors = {
        group + "." + key: t.contiguous().clone()
        for group, values in local.items()
        for key, t in values.items()
        if t is not None
    }
    validate_tensors(tensors)
    return save(tensors)


def restore(data, dest):
    import torch
    from safetensors.torch import load

    tensors = load(data)
    validate_tensors(tensors)
    values = {"t3": {"clap_emb": None, "cond_prompt_speech_emb": None}, "gen": {"prompt_feat_len": None}}
    for name, tensor in tensors.items():
        section, key = name.split(".")
        values[section][key] = tensor
    torch.save(values, dest)


def export_voice(lib, voice, destination, authorized):
    if authorized is not True:
        raise ValueError("Autorisation requise / Permission required")
    target = Path(destination).with_suffix(".vcln")
    if target.exists():
        raise FileExistsError(str(target))
    row = next(v for v in lib.voices() if v["id"] == voice)
    meta = json.loads(row["metadata"])
    person = lib.people()[row["person"]]
    folder = safe(lib.root, "Voices/" + voice)
    weights = folder / "conditionals.pt"
    wav = folder / "sample.wav"
    if digest(weights) != meta["archive_sha256"] or digest(wav) != meta["sample_sha256"]:
        raise ValueError(INVALID)
    files = {"chatterbox.safetensors": encode_local(weights)}
    picture = None
    if row["avatar"]:
        picture = safe(folder, row["avatar"])
    elif person["portrait"]:
        picture = safe(lib.folder(person["id"]), person["portrait"])
    if picture:
        from .pictures import read_picture

        read_picture(picture)
        files["avatar" + picture.suffix.lower()] = picture.read_bytes()
    info = {
        "format": "VoiceCloner",
        "schema": 1,
        "name": row["alias"] or person["name"],
        "engine": "chatterbox-tts",
        "version": meta["version"],
        "sha256": {
            "reference.wav": meta["sample_sha256"],
            **{k: sha256(data).hexdigest() for k, data in files.items()},
        },
    }
    with TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / "voice.vcln"
        with zipfile.ZipFile(staged, "x") as z:
            z.writestr("voice.json", json.dumps(info, ensure_ascii=False).encode())
            z.write(wav, "reference.wav")
            for key, content in files.items():
                z.writestr(key, content)
        if os.name == "nt":
            staged.rename(target)
        else:
            os.link(staged, target)
    return str(target)


def unpack(path, wav):
    if path.suffix.lower() != ".vcln" or path.stat().st_size > 2**32 + 35 * 2**20:
        raise ValueError(INVALID)
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if (
            len(names) != len(z.infolist())
            or not {"voice.json", "reference.wav", "chatterbox.safetensors"} <= names
            or len(names & AVATARS) > 1
        ):
            raise ValueError(INVALID)
        for f in z.infolist():
            if (
                f.filename not in LIMITS
                or f.compress_type != zipfile.ZIP_STORED
                or not 0 < f.file_size <= LIMITS[f.filename]
                or f.flag_bits & 1
            ):
                raise ValueError(INVALID)
        info = json.loads(z.read("voice.json"))
        if (
            not isinstance(info, dict)
            or info.get("format") != "VoiceCloner"
            or info.get("schema") != 1
            or info.get("engine") != "chatterbox-tts"
            or info.get("version") != version("chatterbox-tts")
        ):
            raise ValueError(INVALID)
        name = info.get("name")
        if not isinstance(name, str) or not name.isprintable() or not 1 <= len(name.strip()) <= 60:
            raise ValueError(INVALID)
        files = {k: z.read(k) for k in names - {"voice.json", "reference.wav"}}
        with z.open("reference.wav") as source, wav.open("xb") as dest:
            shutil.copyfileobj(source, dest, 1024 * 1024)
        hashes = {k: sha256(v).hexdigest() for k, v in files.items()}
        hashes["reference.wav"] = digest(wav)
        if info.get("sha256") != hashes:
            raise ValueError(INVALID)
        return name.strip(), files


def import_voice(lib, source, authorized):
    if authorized is not True:
        raise ValueError("Autorisation requise / Permission required")
    path = Path(source)
    with TemporaryDirectory(dir=lib.root) as tmp:
        return _import_voice(lib, path, Path(tmp) / "reference.wav")


def _import_voice(lib, path, audio):
    try:
        name, files = unpack(path, audio)
        with wave.open(str(audio)) as w:
            frames = w.getnframes()
            if w.getparams()[:3] != (1, 2, 24000) or frames < 24000:
                raise ValueError(INVALID)
            w.setpos(frames - 1)
            if len(w.readframes(1)) != 2:
                raise ValueError(INVALID)
    except (zipfile.BadZipFile, RuntimeError, EOFError, wave.Error, UnicodeError, json.JSONDecodeError) as e:
        raise ValueError(INVALID) from e
    fingerprint = digest(path)
    for row in lib.voices():
        if json.loads(row["metadata"]).get("package_sha256") == fingerprint:
            return row["id"]
    key, person = uid(), uid()
    with TemporaryDirectory(dir=lib.root) as tmp:
        voice = Path(tmp) / "voice"
        profile = Path(tmp) / "profile"
        voice.mkdir()
        (profile / "WAV").mkdir(parents=True)
        weights = voice / "conditionals.pt"
        restore(files["chatterbox.safetensors"], weights)
        picture = ""
        for filename in AVATARS & files.keys():
            pic = Path(tmp) / filename
            pic.write_bytes(files[filename])
            picture = store_picture(voice, pic)
        sample = digest(audio)
        ref = f"reference-{sample[:16]}.wav"
        shutil.copyfile(audio, profile / ref)
        audio.rename(voice / "sample.wav")
        meta = {
            "engine": "chatterbox-tts",
            "version": version("chatterbox-tts"),
            "device": "vcln",
            "operation": "import",
            "created": datetime.now(UTC).isoformat(),
            "sample_rate_hz": 24000,
            "duration_s": frames / 24000,
            "start_s": 0,
            "original_sha256": sample,
            "sample_sha256": sample,
            "archive_sha256": digest(weights),
            "package_sha256": fingerprint,
            "person": person,
            "voice": key,
            "reference": ref,
            "authorized": True,
            "revision": 1,
        }
        write_json(voice / "metadata.json", meta)
        dest = safe(lib.root, "Voices/" + key)
        target = lib.new_folder(name)
        for folder in (dest, target):
            folder.parent.mkdir(exist_ok=True)
        moved = []
        try:
            with lib.db() as db:
                db.execute(
                    "INSERT INTO people(id,name,portrait,reference,counter,directory) VALUES(?,?,?,?,1,?)",
                    (person, name, "", ref, target.name),
                )
                db.execute("INSERT INTO voices VALUES(?,?,1,?)", (key, person, json.dumps(meta)))
                db.execute("INSERT INTO voice_details VALUES(?,?,?)", (key, name, picture))
                for src, dst in ((profile, target), (voice, dest)):
                    src.rename(dst)
                    moved.append((src, dst))
        except Exception:
            for src, dst in reversed(moved):
                dst.rename(src)
            raise
    return key
