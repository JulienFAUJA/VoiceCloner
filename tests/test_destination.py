import json
import tempfile
import unittest
import wave
from pathlib import Path

from voicecloner.library import Library


class Destination(unittest.TestCase):
    def test_analysis_padding_stays_inside_trimmed_audio(self):
        from unittest.mock import patch

        from voicecloner import media

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib = Library(root / "library")
            source = root / "audio.wav"
            with wave.open(str(source), "wb") as file:
                file.setparams((1, 2, 24000, 0, "NONE", ""))
                file.writeframes(b"\x00\x40\x00\xc0" * 24001)
            # 24001 frames at 24 kHz become 16001 at 16 kHz.
            rows = [{"start_us": 0, "end_us": 1000062}]
            with patch.object(media, "analyze", return_value=(rows, [])):
                key = lib.import_batch(source, percent=50)
            clip = lib.load(key)["clips"][0]
            self.assertEqual(clip["end_us"], round(clip["duration_s"] * 1e6))

    def test_trim_after_decoding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib = Library(root / "library")
            source = root / "example.wav"
            with wave.open(str(source), "wb") as file:
                file.setparams((1, 2, 24000, 0, "NONE", ""))
                file.writeframes(b"\x00\x40\x00\xc0" * 12000 * 8)
            before = source.read_bytes()
            events = []
            key = lib.import_batch(
                source,
                lambda n, m: events.append(json.loads(m)),
                precise=False,
                start=2,
                seconds=4,
                percent=25,
            )
            wav = lib.project_dir(key) / "Source" / "audio.wav"
            with wave.open(str(wav)) as f:
                self.assertEqual(f.getnframes(), 24000)
            self.assertEqual(source.read_bytes(), before)
            self.assertEqual(
                list(dict.fromkeys(e["part"] for e in events)),
                ["probe", "decode", "trim", "silence", "write", "finalize"],
            )
            self.assertEqual(next(e for e in events if e["part"] == "trim")["original"], 4)
            self.assertEqual(next(e for e in events if e["part"] == "silence")["duration"], 1)
            clip = lib.load(key)["clips"][0]
            self.assertEqual((clip["start_us"], clip["end_us"]), (2000000, 3000000))
            for value in (0, -1, 101, True, 0.5):
                with self.assertRaises(ValueError):
                    lib.import_batch(source, percent=value, precise=False)

    def test_external_output_and_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib = Library(root / "library")
            folder = root / "Vidéos et voix"
            folder.mkdir()
            source = folder / "sample.wav"
            with wave.open(str(source), "wb") as file:
                file.setparams((1, 2, 24000, 0, "NONE", ""))
                file.writeframes(b"\x00\x40\x00\xc0" * 24000)
            raw = source.read_bytes()
            key = lib.import_batch(source, precise=False, destination=folder)
            other = Library(lib.root)
            batch = other.project_dir(key)
            self.assertEqual(batch.parent, folder.resolve())
            self.assertTrue((batch / "Source" / "audio.wav").is_file())
            state = other.load(key)
            c = state["clips"][0]
            self.assertTrue((batch / c["path"]).is_file())
            updated = other.edit(key, state["revision"], "reject", heard=c["id"])
            other.validate(key, updated["revision"])
            self.assertTrue(json.loads((batch / "manifest.json").read_text(encoding="utf-8"))["validated"])
            self.assertEqual(source.read_bytes(), raw)
            with self.assertRaises((ValueError, NotADirectoryError)):
                lib.import_batch(source, destination=source, precise=False)
            self.assertEqual(len(lib.projects()), 1)
