import tempfile
import unittest
import zipfile
from pathlib import Path

from voicecloner.exchange import export_voice, import_voice
from voicecloner.library import Library


class Exchange(unittest.TestCase):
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
