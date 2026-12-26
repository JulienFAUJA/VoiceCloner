"""Select the WAVs and the exact passage using the desktop controls."""

import os
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from voicecloner.library import Library


@unittest.skipUnless(os.getenv("VC_TEST_PLAYBACK") == "yes", "Opt-in · requires Qt and audio output")
class PassageTest(unittest.TestCase):
    def test_selection_and_preview(self):
        from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        from voicecloner import ui

        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)

        def wait(ms):
            loop = QEventLoop()
            QTimer.singleShot(ms, loop.quit)
            loop.exec()

        def finish():
            deadline = time.monotonic() + 35
            while w.job and time.monotonic() < deadline:
                wait(40)
            self.assertIsNone(w.job)
            self.assertFalse(errors, errors)

        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp))
            key = lib.save("Anaïs")
            clips = [b"\x30\x04\xd0\xfb" * 24000, b"\x20\x01\xe0\xfe" * 18000, b"\x10\x08\xf0\xf7" * 144000]
            for i, raw in enumerate(clips):
                with wave.open(str(lib.folder(key) / "WAV" / f"{i}.wav"), "wb") as file:
                    file.setparams((1, 2, 24000, 0, "NONE", ""))
                    file.writeframes(raw)
            with patch.dict(os.environ, VC_HOME=tmp), patch.object(ui, "Library", return_value=lib):
                w = ui.Window(english=True)
                w.show()
                errors = []
                w.error = errors.append
                w.tabs.setCurrentIndex(1)
                wait(150)
                self.assertFalse(w.assemble_button.isEnabled())
                self.assertFalse(w.clone_button.isEnabled())
                w.files.setCurrentRow(0)
                QTest.keyClick(w.files, Qt.Key_Space)
                w.files.setCurrentRow(2)
                QTest.keyClick(w.files, Qt.Key_Space)
                w.files.setCurrentRow(1)
                self.assertEqual(w.checked_files(), ["0.wav", "2.wav"])
                w.assemble_button.click()
                finish()
                raw = clips[0] + clips[2]
                with wave.open(str(w.ref(w.person))) as file:
                    self.assertEqual(file.readframes(file.getnframes()), raw)
                w.to_voice()
                wait(200)
                self.assertEqual(w.clone_button.text(), "Clone voice")
                bar = w.passage
                self.assertEqual(bar.interval(), (0, 14))

                def drag(handle, delta):
                    p = handle.geometry().center()
                    q = p + QPoint(delta, 0)
                    QTest.mousePress(bar, Qt.LeftButton, pos=p)
                    QTest.mouseMove(bar, q)
                    QTest.mouseRelease(bar, Qt.LeftButton, pos=q)

                drag(bar.left, round(bar.span() / 14))
                self.assertAlmostEqual(bar.interval()[0], 1, delta=0.03)
                drag(bar.right, -round(11 * bar.span() / 14))
                start, length = bar.interval()
                self.assertAlmostEqual(length, 2, delta=0.06)
                w.preview_button.click()
                finish()
                sample = Path(w.player.player.source().toLocalFile())
                with wave.open(str(sample)) as file:
                    a, b = round(start * 24000), round((start + length) * 24000)
                    self.assertEqual(file.readframes(file.getnframes()), raw[2 * a : 2 * b])
                player = w.player.player
                deadline = time.monotonic() + 15
                while player.mediaStatus() != player.MediaStatus.EndOfMedia and time.monotonic() < deadline:
                    wait(50)
                self.assertEqual(player.mediaStatus(), player.MediaStatus.EndOfMedia)
                self.assertEqual(player.playbackState(), player.PlaybackState.StoppedState)
                self.assertEqual(player.duration(), round(length * 1000))
                w.preview_button.click()
                finish()
                self.assertEqual(
                    Path(w.player.player.source().toLocalFile()).read_bytes(), sample.read_bytes()
                )
                w.consent.setChecked(True)
                with patch.object(ui.models, "ready", return_value=True), patch.object(w, "work") as work:
                    w.clone_button.click()
                    self.assertEqual(work.call_args.kwargs["start"], start)
                    self.assertEqual(work.call_args.kwargs["seconds"], length)
                bar.right.setValue(14000)
                self.assertAlmostEqual(bar.interval()[1], 13, delta=0.03)
                bar.left.setValue(13999)
                self.assertEqual(bar.interval(), (13, 1))
                w.close()
                w.deleteLater()
                wait(180)
