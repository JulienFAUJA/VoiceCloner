"""Partial validation and migration of pre-0.5 profiles."""

import json
import sqlite3
import tempfile
import unittest
import wave
from contextlib import closing
from pathlib import Path

from voicecloner.library import Library


class Classification(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lib = Library(self.root / "library")
        self.a = self.lib.save("Élodie")
        self.b = self.lib.save("Paul")
        for i in range(3):
            with wave.open(str(self.root / f"p{i}.wav"), "wb") as w:
                w.setparams((1, 2, 24000, 0, "NONE", ""))
                w.writeframes(b"\x20\x10\x20\xf0" * (6000 + i))
        self.key = self.lib.import_batch(self.root)

    def test_partial_and_correct(self):
        lib = self.lib
        key = self.key
        s = lib.load(key)
        with self.assertRaises(ValueError):
            lib.validate(key, s["revision"])
        clip = s["clips"][0]
        s = lib.edit(key, s["revision"], "assign", self.a, clip["id"])
        lib.validate(key, s["revision"])
        s = lib.load(key)
        self.assertFalse(s["validated"])
        self.assertEqual(s["cursor"], 1)
        self.assertEqual([x["status"] for x in s["clips"]], ["assigned", "pending", "pending"])
        self.assertTrue((lib.root / s["clips"][0]["published"]).is_file())
        self.assertEqual(len(list((lib.folder(self.a) / "WAV").glob("*.wav"))), 1)
        self.assertEqual(lib.folder(self.a).name, "Élodie")
        lib.save("Léa", person=self.a)
        lib = Library(lib.root)
        self.assertEqual(lib.folder(self.a).name, "Léa")
        s = lib.load(key)
        self.assertTrue((lib.root / s["clips"][0]["published"]).is_file())
        s = lib.edit(key, s["revision"], "go", 0)
        s = lib.edit(key, s["revision"], "assign", self.b, clip["id"])
        lib.validate(key, s["revision"])
        self.assertFalse(list((lib.folder(self.a) / "WAV").iterdir()))
        self.assertEqual(len(list((lib.folder(self.b) / "WAV").glob("*.wav"))), 1)
        s = lib.load(key)
        for c in s["clips"][1:]:
            s = lib.edit(key, s["revision"], "reject", heard=c["id"])
        lib.validate(key, s["revision"])
        self.assertTrue(lib.load(key)["validated"])

    def test_windows_names_and_homonyms(self):
        lib = self.lib
        self.assertEqual(lib.folder(self.a).name, "Élodie")
        for name in ["ÉLODIE", "Élodie", "a/b:*?", "NUL.txt", "..", "COM1", "Élodie."]:
            path = lib.folder(lib.save(name))
            self.assertEqual(path.parent, lib.root / "People")
            self.assertNotEqual(path.name.casefold(), "Élodie".casefold())
            self.assertFalse(path.is_reserved())
            self.assertTrue((path / "WAV").is_dir())
        other = lib.root / "People" / "Hugo"
        other.mkdir()
        self.assertNotEqual(lib.folder(lib.save("Hugo")), other)

    def test_legacy_and_resume(self):
        lib = self.lib
        root = self.root / "legacy"
        root.mkdir()
        with closing(sqlite3.connect(root / "library.sqlite")) as db, db:
            db.execute(
                "CREATE TABLE people(id TEXT PRIMARY KEY, name TEXT, portrait TEXT, reference TEXT, active INTEGER DEFAULT 1, counter INTEGER DEFAULT 0)"
            )
            db.execute("INSERT INTO people VALUES(?, 'Élodie', '', 'ref.wav',1,0)", (self.a,))
            db.execute("CREATE TABLE projects(id TEXT PRIMARY KEY,name TEXT,state TEXT)")
            s = lib.load(self.key)
            rel = f"People/{self.a}/WAV/" + s["clips"][0]["id"] + ".wav"
            s["clips"][0].update(person=self.a, status="assigned", published=rel)
            s["plan"] = [rel, None, None]
            db.execute("INSERT INTO projects VALUES(?,?,?)", (self.key, "demo", json.dumps(s)))
        old = root / "People" / self.a
        (old / "WAV").mkdir(parents=True)
        (old / "ref.wav").write_bytes(b"ref")
        (root / rel).write_bytes((lib.project_dir(self.key) / s["clips"][0]["path"]).read_bytes())
        (root / ("Phrases-" + self.key)).mkdir()
        lib = Library(root)
        self.assertEqual(lib.folder(self.a), root / "People" / "Élodie")
        self.assertEqual((lib.folder(self.a) / "ref.wav").read_bytes(), b"ref")
        s = lib.load(self.key)
        self.assertEqual(s["clips"][0]["published"], s["plan"][0])
        self.assertTrue((root / s["plan"][0]).exists())
        lib.validate(self.key, s["revision"])
        self.assertEqual(Library(root).folder(self.a), lib.folder(self.a))

    def test_missing_source_does_not_lock_sorting(self):
        s = self.lib.load(self.key)
        clip = s["clips"][0]
        s = self.lib.edit(self.key, s["revision"], "assign", self.a, clip["id"])
        (self.lib.project_dir(self.key) / clip["path"]).unlink()
        with self.assertRaises(FileNotFoundError):
            self.lib.validate(self.key, s["revision"])
        self.assertIsNone(self.lib.load(self.key)["plan"])
