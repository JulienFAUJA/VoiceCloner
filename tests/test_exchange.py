import hashlib
import json
import os
import tempfile
import unittest
import wave
import zipfile
from importlib.metadata import version
from pathlib import Path

from voicecloner.exchange import export_voice, import_voice
from voicecloner.library import Library


class Exchange(unittest.TestCase):
    @unittest.skipUnless(os.getenv("VC_TEST_NATIVE") == "1", "Opt-in · CPU, artificial tensors only")
    def test_assembled_pcm_survives_vcln_round_trip(self):
        import numpy as np
        from safetensors.numpy import load, save

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib = Library(root / "db")
            person = lib.save("Profil synthétique")
            source = lib.folder(person) / "WAV" / "test.wav"
            with wave.open(str(source), "wb") as file:
                file.setparams((2, 2, 48000, 0, "NONE", ""))
                file.writeframes(np.random.default_rng(42).integers(-8000, 8000, (96000, 2), dtype="<i2").tobytes())
            lib.assemble(person, [source.name], lambda *_: None)
            reference = (lib.folder(person) / lib.people()[person]["reference"]).read_bytes()
            tensors = {
                "t3.speaker_emb": np.zeros((1, 256), dtype=np.float32),
                "t3.cond_prompt_speech_tokens": np.zeros((1, 4), dtype=np.int64),
                "t3.emotion_adv": np.zeros((1, 1, 1), dtype=np.float32),
                "gen.prompt_token": np.zeros((1, 5), dtype=np.int64),
                "gen.prompt_token_len": np.array([5], dtype=np.int64),
                "gen.prompt_feat": np.zeros((1, 8, 80), dtype=np.float32),
                "gen.embedding": np.zeros((1, 192), dtype=np.float32),
            }
            files = {"reference.wav": reference, "chatterbox.safetensors": save(tensors)}
            info = {
                "format": "VoiceCloner", "schema": 1, "name": "Fixture",
                "engine": "chatterbox-tts", "version": version("chatterbox-tts"),
                "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
            }
            package = root / "input.vcln"
            with zipfile.ZipFile(package, "x") as archive:
                archive.writestr("voice.json", json.dumps(info))
                for name, data in files.items():
                    archive.writestr(name, data)
            key = import_voice(lib, package, True)
            self.assertEqual(import_voice(Library(lib.root), package, True), key)
            output = export_voice(lib, key, root / "check.vcln", True)
            with zipfile.ZipFile(output) as archive:
                self.assertEqual(set(archive.namelist()), {"voice.json", *files})
                self.assertEqual(archive.read("reference.wav"), reference)
                data = json.loads(archive.read("voice.json"))
                for field in ("format", "schema", "engine", "version", "name"):
                    self.assertEqual(data[field], info[field])
                for name in files:
                    self.assertEqual(data["sha256"][name], hashlib.sha256(archive.read(name)).hexdigest())
                actual = load(archive.read("chatterbox.safetensors"))
                self.assertEqual(actual.keys(), tensors.keys())
                for name, array in tensors.items():
                    np.testing.assert_array_equal(actual[name], array, strict=True)

    def test_refuse_unknown_or_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp) / "db")
            path = Path(tmp) / "error.vcln"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("../outside", b"data")
            with self.assertRaises(ValueError):
                import_voice(lib, path, True)
            self.assertFalse((lib.root / "outside").exists())
            self.assertFalse(lib.people())
            self.assertFalse(lib.voices())

    def test_consent(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(tmp)
            with self.assertRaises(ValueError):
                import_voice(lib, "nicky.vcln", False)
            with self.assertRaises(ValueError):
                export_voice(lib, "id", "nicky.vcln", False)
