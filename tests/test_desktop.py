"""Opt-in real audio playback and Qt input test using generated PCM."""

import os
import tempfile
import time
import unittest
import wave
from pathlib import Path

from voicecloner.library import Library


@unittest.skipUnless(os.getenv("VC_TEST_PLAYBACK") == "yes", "Opt-in · requires an audio output")
class Desktop(unittest.TestCase):
    def test_extraction_progress(self):
        from unittest.mock import patch

        from PySide6.QtCore import QEventLoop, QTimer
        from PySide6.QtWidgets import QApplication

        from voicecloner import ui

        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)

        def finish():
            end = time.monotonic() + 30
            while w.job and time.monotonic() < end:
                loop = QEventLoop()
                QTimer.singleShot(40, loop.quit)
                loop.exec()
            self.assertIsNone(w.job)
            self.assertIsNone(w.tracker.plan)
            self.assertFalse(w.form.isHidden())

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "audio.wav"
            lib = Library(root / "data")
            with wave.open(str(source), "wb") as file:
                file.setparams((1, 2, 24000, 0, "NONE", ""))
                file.writeframes(b"\x00\x40\x00\xc0" * 24000)
            with patch.dict(os.environ, VC_HOME=str(lib.root)), patch.object(ui, "Library", return_value=lib):
                w = ui.Window(english=True)
                w.show()
                errors = []
                w.error = errors.append
                w.mode.setCurrentIndex(1)
                w.destination.setText(tmp)
                self.assertEqual(w.percent.value(), 100)
                w.percent.setValue(50)
                w.source.setText("https://www.youtube.com/watch?v=BaW_jenozKc")
                w.confirm = lambda _: False
                w.extract_button.click()
                self.assertIsNone(w.job)
                self.assertTrue(w.form.isVisible())
                w.source.setText(str(source))
                w.extract_button.click()
                self.assertTrue(w.tracker.isVisible() and w.form.isHidden() and w.bar.isHidden())
                self.assertTrue(w.tracker.cancel.isEnabled())
                cancelled = w.job
                w.tracker.cancel.click()
                finish()
                self.assertIsNotNone(cancelled.proc.returncode)
                self.assertTrue(cancelled.proc.stdin.closed and cancelled.proc.stdout.closed)
                self.assertEqual(w.source.text(), str(source))
                self.assertEqual(w.percent.value(), 50)
                self.assertFalse(lib.projects())
                bad = root / "bad.mp4"
                bad.write_bytes(b"bad")
                w.source.setText(str(bad))
                w.extract_button.click()
                finish()
                self.assertEqual(len(errors), 1)
                self.assertLess(w.tracker.total_bar.value(), 1000)
                w.source.setText(str(source))
                w.extract_button.click()
                finish()
                self.assertEqual(len(errors), 1)
                self.assertEqual(w.tabs.currentIndex(), 2)
                self.assertEqual(w.tracker.step_bar.value(), 1000)
                self.assertEqual(w.tracker.total_bar.value(), 1000)
                self.assertEqual(w.transcript.text(), "Clip without transcript")
                timeout = time.monotonic() + 15
                while not w.heard and time.monotonic() < timeout:
                    loop = QEventLoop()
                    QTimer.singleShot(60, loop.quit)
                    loop.exec()
                self.assertEqual(w.heard, w.state["clips"][0]["id"])
                with wave.open(str(lib.project_dir(w.state["id"]) / "Source" / "audio.wav")) as audio:
                    self.assertEqual(audio.getnframes(), 24000)
                w.close()
                w.deleteLater()
                loop = QEventLoop()
                QTimer.singleShot(150, loop.quit)
                loop.exec()

    def test_playback(self):
        from unittest.mock import patch

        from PySide6.QtCore import QEventLoop, Qt, QTimer
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        from voicecloner import ui

        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)

        def delay(ms):
            loop = QEventLoop()
            QTimer.singleShot(ms, loop.quit)
            loop.exec()

        def listened():
            timeout = time.monotonic() + 15
            while not w.heard and time.monotonic() < timeout:
                delay(50)
            self.assertTrue(w.heard)

        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp) / "data")
            lib.save("André")
            second = lib.save("Lou")
            for n in range(3):
                with wave.open(str(Path(tmp) / f"{n}.wav"), "wb") as file:
                    file.setparams((1, 2, 24000, 0, "NONE", ""))
                    file.writeframes((b"\x80\x00" * 30 + b"\x80\xff" * 30) * 320)
            key = lib.import_batch(tmp)
            with patch.object(ui, "Library", return_value=lib):
                w = ui.Window()
                w.show()
                from PySide6.QtWidgets import QComboBox, QPushButton

                first = w.tabs.currentWidget()
                self.assertEqual(
                    [x.text() for x in first.findChildren(QPushButton) if x.isVisible()],
                    ["Choisir une vidéo…", "Parcourir…", "Extraire"],
                )
                self.assertFalse(first.findChildren(QComboBox))
                self.assertEqual([w.lang.itemText(i) for i in range(w.lang.count())], ["Français", "English"])
                w.open_project(key)
                self.assertFalse(w.portraits[0].isEnabled())
                listened()
                QTest.mouseClick(w.portraits[0], Qt.LeftButton)
                QTest.mouseClick(w.portraits[0], Qt.LeftButton)
                self.assertEqual(w.state["cursor"], 1)
                self.assertTrue(w.validate.isEnabled())
                self.assertIn("1 WAV", w.validate.text())
                # The worker must share the same private test library as Qt.
                with patch.dict(os.environ, VC_HOME=str(lib.root)):
                    new_key = w.state["id"]
                    w.validate.click()
                    end = time.monotonic() + 30
                    while w.job and time.monotonic() < end:
                        delay(60)
                self.assertIsNone(w.job)
                self.assertEqual(w.tabs.currentIndex(), 1)
                self.assertEqual(w.files.item(0).checkState(), Qt.Checked)
                self.assertTrue(w.assemble_button.isEnabled())
                w.check_all.click()
                self.assertEqual(w.files.item(0).checkState(), Qt.Unchecked)
                self.assertFalse(w.assemble_button.isEnabled())
                w.check_all.click()
                self.assertTrue(w.assemble_button.isEnabled())
                self.assertEqual(lib.load(new_key)["cursor"], 1)
                self.assertEqual(len(list((lib.root / "People" / "André" / "WAV").glob("*.wav"))), 1)
                w.close()
                w.deleteLater()
                delay(150)
                w = ui.Window(english=True)
                w.show()
                w.open_project(key)
                self.assertEqual(w.state["cursor"], 1)
                listened()
                QTest.keyClick(w.clips, Qt.Key_2)
                self.assertEqual(w.state["clips"][1]["person"], second)
                self.assertEqual(w.state["cursor"], 2)
                w.close()
                w.deleteLater()
                delay(150)
