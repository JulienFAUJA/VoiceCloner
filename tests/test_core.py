import json
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from voicecloner import library, media, models
from voicecloner.config import digest
from voicecloner.engine import segments
from voicecloner.library import Library
from voicecloner.speech import exclusive_turns, word_ranges
from voicecloner.worker import dispatch


def sound(path, frames):
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(frames)


def noop(*args):
    pass


class Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lib = Library(self.root / "library")
        self.source = self.root / "Phrases-demo"
        self.source.mkdir()
        (self.source / "Source").mkdir()
        self.tone = b"\x20\x12\x20\xf2" * 8000
        self.silence = bytes(32000)
        sound(self.source / "Source" / "audio.wav", self.tone)
        sound(self.source / "x10.wav", self.tone)
        sound(self.source / "x2.wav", self.tone * 2)
        self.a = self.lib.save("Élodie")
        self.b = self.lib.save("Élodie")

    def test_overlap(self):
        turns = [SimpleNamespace(start=a, end=b, speaker=c) for a, b, c in [(0, 2, 0), (2, 4, 1), (3, 5, 2)]]
        warnings = []
        self.assertEqual(
            exclusive_turns(turns, 80000, warnings), [(0, 32000, 0), (32000, 48000, 1), (64000, 80000, 2)]
        )
        self.assertEqual(warnings, [[3, 4]])

    def test_words(self):
        words = [
            SimpleNamespace(word=w, start=a, end=b)
            for w, a, b in [
                ("Dr.", 0, 0.1),
                ("Martin.", 0.1, 0.6),
                ("Ça", 0.55, 0.7),
                ("marche", 0.7, 0.9),
                ("oui", 1.7, 2.1),
            ]
        ]
        self.assertEqual(
            list(word_ranges(words, 2)), [(0, 0.55, "Dr. Martin."), (0.55, 0.9, "Ça marche"), (1.7, 2, "oui")]
        )

    def test_youtube_offline(self):
        self.assertEqual(media.youtube_video_id("https://youtu.be/BaW_jenozKc?x=y"), "BaW_jenozKc")
        for host in ("youtube.com.example.org", "evil.com", "youtube.com@evil.com"):
            with self.assertRaises(ValueError):
                media.youtube_video_id(f"https://{host}/watch?v=BaW_jenozKc")

    def test_resume_and_correction(self):
        lib = self.lib
        original = {p: digest(p) for p in self.source.rglob("*.wav")}
        key = lib.import_batch(self.source)
        self.assertEqual(key, lib.import_batch(self.source))
        self.assertNotEqual(self.a, self.b)
        lib.save("Zoé", person=self.b)
        s = lib.load(key)
        self.assertEqual([x["source"] for x in s["clips"]], ["x2.wav", "x10.wav"])
        c, d = [x["id"] for x in s["clips"]]
        with self.assertRaises(ValueError):
            lib.edit(key, 0, "assign", self.b)
        s = lib.edit(key, 0, "assign", self.a, c)
        with self.assertRaises(ValueError):
            lib.edit(key, 0, "assign", self.a, c)
        with self.assertRaises(ValueError):
            lib.edit(key, 1, "assign", self.a, c)
        lib = Library(lib.root)
        self.assertEqual(lib.load(key)["cursor"], 1)
        s = lib.edit(key, 1, "reject", heard=d)
        s = lib.edit(key, 2, "go", 1)
        s = lib.edit(key, 3, "restore")
        s = lib.edit(key, 4, "assign", self.a, d)
        copier = library.copy_checked

        def fail(*args):
            copier(*args)
            raise OSError("interruption")

        with patch.object(library, "copy_checked", fail), self.assertRaises(IOError):
            lib.validate(key, s["revision"])
        lib = Library(lib.root)
        self.assertIsNotNone(lib.load(key)["plan"])
        a = lib.folder(self.a) / "WAV"
        b = lib.folder(self.b) / "WAV"
        self.assertEqual(len(list(a.glob("*.wav"))), 1)
        for _ in range(2):
            lib.validate(key, lib.load(key)["revision"])
        self.assertEqual(len(list(a.glob("*.wav"))), 2)
        extra = a / "outside.wav"
        extra.write_bytes(b"untouched")
        s = lib.edit(key, lib.load(key)["revision"], "go", 0)
        s = lib.edit(key, s["revision"], "assign", self.b, c)
        lib.validate(key, s["revision"])
        self.assertEqual(extra.read_bytes(), b"untouched")
        self.assertEqual(len(list(b.glob("*.wav"))), 1)
        self.assertEqual({p: digest(p) for p in original}, original)
        lib.assemble(self.b, [p.name for p in b.iterdir()], noop)
        wav = lib.folder(self.b) / lib.people()[self.b]["reference"]
        with wave.open(str(wav)) as f:
            self.assertEqual(f.getparams()[:4], (1, 2, 24000, 48000))
        manifest = lib.project_dir(key) / "manifest.json"
        self.assertEqual(json.loads(manifest.read_text(encoding="utf-8"))["clips"][0]["person"], self.b)
        self.assertTrue(manifest.with_suffix(".csv").exists())

    def test_silence_track_delay_and_cancel(self):
        source = self.root / "input.wav"
        sound(source, self.silence + self.tone + self.silence + self.tone + self.silence)
        mkv = self.root / "multi.mkv"
        media.run(
            media.FF
            + [
                "-f",
                "lavfi",
                "-i",
                "anullsrc=d=6",
                "-itsoffset",
                "0.5",
                "-i",
                str(source),
                "-map",
                "0:a",
                "-map",
                "1:a",
                "-c:a",
                "pcm_s16le",
                str(mkv),
            ]
        )
        self.assertEqual(len(media.probe(mkv)), 2)

        def cancel(n, msg):
            if n > 80:
                raise InterruptedError()

        with self.assertRaises(InterruptedError):
            self.lib.import_batch(mkv, cancel, precise=False, track=1)
        self.assertFalse(self.lib.projects())
        self.assertFalse(list(self.lib.root.glob("Phrases-*")))
        key = self.lib.import_batch(mkv, precise=False, track=1, start=0.2, seconds=5)
        clips = self.lib.load(key)["clips"]
        self.assertEqual(len(clips), 2)
        for clip, start in zip(clips, [1500000, 3500000]):
            self.assertAlmostEqual(clip["start_us"], start, delta=2500)
            self.assertAlmostEqual(clip["duration_s"], 1, delta=0.003)

    def test_export_preserves_existing(self):
        target = self.root / "existing.wav"
        target.write_bytes(b"first")
        with self.assertRaises(FileExistsError):
            dispatch({"op": "export", "source": "unused", "destination": str(target)}, noop)
        self.assertEqual(target.read_bytes(), b"first")

    def test_missing_and_consent(self):
        with patch.object(models, "MODELS", self.root):
            for group in ("speech", "chatter"):
                with self.assertRaises(RuntimeError):
                    models.require(group)
        with self.assertRaises(ValueError):
            self.lib.clone(self.a, 0, 10, False, "cpu", noop)

    def test_long_text(self):
        text = "L’été est là ! " * 44
        chunks = list(segments(text))
        self.assertTrue(all(len(c) <= 190 for c in chunks))
        self.assertEqual(" ".join(chunks), text.strip())

    def test_worker_isolation(self):
        entry = Path(__file__).resolve().parents[1] / "main.py"
        p = subprocess.run(
            [sys.executable, "-I", str(entry), "--worker"],
            input=b'{"op":"audit"}\n',
            cwd=self.root,
            env=dict(os.environ, VC_HOME=str(self.root), PYTHONPATH="BAD_PATH"),
            capture_output=True,
            check=True,
        )
        result = json.loads(p.stdout)["result"]
        self.assertFalse(result["user"])
        self.assertNotIn("BAD_PATH", str(result))


if __name__ == "__main__":
    unittest.main()
