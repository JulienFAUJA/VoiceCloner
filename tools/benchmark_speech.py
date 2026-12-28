"""Reproduce the two-speaker CPU comparison on Windows using a local Flite video."""

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if sys.flags.isolated:
    sys.path.insert(0, str(HERE))

from benchmark_native import build_info, check, gpu_temperature
from compare_native import guarded_run

MEDIA_SHA256 = "437e593b5dd57298f7b0523ad5c05e866c10b2c7b4a79d53e42becff04c759c2"
LINES = [
    "The museum opens early today. Which room should we visit first?",
    "Let us start with the maps on the second floor.",
    "That sounds good. I want to see the old harbor.",
    "There is a model of the lighthouse near the window.",
    "Can we take a photograph of the little boats?",
    "Yes, if we turn off the flash on the camera.",
    "We have enough time to visit the garden before lunch.",
    "Great. I will meet you at the green gate in ten minutes.",
]


def fixture(ffmpeg, folder):
    folder.mkdir()
    dest = folder / "dialogue.webm"
    if dest.exists():
        raise FileExistsError(dest)
    rows = []
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)

        def run(*args):
            subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-n", "-threads", "1", *args],
                           cwd=root, check=True, timeout=30)

        with wave.open(str(root / "speech.wav"), "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", ""))
            file.writeframesraw(bytes(2 * 8000))
            for i, line in enumerate(LINES):
                name = ("rms", "slt")[i % 2]
                (root / "line.txt").write_text(line, encoding="ascii")
                run("-f", "lavfi", "-i", f"flite=textfile=line.txt:voice={name}",
                    "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", f"{i}.wav")
                with wave.open(str(root / f"{i}.wav"), "rb") as source:
                    current = file.tell()
                    file.writeframesraw(source.readframes(source.getnframes()))
                    rows.append(dict(start_frame=current, end_frame=file.tell(), speaker=name, sentence=line))
                file.writeframesraw(bytes(2 * 8000))
            frames = file.tell()
        run("-f", "lavfi", "-i", "color=color=0x143044:size=320x180:rate=5", "-i", "speech.wav",
            "-map", "0:v", "-map", "1:a", "-c:v", "libvpx-vp9", "-threads:v", "1",
            "-cpu-used", "5", "-c:a", "libopus", "-ac", "2", "-ar", "48000", "-b:a", "96k",
            "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
            "-map_metadata", "-1", "-t", str(frames / 16000), str(dest.resolve()))
    entry = dict(voices=["rms", "slt"], sample_rate=16000, frames=frames, seconds=frames / 16000,
                 lines=rows, size=dest.stat().st_size, sha256=hashlib.sha256(dest.read_bytes()).hexdigest())
    with (folder / "fixture.json").open("x", encoding="utf-8") as file:
        json.dump(entry, file, indent=2)
    return entry


def identify(app):
    info = build_info(app)
    package = app / "voicecloner"
    info["catalog_sha256"] = hashlib.sha256((package / "catalog.json").read_bytes()).hexdigest()
    turns = package / "_native" / "voicecloner_turns.dll"
    if turns.is_file():
        info["turns_sha256"] = hashlib.sha256(turns.read_bytes()).hexdigest()
    return info


def compare(args):
    baseline = args.baseline.resolve(strict=True)
    check(baseline != ROOT and args.runs >= 3, "use two separate trees and at least three pairs")
    check((baseline / "VERSION").read_text("utf-8").strip() == "v0.6.0b7", "expected v0.6.0b7")
    check(os.environ.get("VC_THREADS") in (None, "", "4"), "use four threads or the application default")
    check(os.environ.get("VC_MODELS"), "set VC_MODELS to a local, installed speech catalog")
    os.environ.update(CUDA_VISIBLE_DEVICES="-1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    apps = [baseline, ROOT]
    stamps = [identify(app) for app in apps]
    check(not stamps[0]["native_enabled"] and stamps[1]["native_enabled"], "unexpected audio backend")
    check(stamps[0]["catalog_sha256"] == stamps[1]["catalog_sha256"], "different models")
    check("turns_sha256" in stamps[1], "missing diarization DLL")
    gpu_temperature()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    timings = [[], []]
    memory = [[], []]
    reference = None
    with tempfile.TemporaryDirectory() as work, output.open("x", encoding="utf-8") as log:
        source = Path(work) / "media"
        # Generation is outside the timer. Both versions fetch the original WebM for every trial.
        entry = fixture(str(args.ffmpeg_flite.resolve(strict=True)), source)
        check(entry["sha256"] == MEDIA_SHA256, "different Flite build or fixture")
        gpu_temperature()
        for pair in range(args.runs):
            for order, variant in enumerate((0, 1) if pair % 2 == 0 else (1, 0), 1):
                dest = Path(work) / f"{pair}-{variant}.json"
                temps = guarded_run([
                    sys.executable, "-B", "-I", "-X", "utf8", str(HERE / "speech_trial.py"),
                    str(apps[variant]), str(source), str(dest),
                ])
                row = json.loads(dest.read_text("utf-8"))
                row.update(stamps[variant], pair=pair + 1, order=order, gpu_max_c=max(temps),
                           monitor_samples=len(temps))
                print(json.dumps(row, ensure_ascii=False, allow_nan=False), file=log, flush=True)
                os.fsync(log.fileno())
                check(identify(apps[variant]) == stamps[variant], "application modified during measurement")
                check(row["source"] == MEDIA_SHA256 and row["requests"] == [entry["size"]] * 2, "retrieval")
                check(row["loaded"] == ["ctranslate2", "faster_whisper", "sherpa_onnx"], "libraries")
                check(len(row["output"]["turns"]) == len(row["output"]["clips"]) == 8, "missing clips")
                check(sum(map(len, row["words"])) == 82, "unexpected alignment")
                check(row["worker"]["native_resample"] is bool(variant), "resampling fallback")
                if variant:
                    check(row["worker"]["native_diarization"], "diarization fallback")
                    check(row["worker"]["lanes"] == 4 and row["worker"]["prepared"], "CPU scheduling")
                fields = ("source", "config", "threads", "requests", "progress", "loaded", "output", "words")
                result = {key: row[key] for key in fields}
                if reference is None:
                    reference = result
                check(result == reference, "input, execution or output mismatch")
                timings[variant].append(row["seconds"])
                memory[variant].append(row["worker"]["peak_wset"] / 2**20)
                print(pair + 1, row["version"], round(row["seconds"], 6), "s", max(temps), "°C", flush=True)
    before, after = map(statistics.median, timings)
    print("Medians (s)", before, after, "speedup", before / after)
    print("Median worker peak (MiB)", *map(statistics.median, memory))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="Local clean v0.6.0b7 tree")
    parser.add_argument("--ffmpeg-flite", type=Path, required=True, help="FFmpeg 8.0.1 full, fixture creation only")
    parser.add_argument("--output", type=Path, required=True, help="New JSONL log")
    parser.add_argument("--runs", type=int, default=3)
    compare(parser.parse_args())
