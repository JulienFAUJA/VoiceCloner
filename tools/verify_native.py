"""Read-only check of the mixed WAV benchmark, paired logs and per-file PCM proof."""

import argparse
import hashlib
import json
import math
import statistics
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {"schema", "workflow", "baseline_seconds", "candidate_seconds", "same_workload",
          "fidelity_passed", "evidence", "measured_at"}
OUTPUTS = ("sources", "input_bytes", "frames", "reference", "passage", "waveform", "progress")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read_lines(path):
    rows = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    require(len(rows) >= 3, f"Insufficient measurements in {path.name}")
    return rows


def replay_audio(proof, initial):
    """Recreate the raw conversion and peak proof independently of the timed worker."""
    import os
    import sys
    import tempfile
    import wave

    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
    import numpy as np
    from benchmark_native import fixtures, gpu_temperature
    from voicecloner import media, native_audio
    from voicecloner.config import digest

    require(digest(native_audio._DLL) == proof["dll_sha256"], "Local DLL differs from PCM proof")
    temperatures = [gpu_temperature()]
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        fixtures(folder)
        files = media.ordered_audio_files(folder)
        reference = folder / "reference.wav"
        with wave.open(str(reference), "wb") as target:
            target.setparams((1, 2, 24000, 0, "NONE", ""))
            for path, (name, source, frames, converted) in zip(files, proof["clips"], strict=True):
                require(path.name == name and digest(path) == source, f"Source {name}")
                expected = media.run(media.FF + [
                    "-protocol_whitelist", "file,pipe", "-i", str(path), "-map", "0:a:0", "-vn",
                    "-ac", "1", "-ar", "24000", "-f", "s16le", "pipe:1",
                ])
                require(len(expected) == 2 * frames, f"Length {name}")
                require(hashlib.sha256(expected).hexdigest() == converted, f"Decoder {name}")
                require(native_audio.convert_wav(path, 24000) == expected, f"DLL conversion {name}")
                target.writeframesraw(expected)
                temperatures.append(gpu_temperature())
        require(digest(reference) == initial["reference"], "Reconstructed reference")
        expected_bins = np.zeros(1600, dtype=np.float32)
        with wave.open(str(reference), "rb") as wav:
            total = wav.getnframes()
            for start in range(0, total, 65536):
                pcm = np.frombuffer(wav.readframes(65536), "<i2").astype(np.float32) / 32768
                bins = np.arange(start, start + len(pcm), dtype=np.int64) * 1600 // total
                np.maximum.at(expected_bins, bins, np.abs(pcm))
        actual = np.zeros_like(expected_bins)
        with reference.open("rb") as stream:
            require(native_audio.pcm_peaks(stream, actual, lambda: False), "Native peak calculation")
        np.testing.assert_array_equal(actual, expected_bins, strict=True)
        normalized = (actual / max(float(actual.max()), .001)).astype("<f8")
        require(hashlib.sha256(normalized.tobytes()).hexdigest() == initial["waveform"], "Waveform")
        passage = folder / "passage.wav"
        require(media.pcm_preview(reference, passage, 7.351, 12.421, lambda: False), "Preview")
        require(digest(passage) == initial["passage"], "Preview bytes")
    temperatures.append(gpu_temperature())
    return {"clips_equal": len(files), "frames_equal": total, "peaks_equal": len(actual),
            "preview_equal": True, "gpu_max_c": max(temperatures)}


def verify(prefix, dll=None, *, gate=None, series="pcm", replay=False):
    def file(suffix):
        return prefix.with_name(f"{prefix.name}-{suffix}")

    if gate is None:
        gate = json.loads(file("native-perf-gate.json").read_text("utf-8"))
    require(set(gate) == FIELDS and type(gate["schema"]) is int and gate["schema"] == 1, "Schema")
    require(gate["same_workload"] is True and gate["fidelity_passed"] is True, "Missing parity")
    require(isinstance(gate["workflow"], str) and gate["workflow"].strip(), "Workflow")
    report = file("native-perf.md")
    require(gate["evidence"] == report.resolve().relative_to(ROOT).as_posix(), "Evidence path")
    text = report.read_text("utf-8")
    proof = json.loads(file(f"parity-{series}.json").read_text("utf-8"))
    clips = proof["clips"]
    require([c[0] for c in clips] == [f"Extrait-{i}.wav" for i in range(1, 73)], "Fixture order")
    require(proof["max_sample_error"] == 0 and all(c[2] > 0 for c in clips), "PCM mismatch")
    if dll:
        require(hashlib.sha256(dll.read_bytes()).hexdigest() == proof["dll_sha256"], "Local DLL")
    initial = read_lines(file("baseline-initial.jsonl"))
    first = initial[0]
    require(sum(c[2] for c in clips) == first["frames"], "PCM frame count")
    require(hashlib.sha256("".join(c[1] for c in clips).encode()).hexdigest() == first["sources"], "Inputs")
    require(all(first[k] == proof[k] for k in ("reference", "waveform")), "Parity file")
    attempts = []
    medians = []
    for variant in ("baseline", "candidate"):
        path = file(f"{series}-{variant}.jsonl")
        require(path.name in text, "Unreferenced results")
        rows = read_lines(path)
        seconds = [r["seconds"] for r in rows]
        require(gate[f"{variant}_seconds"] == seconds, f"Incomplete or changed {variant} series")
        require(len({(r["code_sha256"], r["version"]) for r in rows}) == 1, "Mixed builds")
        medians.append(statistics.median(seconds))
        for i, row in enumerate(rows, 1):
            elapsed = row["seconds"]
            parts = [row[k] for k in ("worker_s", "reopen_waveform_s", "preview_s")]
            require(all(math.isfinite(x) and x > 0 for x in parts), "Invalid timing")
            require(math.isclose(elapsed, sum(parts), abs_tol=1e-8), "Timing does not cover all stages")
            require(row["workflow"] == "reference" and row["formats"] == "mixed", "Wrong workload")
            require(row["pair"] == i and row["monitor_samples"] >= 2, "Pair or monitor")
            require(all(math.isfinite(t) and t < 80 for t in [*row["gpu_c"], row["gpu_max_c"]]), "Thermal")
            require(row["native_enabled"] is (variant == "candidate"), "Backend")
            if variant == "candidate":
                require(row["dll_sha256"] == proof["dll_sha256"], "Untested DLL")
            stamp = datetime.fromisoformat(row["utc"])
            require(stamp.tzinfo is not None, "Timestamp without timezone")
            attempts.append((stamp, i, variant, row))
    require(len(gate["baseline_seconds"]) == len(gate["candidate_seconds"]), "Unpaired runs")
    order = [(i, v) for i in range(1, len(attempts) // 2 + 1)
             for v in (("baseline", "candidate") if i % 2 else ("candidate", "baseline"))]
    attempts.sort(key=lambda trial: trial[0])
    require([(i, v) for _, i, v, _ in attempts] == order, "Trials were not alternated")
    require(datetime.fromisoformat(gate["measured_at"]) == attempts[-1][0], "Last measurement time")
    for row in initial + [r for _, _, _, r in attempts]:
        for field in OUTPUTS:
            require(row[field] == first[field], f"Mismatch in {field}")
    result = {"pairs": len(order) // 2, "baseline_median": medians[0], "candidate_median": medians[1],
              "speedup": medians[0] / medians[1], "gpu_max_c": max(r["gpu_max_c"] for _, _, _, r in attempts)}
    if replay:
        result["replay"] = replay_audio(proof, first)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path, help="Common prefix such as docs/rapports/2026-12-28")
    parser.add_argument("--dll", type=Path, help="Also match the local DLL with the measured binary")
    parser.add_argument("--series", default="pcm", help="Name used by the paired logs and the PCM proof")
    parser.add_argument("--replay", action="store_true", help="Check all synthetic PCM samples against FFmpeg")
    options = parser.parse_args()
    print(json.dumps(verify(options.prefix, options.dll, series=options.series, replay=options.replay), indent=2))
