"""Exercise the actual Qt file picker with standard system icons as temporary files."""

import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from voicecloner.config import digest
from voicecloner.library import Library


@unittest.skipUnless(os.getenv("VC_TEST_PLAYBACK") == "yes", "Opt-in · requires Qt desktop")
class VoiceForm(unittest.TestCase):
    def test_file_picker_and_voice_details(self):
        from PySide6.QtCore import QEvent, Qt, QTimer
        from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QStyle

        from voicecloner import ui
        from voicecloner.widgets import PictureEditor

        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)
        old = app.testAttribute(Qt.AA_DontUseNativeDialogs)
        app.setAttribute(Qt.AA_DontUseNativeDialogs)
        self.addCleanup(app.setAttribute, Qt.AA_DontUseNativeDialogs, old)

        def choose(editor, src):
            def select_file():
                dialog = app.activeModalWidget()
                if isinstance(dialog, QFileDialog):
                    dialog.setDirectory(str(src.parent))
                    dialog.findChild(QLineEdit, "fileNameEdit").setText(src.name)
                    dialog.accept()
                    if dialog.isVisible():
                        dialog.reject()

            QTimer.singleShot(220, select_file)
            editor.pick.click()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib = Library(root / "local")
            a, b = root / "première image.png", root / "second.png"
            for path, symbol in [(a, QStyle.SP_DialogApplyButton), (b, QStyle.SP_DialogCancelButton)]:
                self.assertTrue(app.style().standardIcon(symbol).pixmap(32, 32).save(str(path)))
            before = digest(a), digest(b)
            self.assertNotEqual(*before)
            ref = root / "ref.wav"
            with wave.open(str(ref), "wb") as file:
                file.setparams((1, 2, 24000, 0, "NONE", ""))
                file.writeframes(b"\x20\x10\x20\xf0" * 24000)
            key = lib.save("Lou", portrait=b, reference=ref)
            # Stub only the engine to exercise the save path without a model installation.
            with (
                patch.object(ui, "Library", return_value=lib),
                patch(
                    "voicecloner.engine.run",
                    return_value={
                        "created": "2026-01-01",
                        "duration_s": 2,
                        "device": "cpu",
                        "version": "test",
                    },
                ),
            ):
                w = ui.Window()
                w.show()
                w.tabs.setCurrentIndex(3)
                choose(w.create_picture, a)
                self.assertEqual(Path(w.create_picture.source), a)
                w.voice_name.setText("Lecture")
                w.consent.setChecked(True)

                def work(operation, callback, **args):
                    self.assertEqual(operation, "clone")
                    self.assertEqual(args["person"], key)
                    callback(lib.clone(**args, report=lambda *_: None))

                with (
                    patch.object(ui.models, "ready", return_value=True),
                    patch.object(w, "work", side_effect=work),
                ):
                    w.clone()
                voice = w.studio_voice.currentData()
                self.assertEqual(w.tabs.currentIndex(), 4)
                folder = lib.root / "Voices" / voice
                first = folder / lib.voices()[0]["avatar"]
                self.assertEqual(digest(first), before[0])
                w.close()
                w.deleteLater()
                app.sendPostedEvents(None, QEvent.DeferredDelete)
                w = ui.Window()
                w.show()
                w.tabs.setCurrentIndex(3)
                self.assertIn("Lecture", w.studio_voice.currentText())
                self.assertFalse(w.saved_avatar.pixmap().isNull())

                def edit():
                    dlg = app.activeModalWidget()
                    dlg.findChild(QLineEdit).setText("Récit")
                    choose(dlg.findChild(PictureEditor), b)
                    dlg.accept()

                QTimer.singleShot(140, edit)
                w.modify.click()
                self.assertFalse(first.exists())
                second = folder / lib.voices()[0]["avatar"]
                self.assertEqual(digest(second), before[1])
                self.assertIn("Récit", w.studio_voice.currentText())

                def clear():
                    dlg = app.activeModalWidget()
                    dlg.findChild(PictureEditor).reset.click()
                    dlg.reject()

                QTimer.singleShot(140, clear)
                w.modify.click()
                self.assertEqual(digest(second), before[1])
                broken = root / "broken.png"
                broken.write_bytes(b"bad")
                with self.assertRaises(ValueError):
                    lib.update_voice(voice, "bad", broken)
                self.assertEqual(digest(second), before[1])
                lib.update_voice(voice, "Récit", "")
                self.assertFalse(second.exists())
                lib.update_voice(voice, "Récit", a)
                lib.remove_voice(voice)
                self.assertFalse(first.exists())
                self.assertEqual([], lib.voices())
                self.assertEqual((digest(a), digest(b)), before)
                w.close()
                w.deleteLater()
                app.sendPostedEvents(None, QEvent.DeferredDelete)
