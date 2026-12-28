"""Time a real, fresh assemble worker, waveform calculation and passage selection."""

import argparse
import csv
import hashlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import wave
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

import numpy as np
import soundfile  # noqa: F401 - already imported in a running desktop

FORMATS = [(48000, 2), (16000, 1), (44100, 2), (24000, 1), (48000, 1), (22050, 1)]
CLIPS = 72
WORKFLOWS = ("reference", "library", "extraction")


def fixtures(directory, *, studio=False):
    """Uncorrelated noise, amplitude modulation and pauses. No voices or music."""
    rng = np.random.default_rng(20261228)
    for index in range(CLIPS):
        rate, channels = (24000, 1) if studio else FORMATS[index % len(FORMATS)]
        frames = int(rate * (1.75 + (index * 37 % 97) / 25)) + index % 11
        t = np.arange(frames, dtype=np.float64) / rate
        envelope = np.interp(t, np.arange(0, 7, .125), rng.uniform(.03, 1, 56))
        envelope[(t < .032) | ((t > .83) & (t < 1.08)) | (t > t[-1] - .015)] = 0
        data = rng.standard_normal((frames, channels)) * envelope[:, None] * 6500
        with wave.open(str(directory / f"Extrait-{index + 1}.wav"), "wb") as file:
            file.setparams((channels, 2, rate, 0, "NONE", ""))
            file.writeframes(np.clip(np.rint(data), -32768, 32767).astype("<i2").tobytes())


def extract_fixture(path):
    rng = np.random.default_rng(9988)
    with wave.open(str(path), "wb") as file:
        file.setparams((2, 2, 48000, 0, "NONE", ""))
        for i in range(32):
            file.writeframesraw(bytes(4 * (36000 + 19 * i)))
            samples = rng.integers(-16000, 16000, (99001 + i * 1201, 2), dtype="<i2")
            file.writeframesraw(samples.tobytes())


def gpu_temperature():
    command = ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"]
    reading = max(map(float, subprocess.check_output(command, timeout=5).splitlines()))
    if reading >= 80:
        raise SystemExit(f"GPU {reading} °C")
    return reading


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def build_info(app):
    """Identify the exact application and optional native modules, outside timing."""
    from voicecloner.config import digest

    files = [app / "VERSION", app / "main.py", *sorted((app / "voicecloner").rglob("*.py"))]
    source = hashlib.sha256()
    for path in files:
        source.update(path.relative_to(app).as_posix().encode() + b"\0" + digest(path).encode())
    info = {"code_sha256": source.hexdigest(), "native_enabled": False}
    dll = app / "voicecloner" / "_native" / "voicecloner_audio.dll"
    if dll.is_file():
        from voicecloner import native_audio

        info["dll_sha256"] = digest(dll)
        if native_audio._enabled() and (modules := native_audio._resampler()):
            util, swr = modules
            info.update(native_enabled=True, avutil=util.avutil_version(), swresample=swr.swresample_version())
    return info


def run_worker(app, home, request):
    worker = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-u", str(app / "main.py"), "--worker"],
        cwd=app, env=dict(os.environ, VC_HOME=str(home)), input=json.dumps(request) + "\n",
        encoding="utf-8", capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    check(worker.returncode == 0, worker.stderr[-1500:])
    return [json.loads(line) for line in worker.stdout.splitlines()]


def measure(app, home, lib, person, names, *, started=None):
    from voicecloner.library import Library
    from voicecloner.media import pcm_preview
    from voicecloner.passage import _Envelope

    start = perf_counter()
    events = run_worker(app, home, {"op": "assemble", "person": person, "selected": names})
    check(events[-1] == {"result": person}, "worker result")
    assembled = perf_counter()
    restored = Library(home)
    reference = restored.folder(person) / restored.people()[person]["reference"]
    peaks = []
    task = _Envelope(reference)
    task.result.ready.connect(lambda data: peaks.extend(data[1]))
    task.run()
    displayed = perf_counter()
    passage = home / "passage.wav"
    check(pcm_preview(reference, passage, 7.351, 12.421, lambda: False), "preview")
    end = perf_counter()

    from voicecloner.config import digest

    check(len(peaks) == 1600 and max(peaks) == 1, "waveform")
    check(len(events) == CLIPS + 1, "progress")
    check(events[:-1] == [
        {"progress": i * 100 // CLIPS, "message": name} for i, name in enumerate(names)
    ], "progress order")
    if started is not None:
        # Published filenames include a folder-dependent batch id. Compare their order above.
        for i, event in enumerate(events[:-1]):
            event["message"] = f"clip-{i + 1}"
    check(lib.people()[person]["reference"] == reference.name, "persistence")
    with wave.open(str(reference)) as wav, wave.open(str(passage)) as part:
        check(wav.getparams()[:3] == part.getparams()[:3] == (1, 2, 24000), "format")
        wav.setpos(round(7.351 * 24000))
        check(part.getnframes() == round(12.421 * 24000), "length")
        check(wav.readframes(part.getnframes()) == part.readframes(part.getnframes()), "selection")
        frames = wav.getnframes()
    return {
        "seconds": end - (start if started is None else started), "worker_s": assembled - start,
        "reopen_waveform_s": displayed - assembled, "preview_s": end - displayed,
        "frames": frames, "reference": digest(reference), "passage": digest(passage),
        "waveform": hashlib.sha256(np.array(peaks, dtype="<f8").tobytes()).hexdigest(),
        "progress": hashlib.sha256(json.dumps(events[:-1]).encode()).hexdigest(),
    }


def check_batch(lib, key):
    from voicecloner.config import digest

    folder = lib.project_dir(key)
    state = lib.load(key)
    check(state == json.loads((folder / "manifest.json").read_text("utf-8")), "JSON state")
    with (folder / "manifest.csv").open(encoding="utf-8-sig", newline="") as stream:
        table = list(csv.DictReader(stream))
    normalized = []
    for row, clip in zip(table, state["clips"], strict=True):
        # Silence-only exports have no speaker/text keys. The CSV keeps blank columns.
        check(all(value == ("" if clip.get(k) is None else str(clip[k])) for k, value in row.items()), "CSV")
        check(clip["sha256"] == digest(folder / clip["path"]), "batch PCM")
        if clip["published"]:
            check(clip["sha256"] == digest(lib.root / clip["published"]), "published PCM")
        normalized.append({k: v for k, v in clip.items() if k not in ("id", "batch_id", "person", "published")})
    return hashlib.sha256(json.dumps(normalized, sort_keys=True).encode()).hexdigest()


def library_run(app, home, lib, person, folder):
    from voicecloner.media import ordered_audio_files

    started = perf_counter()
    key = lib.import_batch(folder)
    state = lib.load(key)
    imported = perf_counter()
    for clip in state["clips"]:
        state = lib.edit(key, state["revision"], "assign", person, clip["id"])
    assigned = perf_counter()
    lib.validate(key, state["revision"])
    names = [p.name for p in ordered_audio_files(lib.folder(person) / "WAV")]
    validated = perf_counter()
    result = measure(app, home, lib, person, names, started=started)
    check(lib.load(key)["validated"], "validation")
    result.update(import_s=imported - started, assign_s=assigned - imported,
                  validate_s=validated - assigned, batch=check_batch(lib, key))
    return result


def extraction_run(app, home, lib):
    from voicecloner.config import digest

    source = home / "Input.wav"
    extract_fixture(source)
    before = digest(source)
    first = gpu_temperature()
    started = perf_counter()
    events = run_worker(app, home, {
        "op": "import_batch", "source": str(source), "precise": False,
        "start": .15, "seconds": 100, "percent": 87,
    })
    key = events[-1]["result"]
    state = lib.load(key)
    elapsed = perf_counter() - started
    check(len(state["clips"]) == 28 and digest(source) == before, "extraction")
    return {
        "seconds": elapsed, "sources": before, "input_bytes": source.stat().st_size,
        "batch": check_batch(lib, key), "clips": len(state["clips"]),
        "decoded": digest(lib.project_dir(key) / "Source" / "audio.wav"),
        "gpu_c": [first, gpu_temperature()], "utc": datetime.now(timezone.utc).isoformat(),
    }


def trial(app, studio=False, workflow="reference"):
    from voicecloner.config import digest
    from voicecloner.library import Library
    from voicecloner.media import ordered_audio_files

    with tempfile.TemporaryDirectory() as temp:
        home = Path(temp)
        lib = Library(home)
        if workflow == "extraction":
            return extraction_run(app, home, lib)
        person = lib.save("Profil synthétique")
        folder = home / "Clips" if workflow == "library" else lib.folder(person) / "WAV"
        folder.mkdir(exist_ok=True)
        fixtures(folder, studio=studio)
        sources = ordered_audio_files(folder)
        before = [digest(p) for p in sources]
        initial = gpu_temperature()
        if workflow == "library":
            result = library_run(app, home, lib, person, folder)
        else:
            result = measure(app, home, lib, person, [p.name for p in sources])
        result["gpu_c"] = [initial, gpu_temperature()]
        check(before == [digest(p) for p in sources], "originals changed")
        result["sources"] = hashlib.sha256("".join(before).encode()).hexdigest()
        result["input_bytes"] = sum(p.stat().st_size for p in sources)
        result["formats"] = "studio" if studio else "mixed"
        result["utc"] = datetime.now(timezone.utc).isoformat()
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--studio", action="store_true", help="Control with 72 mono 24 kHz files")
    parser.add_argument("--workflow", choices=WORKFLOWS, default="reference")
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    app = args.app.resolve(strict=True)
    sys.path.insert(0, str(app))
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    from voicecloner import __version__

    args.log.parent.mkdir(exist_ok=True, parents=True)
    times = []
    with args.log.open("x", encoding="utf-8") as log:
        for _ in range(args.runs):
            trial_data = dict(version=__version__, workflow=args.workflow, **trial(app, args.studio, args.workflow))
            trial_data.update(build_info(app))
            times.append(trial_data["seconds"])
            print(json.dumps(trial_data), file=log, flush=True)
            print(trial_data, flush=True)
    print("median", statistics.median(times))


if __name__ == "__main__":
    main()
