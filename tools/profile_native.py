"""Separate instrumentation runs. These are never timings for the performance gate."""

import argparse
import cProfile
import hashlib
import json
import os
import pstats
import sys
import tempfile
import wave
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

import numpy as np
import psutil

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_native import check, extract_fixture, fixtures, gpu_temperature  # noqa: E402


def profile(action):
    process = psutil.Process()
    before = process.io_counters()
    rss = process.memory_info().rss
    profiler = cProfile.Profile()
    start = perf_counter()
    cpu = process_time()
    result = profiler.runcall(action)
    elapsed = perf_counter() - start
    cpu_s = process_time() - cpu
    after = process.io_counters()
    memory = process.memory_info()
    stages = {}
    for (path, _, name), (_, count, own, total, _) in pstats.Stats(profiler).stats.items():
        if Path(path).stem in ("library", "media", "native_audio", "passage", "wave", "config"):
            if name in (
                "assemble", "ordered_audio_files", "copy_pcm", "concatenate", "save", "digest",
                "copy_checked", "run", "run_progress", "probe_data", "analyze", "decode", "manifest",
                "trim_audio", "readframes", "writeframesraw", "convert_wav", "peak_bins",
                "import_batch", "extract", "_speech_ranges", "pcm_preview", "silence_ranges",
                "staged_digest", "speech_samples", "probe_pcm", "_copy_digest", "wav_duration",
            ):
                stages[f"{Path(path).stem}.{name}"] = {"calls": count, "self_s": own, "total_s": total}
    return {
        "wall_s": elapsed, "process_cpu_s": cpu_s, "rss_before": rss, "rss_after": memory.rss,
        "process_peak_wset": memory.peak_wset, "read_bytes": after.read_bytes - before.read_bytes,
        "write_bytes": after.write_bytes - before.write_bytes, "inclusive": stages,
    }, result


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def long_fixture(path):
    rng = np.random.default_rng(550)
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 24000, 0, "NONE", ""))
        for _ in range(600):
            count = int(rng.integers(10, 52000))
            file.writeframesraw(rng.integers(-3000, 3000, count, dtype="<i2").tobytes())
            quiet = int(rng.choice([14400, 14401, 14399, 24000, 19330, 10000, 30000]))
            sample = int(rng.choice([-582, -581, -111, 0, 222, 581, 582]))
            file.writeframesraw(sample.to_bytes(2, "little", signed=True) * quiet)


def analysis_profile(home):
    """Intercept the exact tensor input for comparison. No inference and no loading of weights."""
    from voicecloner import __version__, media, speech
    from voicecloner.config import digest

    path = home / "noise.wav"
    long_fixture(path)
    with wave.open(str(path), "rb") as wav:
        frames = wav.getnframes()
        duration = frames / wav.getframerate()
    data = {"version": __version__, "gpu_before": gpu_temperature(), "frames": frames, "input": digest(path)}
    with patch.object(speech, "precise_ranges", lambda samples, *_: samples):
        data["prepare_model_input"], samples = profile(lambda: media.analyze(path, duration, True, None))
    data["samples"] = len(samples)
    data["float32_bytes"] = samples.nbytes
    data["model_input_sha256"] = hashlib.sha256(memoryview(samples)).hexdigest()
    del samples
    data["silence"], (rows, _) = profile(lambda: media.analyze(path, duration, False, None))
    data["segments"] = len(rows)
    data["ranges_sha256"] = fingerprint([(r["start_us"], r["end_us"]) for r in rows])
    data["gpu_after"] = gpu_temperature()
    return data


def scenarios(home):
    from voicecloner import __version__, media
    from voicecloner.config import digest
    from voicecloner.library import Library
    from voicecloner.passage import _Envelope

    lib = Library(home)
    key = lib.save("Profil synthétique")
    folder = lib.folder(key)
    fixtures(folder / "WAV")
    names = [p.name for p in media.ordered_audio_files(folder / "WAV")]
    data = {"version": __version__, "gpu_before": gpu_temperature()}
    data["assembly"], _ = profile(lambda: lib.assemble(key, names, lambda *_: None))
    path = folder / lib.people()[key]["reference"]
    data["reference"] = digest(path)
    task = _Envelope(path)
    peaks = []
    task.result.ready.connect(lambda pair: peaks.extend(pair[1]))
    data["waveform"], _ = profile(task.run)
    check(len(peaks) == 1600, "waveform")
    data["peaks"] = fingerprint(peaks)
    data["preview"], ok = profile(lambda: media.pcm_preview(path, home / "part.wav", 7.351, 12.421, lambda: False))
    check(ok, "preview")
    data["gpu_mid"] = gpu_temperature()
    source = home / "Input.wav"
    extract_fixture(source)
    data["source"] = digest(source)
    data["extraction"], batch = profile(
        lambda: lib.import_batch(source, precise=False, start=.15, seconds=100, percent=87)
    )
    clips = lib.load(batch)["clips"]
    data["clips"] = len(clips)
    data["segments"] = fingerprint([
        [row[k] for k in ("path", "start_us", "end_us", "duration_s", "sha256")] for row in clips
    ])
    data["gpu_after"] = gpu_temperature()
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--analysis", action="store_true", help="Profile only audio up to the model boundary")
    args = parser.parse_args()
    sys.path.insert(0, str(args.app.resolve(strict=True)))
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    with tempfile.TemporaryDirectory() as temp:
        report = (analysis_profile if args.analysis else scenarios)(Path(temp))
    with args.log.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2)
    print(json.dumps(report, indent=2))
