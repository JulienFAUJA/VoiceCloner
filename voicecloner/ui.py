"""Bilingual Qt desktop. Model imports live exclusively in worker processes."""

import json
import re
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QLockFile, QSignalBlocker, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import __version__, media, models
from .config import HOME, MODELS, uid, write_json
from .cyber import STYLE, Brand, Tabs, Waveform, fonts
from .jobs import Job, Worker
from .library import Library
from .passage import Passage
from .tracking import ExtractionPanel
from .widgets import (
    PictureEditor,
    Player,
    button,
    card,
    combo,
    icon,
    label,
    person_dialog,
    row,
    spin,
    voice_dialog,
)


def column(*widgets):
    layout = QVBoxLayout()
    for w in widgets:
        layout.addWidget(w)
    return layout


def select(box, key):
    index = box.findData(key)
    box.setCurrentIndex(max(0, index))


def open_dir(path):
    if path and path.is_dir():
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class Window(QWidget):
    def __init__(self, english=False, *, preload=False):
        super().__init__()
        self.preload = preload
        self.voice_worker = Worker(persistent=True)
        self.warming = self.loaded_device = self.last_preview = None
        self.idle = QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.timeout.connect(self.release_model)
        self.prepare_timer = QTimer(self)
        self.prepare_timer.setSingleShot(True)
        self.prepare_timer.timeout.connect(self.prepare_model)
        self.voice_elapsed = QTimer(self)
        self.voice_elapsed.timeout.connect(self.show_elapsed)
        self.lib = Library()
        self.english = english
        self.job = self.state = self.take = self.output = self.recording = self.heard = None
        self.block_until = 0
        self.player = Player(self)
        fonts()
        self.setObjectName("desktop")
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1220, screen.width() - 42), min(852, screen.height() - 80))
        self.setWindowTitle("VoiceCloner  " + __version__)
        self.setStyleSheet(STYLE)
        tr = self.trx
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 12, 23, 14)
        layout.setSpacing(11)
        self.device = combo("Chatterbox", ["CPU"])
        from importlib.metadata import PackageNotFoundError, version

        try:
            build = version("torch")
        except PackageNotFoundError:
            build = ""
        if "+cu" in build:
            self.device.addItem("CUDA · NVIDIA")
            self.device.addItem("Auto · NVIDIA / CPU")
            self.device.setCurrentIndex(2)
        self.device.currentIndexChanged.connect(self.device_changed)
        self.device.setMaximumWidth(185)
        self.lang = language_menu(english)
        self.lang.setFixedWidth(164)
        self.lang.activated.connect(self.switch)
        self.settings_button = button(tr("Réglages", "Settings"), lambda: self.preferences.exec())
        layout.addLayout(
            row(
                Brand(),
                label(__version__, "muted"),
                None,
                self.settings_button,
                self.lang,
            )
        )
        self.tabs = Tabs()
        layout.addWidget(self.tabs, 1)
        self.extraction()
        self.people_page()
        self.sort_page()
        self.voice_page()
        self.studio()
        self.waveform = Waveform()
        self.message = label(tr("Prêt · Traitement local", "Ready · Local processing"), "message")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setMaximumWidth(190)
        self.cancel = button(tr("Annuler", "Cancel"), lambda: self.job.cancel())
        self.cancel.hide()
        self.bar.hide()
        self.pause_button = button(tr("Ⅱ   Pause / Reprise", "Ⅱ   Pause / Resume"), self.player.pause)
        self.stop_button = button("■   Stop", self.player.stop)
        transport = row(
            self.message,
            self.waveform,
            self.pause_button,
            self.stop_button,
            self.bar,
            self.cancel,
        )
        transport.setStretch(0, 3)
        transport.setStretch(1, 4)
        layout.addLayout(transport)
        self.tabs.currentChanged.connect(self.changed)
        self.changed(0)
        self.refresh()
        self.model_status()

    def trx(self, fr, en):
        return en if self.english else fr

    def switch(self, index):
        if self.job or self.recording or bool(index) == self.english:
            return
        write_json(HOME / "settings.json", {"english": not self.english})
        self.replacement = Window(not self.english, preload=self.preload)
        new = self.replacement
        new.resize(self.size())
        new.source.setText(self.source.text())
        new.destination.setText(self.destination.text())
        new.percent.setValue(self.percent.value())
        new.text.setPlainText(self.text.toPlainText())
        new.lang_tts.setCurrentIndex(self.lang_tts.currentIndex())
        new.device.setCurrentIndex(self.device.currentIndex())
        new.checked_by_person = self.checked_by_person.copy()
        new.refresh(person=self.person.currentData(), project=self.projects.currentData())
        for field in ("voices", "studio_voice", "target"):
            select(getattr(new, field), getattr(self, field).currentData())
        if new.target.currentData() == self.target.currentData():
            new.passage.set_bounds(self.passage.start, self.passage.end)
        new.take, new.output = self.take, self.output
        if new.take:
            new.take_name.setText(new.take.name)
        if new.output:
            new.result.setText(self.result.text())
        new.tabs.setCurrentIndex(self.tabs.currentIndex())
        QApplication.instance().window = new
        self.replacement.show()
        self.close()

    def page(self, name, *cards):
        w = QWidget()
        layout = QHBoxLayout(w)
        layout.setContentsMargins(0, 13, 0, 1)
        layout.setSpacing(16)
        for width, box in cards:
            layout.addWidget(box, width)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(w)
        self.tabs.addTab(area, name)

    def notice(self, msg):
        self.message.setText(str(msg)[:155])
        self.message.setToolTip(str(msg))

    def error(self, msg):
        self.notice(msg)
        QMessageBox.warning(self, "VoiceCloner", str(msg)[:1600])

    def confirm(self, text):
        return (
            QMessageBox.question(self, "VoiceCloner", text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            == QMessageBox.Yes
        )

    def work(self, op, callback=None, **args):
        if self.job or self.recording:
            return
        self.player.stop()
        tracking = op == "import_batch" and bool(args.get("destination"))
        if tracking:
            self.form.hide()
            self.tracker.start(args)
            for i in range(1, self.tabs.count()):
                self.tabs.setTabEnabled(i, False)
            self.message.hide()
        else:
            self.tabs.setEnabled(False)
        self.lang.setEnabled(False)
        self.settings_button.setEnabled(False)
        self.cancel.setVisible(not tracking)
        self.bar.setValue(0)
        self.bar.setVisible(not tracking)
        self.notice(self.trx("Traitement…", "Working…"))
        voice_task = op in {"clone", "tts", "convert"}
        if voice_task:
            self.idle.stop()
            self.voice_started = time.monotonic()
            self.voice_step = self.trx("Chargement de Chatterbox…", "Loading Chatterbox…")
            self.show_elapsed()
            self.voice_elapsed.start(1000)
        self.job = Job(dict(op=op, **args), self.voice_worker if voice_task else None)
        self.callback = callback
        self.job.progress.connect(self.progress)
        self.job.finished.connect(self.finish)
        self.job.start()

    def show_elapsed(self):
        minutes, seconds = divmod(int(time.monotonic() - self.voice_started), 60)
        self.notice(f"{minutes:02}:{seconds:02}   ·   {self.voice_step}")

    def progress(self, n, msg):
        if self.tracker.plan:
            self.tracker.receive(n, msg)
            return
        self.bar.setValue(n)
        if self.voice_elapsed.isActive():
            if msg.endswith(("· CUDA", "· CPU")):
                self.loaded_device = msg.split()[-1].lower()
            if n == 1:
                msg = self.trx("Démarrage du moteur", "Starting engine")
            elif msg.endswith("SHA-256"):
                msg = self.trx("Vérification du modèle", "Checking model")
            elif n < 40:
                msg = self.trx("Chargement", "Loading") + " · " + msg
            elif self.job.request["op"] == "clone":
                msg = self.trx("Analyse vocale", "Voice analysis") + " · " + msg.split(" · ")[-1]
            elif n >= 45:
                msg = self.trx("Génération", "Generating") + " · " + msg
            self.voice_step = msg
            self.show_elapsed()
            return
        self.notice(msg)

    def finish(self):
        if self.tracker.plan:
            if not self.job.error and not self.tracker.plan.finished:
                self.tracker.complete()
                QTimer.singleShot(800, self.finish)
                return
            self.tracker.reset()
            self.form.show()
            self.message.show()
            for i in range(1, self.tabs.count()):
                self.tabs.setTabEnabled(i, True)
        job, self.job = self.job, None
        if job.worker is self.voice_worker:
            self.voice_elapsed.stop()
            self.idle.start(300000)
            if job.error:
                self.loaded_device = None
        job.deleteLater()
        self.tabs.setEnabled(True)
        self.lang.setEnabled(True)
        self.settings_button.setEnabled(True)
        self.cancel.hide()
        self.bar.hide()
        self.model_status()
        if job.error:
            self.refresh()
            if self.tabs.currentIndex() == 2:
                self.load_project()
            if job.cancelled:
                self.notice(job.error)
            else:
                self.error(job.error)
            return
        self.notice(self.trx("Terminé", "Done"))
        if self.callback:
            self.callback(job.result)

    def changed(self, index):
        for widget in (self.waveform, self.pause_button, self.stop_button):
            widget.setVisible(index != 0)
        if self.recording:
            self.record()
        self.player.stop()
        if index == 2:
            self.load_project()
        if index == 3:
            self.consent.setChecked(False)
            self.voice_info()
        if index in (3, 4):
            self.prepare_timer.start(500)

    def device_changed(self):
        if self.warming:
            self.warming.cancel()
        elif not self.job:
            self.release_model()
        self.prepare_timer.start(500)

    def release_model(self):
        if not self.warming and not (self.job and self.job.worker is self.voice_worker):
            self.voice_worker.close()
            self.loaded_device = None
            self.model_status()

    def prepare_model(self):
        if not self.preload or self.job or self.warming or not self.isVisible():
            return
        if self.tabs.currentIndex() == 3 and self.passage.total < 1000:
            return
        if self.tabs.currentIndex() == 4 and not self.versions:
            return
        if self.tabs.currentIndex() not in (3, 4) or not models.ready("chatter"):
            return
        if (
            self.voice_worker.proc
            and self.voice_worker.device == self.compute()
            and self.voice_worker.proc.poll() is None
        ):
            self.idle.start(300000)
            return
        self.idle.stop()
        self.warming = Job({"op": "warmup", "device": self.compute()}, self.voice_worker)
        self.warming.finished.connect(self.model_loaded)
        self.model_status()
        self.warming.start()

    def model_loaded(self):
        job, self.warming = self.warming, None
        job.deleteLater()
        self.loaded_device = job.result if not job.error else None
        if not self.job or self.job.worker is not self.voice_worker:
            self.idle.start(300000)
        self.model_status()
        if job.request["device"] != self.compute():
            self.prepare_timer.start(500)

    def extraction(self):
        tr = self.trx
        self.destination = QLineEdit()
        self.destination.setPlaceholderText(
            tr("Choisissez où enregistrer les extraits", "Choose where to save your clips")
        )
        self.destination.setAccessibleName(tr("Dossier de sortie", "Output folder"))
        self.source = QLineEdit()
        self.source.setPlaceholderText(
            tr("Collez un lien YouTube ou choisissez une vidéo", "Paste a YouTube link or choose a video")
        )
        self.source.setAccessibleName("Source")
        self.mode = combo(
            "Mode",
            [tr("Phrases et locuteurs", "Sentences and speakers"), tr("Silences uniquement", "Silence only")],
        )
        self.track = combo(tr("Piste", "Track"), ["1"])
        self.speakers = QSpinBox()
        self.speakers.setRange(0, 12)
        self.speakers.setSpecialValueText("Auto")
        self.speakers.setAccessibleName(tr("Locuteurs", "Speakers"))
        self.language = combo("Whisper", ["Auto", "FR", "EN"])
        self.start = spin("Start")
        self.length = spin("Duration")
        self.length.setSpecialValueText(tr("Jusqu’à la fin", "Until end"))
        self.speech_status = label("", "muted")
        self.projects = combo(tr("Lots", "Batches"))
        self.projects.setPlaceholderText(tr("Aucun lot enregistré", "No saved batches"))
        self.projects.activated.connect(lambda _: self.load_project())
        self.preferences = QDialog(self)
        self.preferences.setWindowTitle(tr("Réglages", "Settings"))
        prefs = QVBoxLayout(self.preferences)
        prefs.addWidget(
            card(
                label(tr("Réglages", "Settings"), "heading"),
                row(label(tr("Calcul vocal", "Voice processing")), self.device),
                button(tr("Mes données", "My data"), lambda: open_dir(HOME)),
                label(tr("EXTRACTION AVANCÉE", "ADVANCED EXTRACTION"), "category"),
                self.mode,
                row(label(tr("Piste", "Track")), self.track),
                row(label(tr("Début", "Start")), self.start, label(tr("Durée", "Length")), self.length),
                row(label(tr("Locuteurs", "Speakers")), self.speakers, label("Whisper"), self.language),
                self.speech_status,
                button(tr("Installer ou vérifier les modèles", "Install or check models"), self.check_speech),
                button(tr("Fermer", "Close"), self.preferences.accept, "primary"),
            )
        )
        self.preferences.setMinimumWidth(560)
        self.source.textChanged.connect(self.reset_track)
        self.extract_button = button(tr("Extraire", "Extract"), self.extract, "primary")
        self.extract_button.setMinimumHeight(48)
        self.browse_source = button(tr("Choisir une vidéo…", "Choose video…"), self.browse_media)
        self.browse_output = button(tr("Parcourir…", "Browse…"), self.browse_destination)
        self.percent = QSpinBox()
        self.percent.setRange(1, 100)
        self.percent.setValue(100)
        self.percent.setSuffix(" %")
        self.percent.setAlignment(Qt.AlignCenter)
        self.percent.setFixedWidth(118)
        self.percent.setAccessibleName(tr("Part de l’audio à analyser", "Audio percentage to analyse"))
        tip = label(
            tr(
                "L’analyse d’un épisode entier peut être longue. Pour un essai, gardez les 10 % du début, soit 5 min sur 50.",
                "A full episode can take a long time to analyse. Try the first 10% for a preview, or 5 min out of 50.",
            ),
            "muted",
        )
        self.percent.setAccessibleDescription(tip.text())
        for widget in (self.browse_source, self.browse_output):
            widget.setFixedWidth(190)
        panel = card(
            label(tr("Extraire les voix d’une vidéo", "Extract voices from a video"), "heading"),
            label(
                tr(
                    "La vidéo sera découpée en extraits audio à écouter et à classer.",
                    "Get short audio clips to listen to and sort.",
                ),
                "muted",
            ),
            label(tr("VIDÉO", "VIDEO"), "category"),
            row(self.source, self.browse_source),
            label(tr("PART DE L’AUDIO À ANALYSER", "AUDIO TO ANALYSE"), "category"),
            row(self.percent, tip),
            label(tr("DOSSIER DE SORTIE", "OUTPUT FOLDER"), "category"),
            row(self.destination, self.browse_output),
            label(
                tr(
                    "Un nouveau sous-dossier contiendra les fichiers WAV.",
                    "Your WAV files will be saved in a new subfolder.",
                ),
                "muted",
            ),
            self.extract_button,
        )
        panel.layout().setContentsMargins(44, 32, 44, 32)
        panel.layout().setSpacing(15)
        panel.setMaximumWidth(860)
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(8, 18, 8, 18)
        self.form = panel
        self.tracker = ExtractionPanel(tr, lambda: self.job.cancel())
        grid.addWidget(panel, 0, 0, Qt.AlignVCenter)
        grid.addWidget(self.tracker, 0, 0, Qt.AlignVCenter)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(box)
        self.tabs.addTab(area, "Extraction")

    def check_speech(self):
        self.preferences.accept()
        self.install("speech")

    def reset_track(self):
        self.track.clear()
        self.track.addItem("1")

    def browse_destination(self):
        path = QFileDialog.getExistingDirectory(
            self, self.destination.accessibleName(), self.destination.text()
        )
        if path:
            self.destination.setText(path)

    def model_status(self):
        tr = self.trx
        for group, w in (
            ("speech", self.speech_status),
            ("chatter", self.chatter_status),
            ("chatter", self.studio_status),
        ):
            ok = models.ready(group)
            if group == "chatter" and ok:
                if self.warming:
                    w.setText(tr("Chargement de Chatterbox…", "Loading Chatterbox…"))
                    continue
                if self.loaded_device:
                    w.setText(
                        tr("✓ Chatterbox prêt · ", "✓ Chatterbox ready · ") + self.loaded_device.upper()
                    )
                    continue
            w.setText(
                (
                    "✓ " + tr("Fichiers présents", "Files present")
                    if ok
                    else tr("À installer", "Install required")
                )
                + (" · sherpa-onnx + Whisper" if group == "speech" else " · Chatterbox 0.1.7")
            )

    def installation_allowed(self, group):
        total = sum(e[1] for e in models.files(group).values()) / 1e6
        origin = (
            "Resemble AI · Hugging Face · MIT"
            if group == "chatter"
            else "Systran Whisper base · MIT\nGitHub k2-fsa · pyannote 3.0 · MIT\nNVIDIA TitaNet small · NeMo Apache 2.0 · "
            + self.trx("conditions de redistribution à vérifier", "check redistribution terms")
        )
        return self.confirm(
            f"{origin}\n{total:.1f} MB → {MODELS / group}\n\n"
            + self.trx(
                "Vérifier et télécharger les fichiers manquants ?", "Check and download missing files?"
            )
        )

    def install(self, group, after=None):
        if self.installation_allowed(group):
            self.work("install", after, group=group)

    def browse_media(self):
        path = QFileDialog.getOpenFileName(
            self,
            self.trx("Choisir une vidéo", "Choose video"),
            "",
            self.trx("Vidéos", "Videos")
            + " (*.mp4 *.mkv *.avi *.mov *.webm *.m4v *.mpeg *.mpg *.ts *.wmv *.mts *.mxf);;"
            + self.trx("Tous les fichiers", "All files")
            + " (*)",
        )[0]
        if path:
            self.source.setText(path)

            def loaded(items):
                self.track.clear()
                self.track.addItems([f"{i + 1} · {s}" for i, s in enumerate(items)])

            self.work("probe", loaded, path=path)

    def extract(self):
        path = self.source.text().strip()
        if not path:
            return self.browse_media()
        if not path.startswith(("https://", "http://")) and not Path(path).is_file():
            return self.error(
                self.trx(
                    "Choisissez un fichier vidéo ou collez un lien YouTube.",
                    "Choose a video file or paste a YouTube link.",
                )
            )
        if not self.destination.text().strip():
            self.browse_destination()
        destination = self.destination.text().strip()
        if not destination:
            return
        if not Path(destination).is_dir():
            return self.error(
                self.trx("Choisissez un dossier de sortie existant.", "Choose an existing output folder.")
            )
        if path.startswith("http") and not self.confirm(
            self.trx(
                "Avez-vous l’autorisation de télécharger cette vidéo ?",
                "Are you authorized to download this video?",
            )
        ):
            return
        missing = self.mode.currentIndex() == 0 and not models.ready("speech")
        if missing and not self.installation_allowed("speech"):
            return
        self.work(
            "import_batch",
            self.open_project,
            install_speech=missing,
            device=self.compute(),
            percent=self.percent.value(),
            source=path,
            destination=destination,
            track=self.track.currentIndex() if not path.startswith("http") else 0,
            precise=self.mode.currentIndex() == 0,
            speakers=self.speakers.value(),
            start=self.start.value(),
            seconds=self.length.value(),
            language=[None, "fr", "en"][self.language.currentIndex()],
        )

    def import_folder(self):
        path = QFileDialog.getExistingDirectory(self)
        if path:
            self.work("import_batch", self.open_project, source=path)

    def open_project(self, key=None):
        self.refresh(project=key or self.projects.currentData())
        if self.projects.currentData():
            if self.tabs.currentIndex() == 2:
                self.load_project()
            else:
                self.tabs.setCurrentIndex(2)

    def refresh(self, person=None, project=None, voice=None):
        self.people = self.lib.people()
        self.versions = {v["id"]: v for v in self.lib.voices()}
        for box in (self.projects, self.person, self.target, self.voices, self.studio_voice):
            box.blockSignals(True)
            key = box.currentData()
            box.clear()
            if box is self.projects:
                for p in self.lib.projects():
                    box.addItem(p["name"] + " · " + p["id"][:6], p["id"])
                select(box, project or key)
            elif box in (self.person, self.target):
                box.setIconSize(QSize(26, 26))
                for k, p in self.people.items():
                    box.addItem(icon(self.lib, p), p["directory"] or p["name"], k)
                select(box, person or key)
            else:
                box.setIconSize(QSize(26, 26))
                for v in self.versions.values():
                    p = self.people[v["person"]]
                    title = v["alias"] or p["name"]
                    box.addItem(icon(self.lib, p, v), f"{title} · {p['id'][:5]}  /  v{v['version']}", v["id"])
                select(box, voice or key)
            box.blockSignals(False)
        self.show_person()
        if (
            voice
            or not self.people
            or self.create_picture.person != self.people.get(self.target.currentData(), {})
        ):
            self.reset_creation()
        self.voice_info()
        self.studio_picture()

    def people_page(self):
        tr = self.trx
        self.person = combo(tr("Personne", "Person"))
        self.person.setPlaceholderText(tr("Aucune fiche", "No people yet"))
        self.person.currentIndexChanged.connect(self.show_person)
        self.avatar = label()
        self.avatar.setAlignment(Qt.AlignCenter)
        self.person_title = label("", "heading")
        self.person_title.setAlignment(Qt.AlignCenter)
        self.files = QListWidget()
        self.files.setAccessibleName(tr("Extraits", "Clips"))
        self.files.setSelectionMode(QAbstractItemView.SingleSelection)
        self.checked_by_person = {}
        self.files.itemChanged.connect(self.check_count)
        self.count_label = label("", "muted")
        self.check_all = button(tr("Tout cocher", "Check all"), self.toggle_checks)
        self.assemble_button = button(
            tr("Assembler la sélection en WAV", "Assemble selection as WAV"), self.assemble, "primary"
        )
        self.files.itemDoubleClicked.connect(lambda *_: self.listen_file())
        self.reference = label("", "muted")
        self.page(
            tr("Personnes", "People"),
            (
                4,
                card(
                    label(tr("PORTRAITS", "PORTRAITS"), "category"),
                    self.person,
                    None,
                    self.avatar,
                    self.person_title,
                    None,
                    button(tr("+  Créer une fiche", "+  New person"), self.new_person, "primary"),
                    row(
                        button(tr("Modifier", "Edit"), lambda: self.new_person(self.person.currentData())),
                        button(tr("Supprimer", "Delete"), self.delete_person, "danger"),
                    ),
                ),
            ),
            (
                6,
                card(
                    label(tr("BIBLIOTHÈQUE", "LIBRARY"), "category"),
                    row(label(tr("Extraits validés", "Confirmed clips"), "heading"), None, self.count_label),
                    label(tr("Cochez les extraits à assembler.", "Check the clips to assemble."), "muted"),
                    self.files,
                    row(
                        button(tr("Écouter", "Play"), self.listen_file),
                        button(tr("Dossier WAV", "WAV folder"), self.open_person),
                        self.check_all,
                    ),
                    self.reference,
                    self.assemble_button,
                    row(
                        button(tr("Écouter le WAV", "Play WAV"), lambda: self.listen_ref(self.person)),
                        button(tr("Créer une voix  →", "Create a voice  →"), self.to_voice),
                    ),
                ),
            ),
        )

    def open_person(self):
        if key := self.person.currentData():
            open_dir(self.lib.folder(key) / "WAV")

    def checked_files(self):
        return [item.data(Qt.UserRole) for item in self.file_items() if item.checkState() == Qt.Checked]

    def file_items(self):
        return (self.files.item(i) for i in range(self.files.count()))

    def check_count(self):
        checked = set(self.checked_files())
        if key := self.person.currentData():
            self.checked_by_person[key] = checked
        total = self.files.count()
        self.count_label.setText(f"{len(checked)} / {total} WAV")
        self.assemble_button.setEnabled(bool(checked))
        self.check_all.setEnabled(bool(total))
        self.check_all.setText(
            self.trx("Tout décocher", "Uncheck all")
            if total and len(checked) == total
            else self.trx("Tout cocher", "Check all")
        )

    def set_checks(self, names):
        with QSignalBlocker(self.files):
            for item in self.file_items():
                item.setCheckState(Qt.Checked if item.data(Qt.UserRole) in names else Qt.Unchecked)
        self.check_count()

    def toggle_checks(self):
        self.set_checks(
            set()
            if len(self.checked_files()) == self.files.count()
            else {item.data(Qt.UserRole) for item in self.file_items()}
        )

    def show_person(self):
        self.files.clear()
        key = self.person.currentData()
        self.avatar.clear()
        self.reference.clear()
        self.person_title.setText(self.trx("Créez une fiche", "Add a person"))
        if not key:
            self.check_count()
            return
        p = self.people[key]
        self.avatar.setPixmap(icon(self.lib, p).pixmap(156, 156))
        self.person_title.setText(p["name"])
        for path in media.ordered_audio_files(self.lib.folder(key) / "WAV"):
            lot, _, number = path.stem.rpartition("-")
            project = self.projects.findData(lot)
            title = self.projects.itemText(project).rsplit(" · ", 1)[0] if project >= 0 else ""
            item = QListWidgetItem(f"{number}.wav   ·   {title}" if title and number.isdigit() else path.name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            item.setData(Qt.UserRole, path.name)
            item.setToolTip(path.name)
            self.files.addItem(item)
        self.set_checks(self.checked_by_person.get(key, set()))
        if not self.files.count() and not p["reference"]:
            self.reference.setText(
                self.trx(
                    "Dans Classification, validez les extraits déjà attribués pour retrouver leurs WAV ici.",
                    "Confirm your assigned clips in Classification to see their WAV files here.",
                )
            )
            return
        self.reference.setText(
            (
                self.trx("Référence prête", "Reference ready")
                if p["reference"]
                else self.trx("Aucune référence", "No reference")
            )
            + f"   ·   {self.files.count()} WAV"
        )

    def new_person(self, key=None):
        result = person_dialog(self, key)
        if result:
            self.refresh(person=result)
            if self.tabs.currentIndex() == 2 and self.state:
                active = self.state["active"]
                if len(active) < 10:
                    self.edit("active", active + [result])
                else:
                    self.choose_active()

    def delete_person(self):
        key = self.person.currentData()
        if key and self.confirm(
            self.trx("Supprimer la fiche et ses références ?", "Delete person and references?")
        ):
            self.lib.remove_person(key)
            self.refresh()

    def listen_file(self):
        if item := self.files.currentItem():
            self.player.play(self.lib.folder(self.person.currentData()) / "WAV" / item.data(Qt.UserRole))

    def ref(self, box):
        key = box.currentData()
        if key and self.people[key]["reference"]:
            return self.lib.folder(key) / self.people[key]["reference"]
        raise ValueError(
            self.trx("Ajoutez une référence WAV dans Personnes.", "Add a WAV reference in People.")
        )

    def listen_ref(self, box):
        self.player.play(self.ref(box))

    def assemble(self):
        paths = self.checked_files()
        if paths:
            self.work("assemble", self.refresh, person=self.person.currentData(), selected=paths)
        else:
            self.notice(self.trx("Sélectionnez des extraits", "Select clips"))

    def to_voice(self):
        select(self.target, self.person.currentData())
        self.tabs.setCurrentIndex(3)

    def sort_page(self):
        tr = self.trx
        self.clips = QListWidget()
        self.clips.setAccessibleName(tr("Extraits", "Clips"))
        self.clips.itemClicked.connect(lambda item: self.edit("go", self.clips.row(item)))
        self.clips.itemActivated.connect(lambda item: self.edit("go", self.clips.row(item)))
        self.title = label("", "heading")
        self.overlaps = label("", "muted")
        self.counter = label("", "category")
        self.gauge = QProgressBar()
        self.gauge.setTextVisible(False)
        self.transcript = label("", "heading")
        self.details = label("", "muted")
        self.prompt = label("", "message")
        self.grid = QGridLayout()
        self.reject = button(tr("Écarter", "Reject"), lambda: self.decide(None), "danger")
        self.restore = button(tr("Restaurer", "Restore"), lambda: self.edit("restore"))
        self.validate = button(tr("Valider le lot", "Confirm batch"), self.publish, "primary")
        self.validation_hint = label("", "muted")
        self.portraits = []
        self.page(
            tr("Classification", "Classification"),
            (
                4,
                card(
                    self.projects,
                    button(
                        tr("Importer un dossier WAV / MP3…", "Import WAV / MP3 folder…"), self.import_folder
                    ),
                    self.counter,
                    self.title,
                    self.gauge,
                    self.clips,
                    self.overlaps,
                    button(
                        tr("Ouvrir les fichiers", "Open files"),
                        lambda: self.state and open_dir(self.lib.project_dir(self.state["id"])),
                    ),
                ),
            ),
            (
                7,
                card(
                    label(tr("ÉCOUTE", "LISTEN"), "category"),
                    self.details,
                    self.transcript,
                    row(
                        button(tr("Retour", "Back"), self.back),
                        button(tr("Réécouter", "Replay"), self.replay),
                        button(tr("Pause / Reprise", "Pause / Resume"), self.player.pause),
                        self.reject,
                        self.restore,
                    ),
                    self.prompt,
                    self.grid,
                    None,
                    self.validation_hint,
                    row(
                        button(tr("+  Personne", "+  Person"), self.new_person),
                        button(tr("Voix actives", "Active people"), self.choose_active),
                        None,
                        self.validate,
                    ),
                ),
            ),
        )
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.KeyPress
            and self.isVisible()
            and self.tabs.currentIndex() == 2
            and not self.job
            and isinstance(obj, QWidget)
            and obj.window() == self
            and Qt.Key_0 <= event.key() <= Qt.Key_9
            and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)
        ):
            if not event.isAutoRepeat():
                self.number((event.key() - Qt.Key_1) % 10)
            return True
        return super().eventFilter(obj, event)

    def number(self, i):
        if i < len(self.portraits) and self.portraits[i].isEnabled():
            self.portraits[i].click()

    def choose_active(self):
        if not self.state or self.state["plan"] is not None:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(self.trx("Voix actives", "Active people"))
        layout = QVBoxLayout(dlg)
        choices = QListWidget()
        for key, p in self.people.items():
            item = QListWidgetItem(icon(self.lib, p), p["name"] + " · " + key[:5])
            item.setData(Qt.UserRole, key)
            item.setCheckState(Qt.Checked if key in self.state["active"] else Qt.Unchecked)
            choices.addItem(item)
        layout.addWidget(choices)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        if dlg.exec():
            self.edit(
                "active",
                [
                    choices.item(i).data(Qt.UserRole)
                    for i in range(choices.count())
                    if choices.item(i).checkState() == Qt.Checked
                ],
            )

    def back(self):
        if self.state:
            pos = self.state["cursor"]
            history = self.state["history"]
            fallback = (len(self.state["clips"]) if pos is None else pos) - 1
            index = history[-1][1] if history and history[-1][1] != pos else fallback
            self.edit("go", max(0, index))

    def edit(self, action, value=None):
        if not self.state or self.state["plan"] is not None:
            return
        s = self.state
        self.state = self.lib.edit(s["id"], s["revision"], action, value, self.heard)
        self.draw_sort()

    def load_project(self):
        key = self.projects.currentData()
        if not key:
            self.title.setText(self.trx("Aucun extrait à classer", "No clips to sort"))
            self.reject.setEnabled(False)
            self.restore.setEnabled(False)
            self.validate.setEnabled(False)
            return
        self.state = self.lib.load(key)
        self.draw_sort()

    def draw_sort(self):
        s = self.state
        tr = self.trx
        pos = s["cursor"]
        self.title.setText(s["name"][:48])
        self.clips.clear()
        counts = {k: [] for k in self.people}
        done = 0
        for i, c in enumerate(s["clips"]):
            if c["person"] in counts:
                counts[c["person"]].append(c["duration_s"])
            done += c["status"] != "pending"
            who = self.people.get(c["person"], {}).get("name", "×" if c["status"] == "rejected" else "—")
            self.clips.addItem(f"{i + 1:03d}    {who}    ·    {c['duration_s']:.2f} s")
        n = len(s["clips"])
        self.gauge.setValue(round(done * 100 / n))
        self.counter.setText(f"{done} / {n}   ·   " + tr("EXTRAITS", "CLIPS"))
        self.clips.setCurrentRow(-1 if pos is None else pos)
        self.overlaps.setText(
            tr("Chevauchements exclus", "Excluded overlaps") + "  ·  " + str(len(s["excluded_s"]))
        )
        self.overlaps.setToolTip("\n".join(f"{a:.2f} – {b:.2f} s" for a, b in s["excluded_s"]))
        for b in self.portraits:
            self.grid.removeWidget(b)
            b.hide()
            b.deleteLater()
        self.portraits = []
        for i, key in enumerate(s["active"]):
            p = self.people[key]
            items = counts[key]
            b = button(
                f"  {(i + 1) % 10}   {p['name'][:15]} · {key[:4]}\n  {len(items)}    /    {sum(items):.1f} s",
                lambda k=key, state=s: self.decide(k) if state is self.state else None,
            )
            b.setIcon(icon(self.lib, p))
            b.setIconSize(QSize(74, 74))
            self.grid.addWidget(b, i // 2, i % 2)
            self.portraits.append(b)
        assigned = sum(len(items) for items in counts.values())
        resumable = s["plan"] is not None
        has_work = assigned or any(c["published"] for c in s["clips"]) or done == n
        self.validate.setEnabled(bool(resumable or has_work))
        caption = tr("Valider le lot", "Confirm batch")
        if resumable:
            caption = tr("Reprendre la copie", "Resume copying")
        elif done < n and assigned:
            caption = tr(f"Valider {assigned} WAV", f"Confirm {assigned} WAVs")
        self.validate.setText(caption)
        self.validate.setAccessibleName(caption)
        if not has_work:
            hint = tr(
                "Attribuez un extrait pour activer la validation.", "Assign a clip to enable confirmation."
            )
        elif done < n:
            hint = tr(
                f"Les WAV seront copiés dans Personnes. Vous pourrez reprendre les {n - done} extraits en attente.",
                f"Your WAV files will appear in People. You can review the {n - done} remaining clips later.",
            )
        else:
            hint = tr(
                "Validez pour retrouver les WAV par personne.", "Confirm to see each person’s WAV files."
            )
        self.validation_hint.setText(hint)
        self.replay()

    def enable_choices(self, value):
        for b in [self.reject, *self.portraits]:
            b.setEnabled(value)

    def replay(self):
        self.player.stop()
        self.heard = None
        self.enable_choices(False)
        self.restore.setEnabled(False)
        s, tr = self.state, self.trx
        if not s:
            return
        self.details.clear()
        self.prompt.clear()
        if s["plan"] is not None:
            self.transcript.setText(
                tr("Validation interrompue. Cliquez sur Reprendre.", "Interrupted. Click Resume.")
            )
            return
        if s["cursor"] is None:
            self.transcript.setText(
                tr("Lot validé", "Batch confirmed")
                if s["validated"]
                else tr("Tri terminé · Validez le lot", "Finished · Confirm batch")
            )
            return
        c = s["clips"][s["cursor"]]
        rejected = c["status"] == "rejected"
        self.restore.setEnabled(rejected)
        bounds = f"{c['start_us'] / 1e6:.2f} – {c['end_us'] / 1e6:.2f} s" if c["start_us"] is not None else ""
        review = tr("Bord à vérifier", "Check boundary") if c.get("review") else ""
        self.details.setText("   ·   ".join(filter(None, [c["path"], bounds, c.get("speaker"), review])))
        self.transcript.setText(c.get("text") or tr("Extrait sans transcription", "Clip without transcript"))
        self.prompt.setText(tr("Écoute en cours…", "Playing…"))

        def finished():
            if self.state is not s or self.tabs.currentIndex() != 2 or self.job:
                return
            if rejected:
                self.prompt.setText(tr("Extrait écarté", "Rejected clip"))
                return
            self.heard = c["id"]
            self.enable_choices(True)
            self.prompt.setText(
                tr(
                    "Qui parle ? Cliquez sur un portrait ou tapez son numéro.",
                    "Who is speaking? Choose a portrait or press its number.",
                )
                if self.portraits
                else tr("Ajoutez une personne ou activez des voix.", "Add or activate a person.")
            )

        path = self.lib.project_dir(s["id"]) / c["path"]
        if not path.is_file():
            self.prompt.setText(
                tr(
                    "WAV introuvable. Vérifiez le dossier de sortie du lot.",
                    "WAV not found. Check the batch output folder.",
                )
            )
            self.details.setToolTip(str(path))
            return
        self.details.setToolTip("")
        self.player.play(path, finished)

    def decide(self, key):
        if self.heard and time.monotonic() >= self.block_until and not self.job:
            self.block_until = time.monotonic() + QApplication.doubleClickInterval() / 1000
            self.edit("assign" if key else "reject", key)

    def publish(self):
        if self.state:
            self.work("validate", self.published, key=self.state["id"], revision=self.state["revision"])

    def published(self, key):
        self.state = self.lib.load(key)
        clips = self.state["clips"]
        assigned = [c for c in clips if c["person"]]
        if not assigned:
            return self.open_project(key)
        people = {c["person"] for c in assigned}
        person = next(
            (event[3] for event in reversed(self.state["history"]) if event[3] in people),
            assigned[0]["person"],
        )
        self.refresh(person=person, project=key)
        self.tabs.setCurrentIndex(1)
        selected = {Path(c["published"]).name for c in assigned if c["person"] == person}
        self.set_checks(selected)
        pending = sum(c["status"] == "pending" for c in clips)
        self.notice(
            self.trx(
                f"{len(assigned)} WAV classés · {pending} en attente",
                f"{len(assigned)} WAV files saved · {pending} pending",
            )
        )

    def voice_page(self):
        tr = self.trx
        self.target = combo(tr("Personne", "Person"))
        self.target.setPlaceholderText(tr("Aucune fiche", "No people yet"))
        self.target.setMinimumWidth(240)
        self.target.currentIndexChanged.connect(self.reset_creation)
        self.create_picture = PictureEditor(self)
        self.voice_name = QLineEdit()
        self.voice_name.setPlaceholderText(tr("Nom de la voix (facultatif)", "Voice name (optional)"))
        self.voice_name.setAccessibleName(tr("Nom de la voix", "Voice name"))
        self.voice_name.setMaxLength(60)
        self.saved_avatar = label()
        self.saved_avatar.setFixedSize(104, 104)
        self.modify = button(tr("Modifier la voix…", "Edit voice…"), self.modify_voice)
        self.packages = QMenu(self)
        self.open_package = self.packages.addAction(tr("Importer une voix…", "Import voice…"))
        self.save_package = self.packages.addAction(tr("Exporter la voix…", "Export voice…"))
        self.open_package.triggered.connect(self.import_voice)
        self.save_package.triggered.connect(self.export_voice)
        self.file_menu = button(tr("Fichier .vcln   ▾", "File .vcln   ▾"), self.voice_menu)
        self.voices = combo(tr("Voix", "Voices"))
        self.voices.setPlaceholderText(tr("Aucune version", "No versions yet"))
        self.voices.currentIndexChanged.connect(self.voice_info)
        self.passage = Passage(tr)
        self.passage.changed.connect(self.passage_changed)
        self.start_label = label()
        self.end_label = label()
        self.duration_label = label("", "muted")
        self.start_label.setStyleSheet("color:#51ebff")
        self.end_label.setStyleSheet("color:#ff76c1")
        self.full_button = button(tr("Écouter tout", "Play all"), self.listen_full)
        self.preview_button = button(tr("Écouter la sélection", "Play selection"), self.preview)
        self.clone_button = button(tr("Cloner la voix", "Clone voice"), self.clone, "primary")
        self.consent = QCheckBox(
            tr("J’ai l’autorisation d’utiliser cette voix.", "I have permission to use this voice.")
        )
        self.chatter_status = label("", "muted")
        self.ref_title = label("", "muted")
        self.archive = label("", "muted")
        self.page(
            tr("Voix", "Voices"),
            (
                6,
                card(
                    label("CHATTERBOX   /   24 kHz", "category"),
                    label(tr("Créer une version", "Create a version"), "heading"),
                    row(self.target, self.voice_name),
                    self.create_picture,
                    self.ref_title,
                    self.passage,
                    row(self.start_label, None, self.duration_label, None, self.end_label),
                    row(self.full_button, self.preview_button),
                    None,
                    self.consent,
                    self.clone_button,
                ),
            ),
            (
                5,
                card(
                    label(tr("VERSIONS", "VERSIONS"), "category"),
                    label(tr("Voix enregistrées", "Saved voices"), "heading"),
                    self.voices,
                    row(self.saved_avatar, self.archive),
                    row(self.modify, self.file_menu),
                    button(tr("Écouter le passage", "Play sample"), self.play_sample),
                    button(tr("Utiliser dans le Studio", "Use in Studio"), self.use_voice),
                    button(tr("Retirer cette version", "Remove version"), self.remove_voice, "danger"),
                    None,
                    self.chatter_status,
                    button(
                        tr("Installer ou vérifier Chatterbox", "Install or check Chatterbox"),
                        lambda: self.install("chatter"),
                    ),
                ),
            ),
        )

    def reset_creation(self):
        self.consent.setChecked(False)
        if self.tabs.currentIndex() == 3:
            self.player.stop()
            self.prepare_timer.start(500)
        p = self.people.get(self.target.currentData(), {})
        self.passage.load(self.ref(self.target) if p.get("reference") else None)
        valid = self.passage.total >= 1000
        self.preview_button.setText(self.trx("Écouter la sélection", "Play selection"))
        for widget in (self.clone_button, self.full_button, self.preview_button, self.consent):
            widget.setEnabled(valid)
        for widget in (self.start_label, self.end_label, self.duration_label, self.passage):
            widget.setVisible(valid)
        if valid:
            self.ref_title.setText(
                self.time_label(self.passage.total)
                + "  ·  "
                + self.trx(
                    "Déplacez les deux repères pour isoler une voix.",
                    "Drag the two handles to isolate one voice.",
                )
            )
        elif p.get("reference"):
            self.ref_title.setText(
                self.trx(
                    "Choisissez un WAV lisible d’au moins une seconde.",
                    "Choose a readable WAV at least one second long.",
                )
            )
        else:
            self.ref_title.setText(
                self.trx("Ajoutez ou assemblez un WAV dans Personnes.", "Add or assemble a WAV in People.")
            )
        self.create_picture.load(p)
        self.voice_name.clear()

    def voice_menu(self):
        self.packages.popup(self.file_menu.mapToGlobal(self.file_menu.rect().bottomLeft()))

    def import_voice(self):
        tr = self.trx
        path = QFileDialog.getOpenFileName(
            self, tr("Importer une voix", "Import voice"), "", "VoiceCloner (*.vcln)"
        )[0]
        if not path or not self.confirm(
            tr(
                "Cette voix sera ajoutée à votre bibliothèque. Avez-vous l’autorisation de l’utiliser ?",
                "This voice will be added to your library. Do you have permission to use it?",
            )
        ):
            return

        def loaded(key):
            self.refresh(voice=key)
            self.use_voice()
            self.notice(tr("Voix importée", "Voice imported"))

        self.work("import_voice", loaded, source=path, authorized=True)

    def export_voice(self):
        tr = self.trx
        key = self.voices.currentData()
        if not key:
            return
        voice = self.versions[key]
        name = voice["alias"] or self.people[voice["person"]]["name"]
        suggested = re.sub(r"[^\w -]", "_", name).strip() or "Voice"
        path = QFileDialog.getSaveFileName(
            self, tr("Exporter la voix", "Export voice"), suggested + ".vcln", "VoiceCloner (*.vcln)"
        )[0]
        if not path or not self.confirm(
            tr(
                "Ce fichier contient le nom, l’image, le passage WAV et les données permettant de reproduire la voix. Avez-vous l’autorisation de les partager ?",
                "This file includes the name, image, WAV sample and data needed to reproduce the voice. Do you have permission to share them?",
            )
        ):
            return
        self.work(
            "export_voice",
            lambda f: self.notice(tr("Voix exportée · ", "Voice exported · ") + f),
            voice=key,
            destination=path,
            authorized=True,
        )

    def modify_voice(self):
        if v := self.versions.get(self.voices.currentData()):
            voice_dialog(self, v)

    def set_picture(self, box, picture):
        picture.clear()
        if v := self.versions.get(box.currentData()):
            picture.setPixmap(icon(self.lib, self.people[v["person"]], v).pixmap(picture.size()))

    def studio_picture(self):
        self.set_picture(self.studio_voice, self.studio_avatar)

    def voice_info(self):
        self.set_picture(self.voices, self.saved_avatar)
        self.modify.setEnabled(bool(self.voices.currentData()))
        self.save_package.setEnabled(bool(self.voices.currentData()))
        self.archive.setText(self.trx("Aucune voix enregistrée", "No saved voices"))
        if key := self.voices.currentData():
            meta = json.loads(self.versions[key]["metadata"])
            self.archive.setText(
                f"{meta['created'][:10]}   ·   {meta['duration_s']:.2f} s   ·   {meta['device'].upper()}\nChatterbox {meta['version']}"
            )

    @staticmethod
    def time_label(ms):
        minutes, ms = divmod(ms, 60000)
        return f"{minutes:02}:{ms // 1000:02}.{ms % 1000:03}"

    def passage_changed(self):
        if self.tabs.currentIndex() == 3:
            self.player.stop()
        self.passage.play_at(None)
        a, b = self.passage.start, self.passage.end
        self.start_label.setText(self.trx("Début  ", "Start  ") + self.time_label(a))
        self.end_label.setText(self.trx("Fin  ", "End  ") + self.time_label(b))
        self.duration_label.setText(self.trx("Durée  ", "Length  ") + self.time_label(b - a))

    def play_reference(self, path, offset):
        self.player.play(Path(path))
        player = self.player.player
        if player:
            self.preview_button.setText(self.trx("Réécouter la sélection", "Replay selection"))
            self.passage.play_at(offset)
            player.positionChanged.connect(
                lambda ms: self.passage.play_at(offset + ms) if self.player.player is player else None
            )
            player.playbackStateChanged.connect(
                lambda state: (
                    self.passage.play_at(None) if state == player.PlaybackState.StoppedState else None
                )
            )

    def listen_full(self):
        self.play_reference(self.ref(self.target), 0)

    def preview(self):
        start, seconds = self.passage.interval()
        source = self.ref(self.target)
        key = (source, source.stat().st_mtime_ns, start, seconds)
        if self.last_preview and self.last_preview[0] == key and self.last_preview[1].is_file():
            return self.play_reference(self.last_preview[1], self.passage.start)

        def play(path):
            self.discard_preview()
            self.last_preview = (key, Path(path))
            self.play_reference(path, self.passage.start)

        self.work(
            "preview",
            play,
            source=str(source),
            start=start,
            seconds=seconds,
        )

    def discard_preview(self):
        if self.last_preview:
            try:
                self.last_preview[1].unlink(missing_ok=True)
            except OSError:
                # Windows may still hold the previous decoder open.
                pass
            self.last_preview = None

    def clone(self):
        self.ref(self.target)
        if not self.consent.isChecked():
            return self.notice(self.trx("Confirmez votre autorisation.", "Please confirm permission."))
        if not models.ready("chatter"):
            return self.install("chatter")

        def created(key):
            self.refresh(voice=key)
            self.use_voice()

        start, seconds = self.passage.interval()
        self.work(
            "clone",
            created,
            person=self.target.currentData(),
            start=start,
            seconds=seconds,
            authorized=True,
            alias=self.voice_name.text(),
            portrait=self.create_picture.source,
            device=self.compute(),
        )

    def compute(self):
        return ("cpu", "cuda", "auto")[self.device.currentIndex()]

    def play_sample(self):
        if key := self.voices.currentData():
            self.player.play(HOME / "Voices" / key / "sample.wav")

    def use_voice(self):
        if key := self.voices.currentData():
            select(self.studio_voice, key)
            self.tabs.setCurrentIndex(4)

    def remove_voice(self):
        if (key := self.voices.currentData()) and self.confirm(
            self.trx(
                "Effacer cette voix, son avatar, son passage et ses métadonnées ? Les originaux et rendus restent.",
                "Delete voice, avatar, sample and metadata? Original files and renders will remain.",
            )
        ):
            self.player.stop()
            self.lib.remove_voice(key)
            self.refresh()

    def studio(self):
        tr = self.trx
        self.studio_voice = combo(tr("Voix cible", "Target voice"))
        self.studio_voice.setPlaceholderText(tr("Créez une voix dans Voix", "Create a voice under Voices"))
        self.studio_avatar = label()
        self.studio_avatar.setFixedSize(92, 92)
        self.studio_voice.currentIndexChanged.connect(self.studio_picture)
        self.studio_status = label("", "muted")
        self.text = QPlainTextEdit()
        self.text.setAccessibleName(tr("Texte", "Text"))
        self.text.setPlaceholderText(tr("Écrivez ici le texte à prononcer…", "Type your text here…"))
        self.lang_tts = combo(tr("Langue", "Language"), ["Français", "English"])
        self.devices = combo(tr("Entrée", "Input"))
        self.devices.setPlaceholderText(tr("Entrée par défaut", "Default input"))
        self.rec = button(tr("●  Enregistrer", "●  Record"), self.record, "danger")
        self.take_name = label(tr("Aucune prise", "No take"), "muted")
        self.result = label(tr("Aucun rendu", "No output"), "muted")
        self.page(
            "Studio",
            (
                6,
                card(
                    label(tr("01   /   SYNTHÈSE", "01   /   SYNTHESIS"), "category"),
                    label(tr("Texte vers voix", "Text to speech"), "heading"),
                    row(self.studio_avatar, column(self.studio_voice, self.studio_status)),
                    row(self.lang_tts, button("TXT…", self.read_text)),
                    self.text,
                    button(tr("Synthétiser", "Generate speech"), lambda: self.generate("tts"), "primary"),
                ),
            ),
            (
                5,
                card(
                    label(tr("02   /   CONVERSION", "02   /   CONVERSION"), "category"),
                    label(tr("Micro ou WAV", "Mic or WAV"), "heading"),
                    label(
                        tr(
                            "La conversion utilise la voix sélectionnée à gauche et le signal de votre prise.",
                            "Conversion uses the voice selected on the left and the signal from your take.",
                        ),
                        "muted",
                    ),
                    row(self.devices, button(tr("Entrées", "Inputs"), self.inputs)),
                    row(self.rec, button(tr("Importer WAV", "Import WAV"), self.read_take)),
                    self.take_name,
                    row(
                        button(tr("Écouter", "Play"), lambda: self.player.play(self.take)),
                        button(tr("Convertir", "Convert"), lambda: self.generate("convert"), "primary"),
                    ),
                    None,
                    label(tr("Dernier résultat", "Latest output"), "heading"),
                    self.result,
                    row(
                        button(tr("Réécouter", "Replay"), lambda: self.player.play(self.output)),
                        button(tr("Exporter WAV", "Export WAV"), self.export, "primary"),
                    ),
                ),
            ),
        )

    def read_text(self):
        path = QFileDialog.getOpenFileName(self, "", "", "TXT (*.txt)")[0]
        if path:
            self.text.setPlainText(Path(path).read_text(encoding="utf-8-sig"))

    def read_take(self):
        path = QFileDialog.getOpenFileName(self, "", "", "WAV (*.wav)")[0]
        if path and not self.recording:
            self.take = Path(path)
            self.take_name.setText(self.take.name)

    def inputs(self):
        import sounddevice as sd

        self.devices.clear()
        devices = sd.query_devices()
        for i, d in enumerate(devices):
            if d["max_input_channels"]:
                self.devices.addItem(f"{i} · {d['name']}", i)
        select(self.devices, sd.default.device[0])

    def record(self):
        import sounddevice as sd
        import soundfile as sf

        tr = self.trx
        if self.recording:
            stream, file = self.recording
            self.recording = None
            try:
                stream.stop()
                stream.close()
            finally:
                file.close()
                self.lang.setEnabled(True)
                self.settings_button.setEnabled(True)
                self.rec.setText(tr("●  Enregistrer", "●  Record"))
                self.take_name.setText(self.take.name)
            return
        if not self.devices.count():
            self.inputs()
        index = self.devices.currentData()
        if index is None:
            raise ValueError(tr("Aucune entrée", "No input"))
        self.player.stop()
        rate = int(sd.query_devices(index)["default_samplerate"])
        path = HOME / "Studio" / (uid() + ".wav")
        path.parent.mkdir(exist_ok=True)
        file = sf.SoundFile(path, "x", rate, 1, subtype="PCM_16")
        try:
            stream = sd.InputStream(
                device=index, samplerate=rate, channels=1, callback=lambda data, *_: file.write(data)
            )
            stream.start()
        except Exception:
            file.close()
            raise
        self.recording = stream, file
        self.lang.setEnabled(False)
        self.settings_button.setEnabled(False)
        self.take = path
        self.rec.setText(tr("■  Arrêter", "■  Stop"))
        self.take_name.setText(tr("Enregistrement…", "Recording…"))

    def generate(self, op):
        voice = self.studio_voice.currentData()
        if not voice:
            return self.notice(self.trx("Créez une voix avant de générer.", "Create a voice first."))
        if op == "convert" and not self.take:
            return self.notice(self.trx("Choisissez une prise.", "Choose a take."))
        if not models.ready("chatter"):
            return self.install("chatter")
        args = (
            {"text": self.text.toPlainText(), "language": ["fr", "en"][self.lang_tts.currentIndex()]}
            if op == "tts"
            else {"source": str(self.take)}
        )

        def rendered(path):
            self.output = Path(path)
            info = json.loads(self.output.with_suffix(".json").read_text(encoding="utf-8"))
            self.result.setText(f"{self.studio_voice.currentText()} · {info['duration_s']:.2f} s · Perth")
            self.player.play(self.output)

        self.work(op, rendered, voice=voice, device=self.compute(), **args)

    def export(self):
        if self.output:
            path = QFileDialog.getSaveFileName(self, "", "VoiceCloner.wav", "WAV (*.wav)")[0]
            if path:
                self.work("export", self.notice, source=str(self.output), destination=path)

    def closeEvent(self, event):
        self.prepare_timer.stop()
        self.idle.stop()
        if self.warming:
            self.warming.cancel()
            event.ignore()
            QTimer.singleShot(200, self.close)
            return
        if self.job:
            self.job.cancel()
            event.ignore()
            QTimer.singleShot(300, self.close)
            return
        if self.recording:
            self.record()
        QApplication.instance().removeEventFilter(self)
        self.voice_worker.close()
        self.player.stop()
        self.discard_preview()
        event.accept()


def language_menu(english):
    box = combo("Langue / Language", ["Français", "English"])
    box.setCurrentIndex(int(english))
    return box


def first_language():
    fonts()
    dlg = QDialog()
    dlg.setStyleSheet(STYLE)
    dlg.setWindowTitle("VoiceCloner")
    layout = QVBoxLayout(dlg)
    choice = language_menu(False)
    layout.addWidget(
        card(
            Brand(),
            label("Votre langue / Your language", "category"),
            choice,
            button("Continuer / Continue", dlg.accept, "primary"),
        )
    )
    if dlg.exec():
        return bool(choice.currentIndex())
    return None


def main():
    app = QApplication(sys.argv)
    lock = QLockFile(str(HOME / "desktop.lock"))
    if not lock.tryLock(0):
        QMessageBox.warning(None, "VoiceCloner", "Déjà ouvert / Already open")
        return 1
    settings = HOME / "settings.json"
    if settings.exists():
        english = bool(json.loads(settings.read_text(encoding="utf8")).get("english"))
    else:
        english = first_language()
        if english is None:
            return 0
        write_json(settings, {"english": english})
    app.window = Window(english, preload=True)
    sys.excepthook = lambda kind, err, tb: app.window.error(str(err))
    app.window.show()
    return app.exec()
