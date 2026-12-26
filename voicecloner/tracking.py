"""Live, bilingual CyberFlux extraction card."""

import json
from pathlib import Path
from time import monotonic

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QProgressBar, QVBoxLayout

from .cyber import Island, Theme
from .progress import Progress
from .widgets import button, label, row, stack


class Segments(QProgressBar):
    """Independent CyberFlux progress_line_segments with fractional blocks."""

    def __init__(self, title, color):
        super().__init__()
        self.setAccessibleName(title)
        self.color = QColor(color)
        self.setRange(0, 1000)
        self.setStyleSheet("min-height:18px;max-height:18px")
        self.setTextVisible(False)

    def paintEvent(self, event):
        with QPainter(self) as p:
            for i in range(10):
                x = round(i * (self.width() + 2) / 10)
                width = round((i + 1) * (self.width() + 2) / 10) - x - 2
                p.fillRect(x, 0, width, self.height(), QColor(Theme.border_color))
                fraction = max(0, min(1, self.value() / 100 - i))
                p.fillRect(x, 0, round(width * fraction), self.height(), self.color)


def meter(title, color):
    name = label(title)
    name.setStyleSheet("font-weight:600")
    value = label()
    value.setStyleSheet(f"font: bold 16pt 'Orbitron';color:{color}")
    value.setWordWrap(False)
    value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    bar = Segments(title, color)
    return stack(QVBoxLayout(), [row(name, None, value), bar]), value, bar


def elapsed(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"


class ExtractionPanel(Island):
    def __init__(self, tr, cancel):
        super().__init__()
        self.tr = tr
        self.setObjectName("card")
        self.setMaximumWidth(860)
        self.plan = None
        self.number = label("", "category")
        self.clock = label("", "muted")
        self.heading = label("", "heading")
        self.detail = label()
        self.next = label("", "muted")
        self.next.setWordWrap(False)
        self.note = label("", "muted")
        self.cancel = button(tr("Annuler", "Cancel"), cancel)
        self.cancel.setMinimumWidth(140)
        total, self.total_value, self.total_bar = meter(
            tr("Progression totale", "Overall progress"), Theme.accent
        )
        step, self.step_value, self.step_bar = meter(tr("Étape en cours", "Current step"), "#ff76c1")
        layout = stack(
            QVBoxLayout(self),
            [
                row(self.number, None, self.clock),
                self.heading,
                self.detail,
                step,
                total,
                self.note,
                row(self.next, None, self.cancel),
            ],
        )
        layout.setContentsMargins(44, 34, 44, 34)
        layout.setSpacing(16)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.hide()

    def start(self, args):
        tr = self.tr
        online = args["source"].startswith(("http://", "https://"))
        precise = args["precise"]
        self.plan = Progress(
            online=online,
            precise=precise,
            install=args["install_speech"],
            now=monotonic(),
            auto_language=not args["language"],
            percent=args["percent"],
        )
        self.titles = {
            1: tr("Téléchargement de la vidéo", "Downloading video"),
            2: tr("Extraction de l’audio", "Extracting audio"),
            3: tr("Détection des locuteurs", "Detecting speakers")
            if precise
            else tr("Détection des silences", "Detecting silence"),
            4: tr("Repérage des fins de phrases", "Finding sentence endings"),
            5: tr("Enregistrement", "Saving files"),
        }
        self.steps = list(dict.fromkeys(v[0] for v in self.plan.parts.values()))
        self.source = "YouTube" if online else Path(args["source"]).name
        self.source = self.source if len(self.source) < 44 else self.source[:21] + "…" + self.source[-18:]
        self.selection = ""
        self.percent = args["percent"]
        self.cancel.setEnabled(True)
        self.estimated = True
        self.describe({})
        self.tick()
        self.show()
        self.timer.start(200)

    def receive(self, n, message):
        data = json.loads(message)
        part = data.pop("part")
        self.plan.receive(part, n, monotonic(), data.get("limit"))
        self.estimated = n < 0 or data.get("estimate") or self.plan.limit > self.plan.base
        self.describe(data)
        self.tick()

    def describe(self, data):
        tr = self.tr
        p = self.plan
        index = self.steps.index(p.step) + 1
        self.number.setText(tr("ÉTAPE", "STEP") + f"  {index:02} / {len(self.steps):02}")
        self.heading.setText(self.titles[p.step])
        if p.part == "trim":
            self.heading.setText(tr("Découpe de l’audio", "Trimming audio"))
            self.selection = (
                tr("Début conservé", "Kept from start") + f"  {self.percent} %  ·  {data['duration']:.1f} s"
            )
        if index < len(self.steps):
            self.next.setText(tr("À suivre", "Next") + "   ·   " + self.titles[self.steps[index]])
        else:
            self.next.setText(tr("À suivre   ·   Classification", "Next   ·   Sorting"))
        detail = {
            "download": tr("Connexion à YouTube…", "Connecting to YouTube…"),
            "probe": tr("Vérification de la piste audio…", "Checking audio track…"),
            "decode": tr("Conversion en WAV mono à 24 kHz", "Converting to 24 kHz mono WAV"),
            "trim": tr("Durée conservée", "Selected duration"),
            "models": tr("Installation des modèles d’analyse", "Installing speech models"),
            "loading": tr(
                "Préparation du son et chargement des modèles", "Preparing audio and loading models"
            ),
            "speakers": tr("Recherche des prises de parole", "Finding speaker turns"),
            "whisper": tr("Chargement de Whisper", "Loading Whisper"),
            "language": tr("Identification de la langue", "Identifying language"),
            "transcribe": tr("Transcription et alignement des mots", "Transcribing and aligning words"),
            "silence": tr("Recherche des pauses dans la piste audio", "Finding pauses in the audio track"),
            "write": tr("Écriture des extraits WAV", "Writing WAV clips"),
            "finalize": tr(
                "Vérification des fichiers et sauvegarde du lot", "Checking files and saving the batch"
            ),
        }[p.part]
        if "file" in data:
            detail += "   ·   " + data["file"]
        if "duration" in data and p.part != "trim":
            detail += f"   ·   {data['duration']:.1f} s"
        if "done" in data:
            done, size = data["done"], data["total"]
            if p.part == "download":
                unit = tr("Mo", "MB")
                detail = tr("Audio de la vidéo", "Video audio") + f"   ·   {done / 1e6:.1f}"
                if size:
                    detail += f" / {size / 1e6:.1f}"
                detail += " " + unit
            elif p.part == "decode":
                detail += f"   ·   {done:.1f}" + (f" / {size:.1f}" if size else "") + " s"
            else:
                detail += f"   ·   {done} / {size}"
        if "index" in data:
            detail += (
                "   ·   " + tr("Passage", "Passage") if p.part == "transcribe" else "   ·  "
            ) + f" {data['index']} / {data['count']}"
        if "language" in data:
            detail += "   ·   " + data["language"].upper()
        if "device" in data:
            detail += "   ·   " + data["device"].upper()
        if "speakers" in data:
            detail += "   ·   " + tr("Locuteurs", "Speakers") + f"  {data['speakers']}"
        self.detail.setText(detail)

    def tick(self):
        now = monotonic()
        p = self.plan
        total, step = p.values(now)
        self.clock.setText(self.tr("Temps écoulé", "Elapsed") + f"   {elapsed(now - p.started)}")
        for value, text, bar in [
            (total, self.total_value, self.total_bar),
            (step, self.step_value, self.step_bar),
        ]:
            bar.setValue(int(value * 10))
            text.setText(f"{int(value)} %")
        note = self.selection or self.source
        if not p.finished:
            note += "   ·   " + self.tr("Étape", "Step") + "  " + elapsed(now - p.step_started)
            if self.estimated:
                note += "   ·   " + self.tr("Progression estimée", "Estimated progress")
        self.note.setText(note)

    def complete(self):
        self.timer.stop()
        self.cancel.setEnabled(False)
        self.plan.complete()
        self.tick()
        self.heading.setText(self.tr("Extraction terminée", "Extraction complete"))
        self.detail.setText(
            self.tr("Extraits enregistrés. Ouverture du lot…", "Clips saved. Opening the batch…")
        )

    def reset(self):
        self.timer.stop()
        self.plan = None
        self.hide()
