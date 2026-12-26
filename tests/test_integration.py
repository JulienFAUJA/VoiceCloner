"""Optional local acceptance tests. No network, microphone or bundled human voices."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from voicecloner.config import MODELS, digest, setup
from voicecloner.library import Library
from voicecloner.worker import dispatch


def report(percent, message):
    print(percent, message, flush=True)


@unittest.skipUnless(os.environ.get("VC_TEST_AUTHORIZED") == "yes", "Opt-in · authorized samples only")
class LocalModels(unittest.TestCase):
    def test_speakers(self):
        src = Path(os.environ["VC_TEST_DIALOGUE"]).resolve(strict=True)
        before = digest(src)
        with tempfile.TemporaryDirectory() as tmp:
            # Use the same process boundary as the desktop. In particular,
            # native Whisper/ONNX libraries must not outlive Qt at interpreter exit.
            request = {"op": "import_batch", "source": str(src), "language": "fr", "speakers": 2}
            entry = Path(__file__).resolve().parents[1] / "main.py"
            process = subprocess.run(
                [sys.executable, "-I", "-X", "utf8", str(entry), "--worker"],
                input=json.dumps(request) + "\n",
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
                env={**os.environ, "PYTHONPATH": "", "VC_HOME": tmp, "VC_MODELS": str(MODELS)},
                timeout=7200,
            )
            self.assertEqual(process.returncode, 0, process.stderr[-1200:])
            result = json.loads(process.stdout.splitlines()[-1])
            self.assertIn("result", result)
            s = Library(tmp).load(result["result"])
            self.assertEqual(len({c["speaker"] for c in s["clips"]}), 2)
            previous = 0
            for c in s["clips"]:
                self.assertGreaterEqual(c["start_us"], previous)
                self.assertTrue(c["text"])
                self.assertGreater(c["end_us"], c["start_us"])
                previous = c["end_us"]
                for a, b in s["excluded_s"]:
                    self.assertTrue(c["end_us"] <= round(a * 1e6) or c["start_us"] >= round(b * 1e6))
        self.assertEqual(digest(src), before)

    def test_voice_switch(self):
        # As in the app, never share the native Qt/Whisper DLLs with torch.
        if os.environ.get("VC_TEST_VOICE_CHILD") != "1":
            subprocess.run(
                [
                    sys.executable,
                    "-s",
                    "-X",
                    "utf8",
                    "-m",
                    "unittest",
                    "discover",
                    "-s",
                    "tests",
                    "-p",
                    "test_integration.py",
                    "-k",
                    "test_voice_switch",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env={**os.environ, "PYTHONPATH": "", "VC_TEST_VOICE_CHILD": "1"},
                check=True,
                timeout=7200,
            )
            return
        setup()
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(tmp)
            device = os.environ.get("VC_TEST_DEVICE", "cpu")
            take = Path(os.environ["VC_TEST_TAKE"]).resolve(strict=True)
            data = []
            for name in ("A", "B"):
                src = Path(os.environ["VC_TEST_" + name]).resolve(strict=True)
                person = lib.save(name, reference=src)
                voice = lib.clone(person, 0, 10, True, device, report)
                data.append((person, voice))
            self.assertNotEqual(*[json.loads(v["metadata"])["sample_sha256"] for v in lib.voices()])
            from voicecloner.exchange import export_voice, import_voice

            bundle = Path(tmp) / "Nicky.vcln"
            lib.update_voice(data[0][1], "Nicky")
            export_voice(lib, data[0][1], bundle, True)
            with self.assertRaises(FileExistsError):
                export_voice(lib, data[0][1], bundle, True)
            imported = import_voice(lib, bundle, True)
            self.assertEqual(import_voice(lib, bundle, True), imported)
            row = next(v for v in lib.voices() if v["id"] == imported)
            self.assertEqual(row["alias"], "Nicky")
            self.assertNotEqual(row["person"], data[0][0])
            data[0] = (row["person"], imported)
            for i, (person, voice) in enumerate([*data, data[0]]):
                lib = Library(tmp)
                for op in ("convert", "tts"):
                    args = (
                        {"source": str(take)}
                        if op == "convert"
                        else {"text": "À Noël, j’ai préparé du café."}
                    )
                    path = Path(lib.render(op, voice, report, device=device, **args))
                    out = Path(tmp) / f"{op}-{i}.wav"
                    dispatch({"op": "export", "source": path, "destination": out}, report)
                    self.assertEqual(digest(path), digest(out))
                    meta = json.loads(out.with_suffix(".json").read_text())
                    self.assertEqual((meta["person"], meta["voice"]), (person, voice))
                    with wave.open(str(out)) as f:
                        self.assertEqual(f.getparams()[:3], (1, 2, 24000))
                        self.assertGreater(f.getnframes(), 2400)
