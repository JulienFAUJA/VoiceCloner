"""Alternate two unchanged VoiceCloner trees, with fresh workers and GPU safety checks."""

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_native import WORKFLOWS, check, gpu_temperature  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from voicecloner.jobs import spawn  # noqa: E402 - use the same local process group as VoiceCloner


def guarded_run(command):
    """Keep the monitor outside both timed processes. Terminate only our test job."""
    temperatures = [gpu_temperature()]
    failed = threading.Event()
    monitor = subprocess.Popen(
        ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits", "--loop-ms=500"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
    )

    def watch():
        try:
            for line in monitor.stdout:
                temperatures.append(float(line))
                if temperatures[-1] >= 80:
                    break
        finally:
            failed.set()

    reader = threading.Thread(target=watch, daemon=True)
    try:
        reader.start()
        child, job = spawn(command, stdout=subprocess.DEVNULL, env=dict(os.environ, CUDA_VISIBLE_DEVICES="-1"))
        try:
            while child.poll() is None:
                if failed.wait(.05):
                    raise SystemExit(f"GPU monitor stopped, max {max(temperatures)} °C")
            check(child.returncode == 0 and not failed.is_set(), "trial failed")
        finally:
            job.Close()
            child.wait(timeout=10)
    finally:
        monitor.terminate()
        monitor.wait(timeout=5)
        reader.join(timeout=5)
        monitor.stdout.close()
    check(max(temperatures) < 80, "temperature limit")
    return temperatures


def run_pair(args):
    baseline = args.baseline.resolve(strict=True)
    check(baseline != ROOT and args.runs >= 3, "use different trees and at least three trials")
    paths = [baseline, ROOT]
    names = ["baseline", "candidate"]
    logs = [args.output.with_name(f"{args.output.name}-{name}.jsonl") for name in names]
    logs[0].parent.mkdir(exist_ok=True, parents=True)
    check(not any(p.exists() for p in logs), "use a fresh output prefix")
    durations = [[], []]
    expected = None
    with tempfile.TemporaryDirectory() as temp:
        for pair in range(args.runs):
            for variant in (0, 1) if pair % 2 == 0 else (1, 0):
                log = Path(temp) / f"{pair}-{variant}.jsonl"
                cmd = [
                    sys.executable, "-I", "-X", "utf8", "-u", str(ROOT / "tools" / "benchmark_native.py"),
                    "--app", str(paths[variant]), "--runs", "1", "--log", str(log),
                    "--workflow", args.workflow,
                ]
                if args.studio:
                    cmd.append("--studio")
                temperatures = guarded_run(cmd)
                result = json.loads(log.read_text(encoding="utf-8"))
                result.update(pair=pair + 1, monitor_samples=len(temperatures), gpu_max_c=max(temperatures))
                with logs[variant].open("a", encoding="utf-8") as file:
                    print(json.dumps(result), file=file)
                keys = ["workflow", "input_bytes", "sources"]
                if args.workflow == "extraction":
                    keys.extend(["decoded", "batch", "clips"])
                else:
                    keys.extend(["formats", "frames", "reference", "passage", "waveform", "progress"])
                    if args.workflow == "library":
                        keys.append("batch")
                output = {k: result[k] for k in keys}
                if expected is None:
                    expected = output
                check(expected == output, "sources or outputs differ")
                durations[variant].append(result["seconds"])
                print(pair + 1, names[variant], result["seconds"], result["gpu_max_c"], flush=True)
    before, after = map(statistics.median, durations)
    print("Medians", before, after, "speedup", before / after)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New filename prefix for both logs")
    parser.add_argument("--runs", type=int, default=6)
    parser.add_argument("--studio", action="store_true")
    parser.add_argument("--workflow", choices=WORKFLOWS, default="reference")
    run_pair(parser.parse_args())
