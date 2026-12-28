"""Fresh, CPU-only worker and whole-pipeline trial for benchmark_speech.py.

The only transport substitution is a loopback GET instead of a public video.
No production URL validation, model, or output is replaced on disk.
"""

import hashlib
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit


def run_worker(app, link):
    parsed = urlsplit(link)
    if not parsed.port or link != f"http://127.0.0.1:{parsed.port}/dialogue.webm":
        raise ValueError("Loopback fixture only")
    sys.path.insert(0, str(app))
    from voicecloner.config import HOME, setup

    setup()
    from voicecloner import media, worker

    trace = {"spans": {}, "words": [], "prepared": False, "native_diarization": False, "lanes": 1}
    now = time.perf_counter
    original_download = media.download
    original_run = media.run_progress
    original_id = media.youtube_video_id
    token = "TestLocal01"

    def source_id(url):
        if url != link:
            raise ValueError("Unknown source")
        return original_id("https://www.youtube.com/watch?v=" + token)

    def local_progress(args, consume):
        if "yt_dlp" in args:
            if args[-1] != "https://www.youtube.com/watch?v=" + token or args[-2] != "--":
                raise ValueError("Unexpected downloader command")
            args = [*args[:-2], "--proxy", "", "--force-generic-extractor", "--", link]
        elif any("://" in str(arg) for arg in args):
            raise ValueError("Unexpected transport")
        return original_run(args, consume)

    def retrieve(url, folder, report):
        path, _ = original_download(url, folder, report)
        trace["retrieved"] = hashlib.sha256(path.read_bytes()).hexdigest()
        return path, "dialogue.webm"

    def instrument(module, name):
        original = getattr(module, name)

        def measured(*args, **kwargs):
            start = now()
            try:
                result = original(*args, **kwargs)
                if name == "run":
                    trace["native_diarization"] = True
                if name == "require" and "voicecloner.preload" in sys.modules:
                    state = sys.modules["voicecloner.preload"]._active.get()
                    trace["prepared"] = bool(state and state.ready and state.ready.sessions)
                if name == "_transcripts":
                    trace["lanes"] = args[-1]
                if name == "word_ranges":
                    trace["words"].append([
                        [w.word, float(w.start), float(w.end), float(w.probability)] for w in args[0]
                    ])
                if name == "speech_samples":
                    trace["native_resample"] = result is not None
                if name == "_speaker_turns":
                    trace["turns"] = [[int(a), int(b), int(c)] for a, b, c in result]
                    trace["input16"] = hashlib.sha256(memoryview(args[0])).hexdigest()
                return result
            finally:
                trace["spans"][name] = [start, now()]

        setattr(module, name, measured)

    media.youtube_video_id = source_id
    media.download = retrieve
    media.run_progress = local_progress
    for fn in ("download", "probe_data", "decode", "analyze", "extract"):
        instrument(media, fn)
    original_analyze = media.analyze

    def analyze(*args, **kwargs):
        from voicecloner import speech

        if hasattr(speech, "_transcripts"):
            from voicecloner import fast_diar

            instrument(fast_diar, "run")
            instrument(speech, "_transcripts")
        if (app / "voicecloner" / "native_audio.py").is_file():
            from voicecloner import native_audio

            instrument(native_audio, "speech_samples")
        for fn in ("require", "_speaker_turns", "_recognize_turns", "word_ranges"):
            instrument(speech, fn)
        return original_analyze(*args, **kwargs)

    media.analyze = analyze
    result = worker.main()
    trace["end"] = now()
    trace["cpu_s"] = time.process_time()
    import psutil

    proc = psutil.Process()
    trace["peak_wset"] = proc.memory_info().peak_wset
    trace["read_bytes"] = proc.io_counters().read_bytes
    trace["write_bytes"] = proc.io_counters().write_bytes
    engines = {"torch", "onnxruntime", "transformers", "faster_whisper", "sherpa_onnx", "ctranslate2"}
    trace["loaded"] = sorted(set(sys.modules) & engines)
    (HOME / "trace.json").write_text(json.dumps(trace), "utf-8")
    return result


def run_trial(app, source, output):
    import csv
    import subprocess
    import tempfile
    import threading
    import wave
    from datetime import datetime, timezone
    from http.server import BaseHTTPRequestHandler, HTTPServer

    sys.path.insert(0, str(app))
    from voicecloner import __version__
    from voicecloner.config import digest
    from voicecloner.library import Library

    clock = time.perf_counter
    expected = json.loads((source / "fixture.json").read_text("utf-8"))
    video = source / "dialogue.webm"
    requests = []
    config = dict(precise=True, speakers=2, language="en", device="cpu", track=0,
                  start=0, seconds=0, percent=100, install_speech=False)

    def check(test, why):
        if not test:
            raise RuntimeError(why)

    class Fixture(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path != "/dialogue.webm":
                self.send_error(404)
                return
            data = video.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "video/webm")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            requests.append(len(data))

    def submit(home, command, payload):
        proc = subprocess.run(
            [sys.executable, "-B", "-I", "-X", "utf8", "-u", *command],
            env=dict(os.environ, VC_HOME=str(home), NO_PROXY="127.0.0.1,localhost", CUDA_VISIBLE_DEVICES="-1"),
            cwd=app, text=True, encoding="utf-8", input=json.dumps(payload) + "\n",
            capture_output=True, timeout=360, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if proc.returncode:
            raise RuntimeError(proc.stderr[-2000:] + proc.stdout[-600:])
        messages = [json.loads(line) for line in proc.stdout.splitlines()]
        check("result" in messages[-1], "worker result missing")
        return messages[-1]["result"], messages[:-1]

    def verify(lib, key, people, heard):
        project = lib.project_dir(key)
        state = lib.load(key)
        check(state["validated"] and state["plan"] is None, "validation missing")
        check(state == json.loads((project / "manifest.json").read_text("utf-8")), "SQLite/JSON")
        with (project / "manifest.csv").open("r", encoding="utf-8-sig", newline="") as stream:
            table = list(csv.DictReader(stream))
        clips = []
        for row, clip in zip(table, state["clips"], strict=True):
            check(all(value == ("" if clip.get(k) is None else str(clip[k])) for k, value in row.items()), "CSV")
            check(clip["status"] == "assigned" and clip["person"] == people[clip["speaker"]], "assignment")
            check(clip["sha256"] == digest(project / clip["path"]) == digest(lib.root / clip["published"]), "published")
            check(clip["text"].strip() and clip["end_us"] > clip["start_us"], "empty clip")
            part = {k: v for k, v in clip.items() if k not in ("id", "batch_id", "person", "published")}
            part["profile"] = lib.people()[clip["person"]]["name"]
            clips.append(part)
        return dict(clips=clips, excluded=state["excluded_s"], heard_pcm=heard, revision=state["revision"],
                    decoded=digest(project / "Source" / "audio.wav"))

    def run(link, home):
        start = clock()
        copied = link.encode("utf-8").decode("utf-8").strip()
        lib = Library(home)
        persons = [lib.save("Synthetic A"), lib.save("Synthetic B")]
        target = home / "Batches"
        target.mkdir()
        launching = clock()
        key, events = submit(home, [str(Path(__file__).resolve()), "--worker", str(app), copied],
                             dict(op="import_batch", source=copied, destination=str(target), **config))
        imported = clock()
        state = lib.load(key)
        people = {}
        heard = hashlib.sha256()
        project = lib.project_dir(key)
        for clip in state["clips"]:
            if clip["speaker"] not in people:
                people[clip["speaker"]] = persons[len(people)]
            with wave.open(str(project / clip["path"]), "rb") as wav:
                check(wav.getparams()[:3] == (1, 2, 24000), "format")
                payload = wav.readframes(wav.getnframes())
                check(len(payload) == wav.getnframes() * 2, "short clip")
                heard.update(payload)
            state = lib.edit(key, state["revision"], "assign", people[clip["speaker"]], clip["id"])
        assigned = clock()
        result, _ = submit(home, [str(app / "main.py"),"--worker"],
                           dict(op="validate", key=key, revision=state["revision"]))
        restored = Library(home)
        check(result == key and restored.load(key)["validated"], "reopen")
        end = clock()
        trace = json.loads((home / "trace.json").read_text("utf-8"))
        check(requests and sum(requests) >= expected["size"], "no GET")
        check(trace["retrieved"] == expected["sha256"] == digest(video), "retrieval")
        check(len(people) == 2 and len(trace["turns"]) >= 2, "not two speakers")
        outputs = verify(restored, key, people, heard.hexdigest())
        outputs.update(turns=trace["turns"], input16=trace["input16"])
        spans = trace["spans"]

        def duration(name):
            return spans[name][1] - spans[name][0]

        steps = dict(link_and_profiles=launching - start, launch=spans["download"][0] - launching,
                     retrieval=duration("download"), probe=duration("probe_data"), decode=duration("decode"),
                     prepare=spans["require"][0] - spans["decode"][1], verify_models=duration("require"),
                     load_packages=spans["_speaker_turns"][0] - spans["require"][1],
                     diarization=duration("_speaker_turns"), recognition=duration("_recognize_turns"),
                     write_batch=trace["end"] - spans["_recognize_turns"][1], exit_worker=imported - trace["end"],
                     assign=assigned - imported, publish_reopen=end - assigned)
        steps["other"] = (end - start) - sum(steps.values())
        parts = list(dict.fromkeys(json.loads(event["message"])["part"] for event in events))
        metrics = {k: trace[k] for k in ("cpu_s", "peak_wset", "read_bytes", "write_bytes",
                                          "prepared", "lanes", "native_diarization")}
        metrics["native_resample"] = trace.get("native_resample", False)
        if "speech_samples" in spans:
            metrics["speech_samples"] = duration("speech_samples")
        return dict(worker=metrics, utc=datetime.now(timezone.utc).isoformat(), version=__version__, seconds=end - start,
                    steps=steps, config=config, threads=os.environ.get("VC_THREADS") or "default", source=trace["retrieved"],
                    requests=requests, progress=parts, loaded=trace["loaded"], output=outputs,
                    words=trace["words"],
                    output_sha256=hashlib.sha256(json.dumps(outputs, sort_keys=True).encode()).hexdigest())

    check(digest(video) == expected["sha256"], "fixture modified")
    with tempfile.TemporaryDirectory() as work, HTTPServer(("127.0.0.1", 0), Fixture) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            row = run(f"http://127.0.0.1:{server.server_port}/dialogue.webm", Path(work))
        finally:
            server.shutdown()
            thread.join()
    with output.open("x", encoding="utf-8") as file:
        json.dump(row, file)


if __name__ == "__main__":
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    if sys.argv[1] == "--worker":
        sys.exit(run_worker(Path(sys.argv[2]).resolve(), sys.argv[3]))
    run_trial(*(Path(arg).resolve() for arg in sys.argv[1:]))
