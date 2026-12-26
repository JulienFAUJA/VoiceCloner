from PySide6.QtCore import QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtMultimedia import (
    QAudioBufferOutput,
    QAudioFormat,
    QAudioOutput,
    QMediaPlayer,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from .cyber import Button, Combo, Island, cut_path
from .pictures import FILTER, read_picture


def label(text="", name=""):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setWordWrap(True)
    w.setObjectName(name)
    return w


def button(text, fn, name=""):
    b = Button(text)
    b.setObjectName(name)
    b.setAccessibleName(text)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda: fn())
    return b


def stack(box, widgets):
    box.setSpacing(10)
    for w in widgets:
        if w is None:
            box.addStretch()
        elif isinstance(w, QLayout):
            box.addLayout(w)
        else:
            box.addWidget(w)
    return box


def row(*ws):
    return stack(QHBoxLayout(), ws)


def card(*ws):
    w = Island()
    w.setObjectName("card")
    box = stack(QVBoxLayout(w), ws)
    box.setContentsMargins(29, 24, 29, 25)
    return w


def combo(name, values=()):
    w = Combo()
    w.setAccessibleName(name)
    w.addItems(values)
    w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    w.setMinimumContentsLength(8)
    return w


def spin(name, default=0, maximum=86400):
    w = QDoubleSpinBox()
    w.setAccessibleName(name)
    w.setRange(0, maximum)
    w.setValue(default)
    w.setSuffix(" s")
    return w


def icon(lib, person, voice=None, *, source=None, initials=False):
    """Use only the selected files. A monogram is the empty state."""
    image = None
    if not initials:
        if source is None and voice and voice["avatar"]:
            source = lib.root / "Voices" / voice["id"] / voice["avatar"]
        if not source and person.get("portrait"):
            source = lib.folder(person["id"]) / person["portrait"]
        if source:
            try:
                image = read_picture(source)
            except (OSError, ValueError):
                pass
    pic = QPixmap(240, 240)
    pic.fill(Qt.transparent)
    with QPainter(pic) as painter:
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = cut_path(QRectF(3, 3, 234, 234), 36)
        hue = ["#00e5ff", "#ff63be", "#7da8ff", "#39f1ba"][int(person.get("id", "00")[1], 16) % 4]
        painter.fillPath(path, QColor("#092335"))
        painter.setClipPath(path)
        if image is not None:
            s = min(image.width(), image.height())
            painter.drawImage(
                QRectF(0, 0, 240, 240), image, QRectF((image.width() - s) / 2, (image.height() - s) / 2, s, s)
            )
        else:
            painter.setPen(QColor(hue))
            face = QFont("Orbitron")
            face.setPixelSize(88)
            face.setWeight(QFont.Black)
            painter.setFont(face)
            letters = "".join(word[0] for word in person.get("name", "").split()[:2])
            painter.drawText(pic.rect(), Qt.AlignCenter, letters.upper() or "+")
        painter.setClipping(False)
        painter.setPen(QPen(QColor(hue), 4))
        painter.drawPath(path)
    return QIcon(pic)


class PictureEditor(QWidget):
    """Keep edits pending until the parent form is committed."""

    def __init__(self, window, *, person_only=False):
        super().__init__()
        self.window = window
        self.person_only = person_only
        tr = window.trx
        self.preview = label()
        self.preview.setFixedSize(84, 84)
        self.preview.setAccessibleName("Avatar")
        self.pick = button(tr("Choisir une image…", "Choose image…"), self.browse)
        self.reset = button(tr("Retirer", "Remove"), self.clear)
        self.hint = label("", "muted")
        box = QGridLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.preview, 0, 0, 2, 1)
        box.addWidget(self.hint, 0, 1, 1, 2)
        box.addWidget(self.pick, 1, 1)
        box.addWidget(self.reset, 1, 2)
        box.setColumnStretch(1, 1)
        self.load({})

    def load(self, person, voice=None):
        self.person = person
        self.voice = voice
        self.source = None
        self.draw()

    def clear(self):
        self.source = ""
        self.draw()

    def browse(self):
        tr = self.window.trx
        path = QFileDialog.getOpenFileName(self, tr("Choisir un avatar", "Choose an avatar"), "", FILTER)[0]
        if path:
            try:
                read_picture(path)
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, "Avatar", str(exc))
                return
            self.source = path
            self.draw()

    def draw(self):
        tr = self.window.trx
        old = self.person.get("portrait") if self.person_only else (self.voice or {}).get("avatar")
        custom = bool(old if self.source is None else self.source)
        self.reset.setEnabled(custom)
        self.pick.setText(
            tr("Remplacer…", "Replace…") if custom else tr("Choisir une image…", "Choose image…")
        )
        fallback = (
            tr("Portrait de la fiche", "Person's portrait")
            if not self.person_only and self.person.get("portrait")
            else tr("Facultatif", "Optional")
        )
        self.hint.setText("Avatar   /   " + (tr("Personnalisé", "Custom") if custom else fallback))
        self.preview.setPixmap(
            icon(
                self.window.lib,
                self.person,
                self.voice,
                source=self.source,
                initials=self.person_only and self.source == "",
            ).pixmap(84, 84)
        )


def edit_dialog(window, title):
    dlg = QDialog(window)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(505)
    form = QFormLayout(dlg)
    form.setContentsMargins(24, 22, 24, 22)
    form.setSpacing(14)
    form.addRow(label(title, "heading"))
    return dlg, form


def confirm_buttons(window, dlg):
    tr = window.trx
    save = button(tr("Enregistrer", "Save"), dlg.accept, "primary")
    save.setDefault(True)
    return row(None, button(tr("Annuler", "Cancel"), dlg.reject), save)


def person_dialog(window, key=None):
    tr = window.trx
    p = window.lib.people().get(key, {})
    title = tr("Modifier la fiche", "Edit person") if key else tr("Créer une fiche", "Create a profile")
    dlg, form = edit_dialog(window, title)
    dlg.setMinimumWidth(570)
    explanation = label(
        tr(
            "Une fiche représente une personne qui parle dans la vidéo. Pendant le tri, cliquez sur son portrait pour lui attribuer l’extrait entendu. Son nom suffit pour commencer.",
            "A profile represents one speaker in the video. While sorting, click their portrait to assign the clip you just heard. You only need a name to get started.",
        ),
        "explanation",
    )
    explanation.setMinimumWidth(460)
    form.addRow(explanation)
    name = QLineEdit(p.get("name", ""))
    name.setMaxLength(60)
    form.addRow(tr("Nom", "Name"), name)
    picture = PictureEditor(window, person_only=True)
    picture.load(p)
    form.addRow(picture)
    line = QLineEdit()
    line.setPlaceholderText(tr("WAV facultatif · inchangé si vide", "Optional WAV · blank to keep"))

    def browse():
        path = QFileDialog.getOpenFileName(dlg, "", "", "WAV (*.wav)")[0]
        if path:
            line.setText(path)

    form.addRow(tr("Référence", "Reference"), row(line, button(tr("Parcourir…", "Browse…"), browse)))
    form.addRow(confirm_buttons(window, dlg))
    if dlg.exec():
        return window.lib.save(name.text(), picture.source, line.text() or None, person=key)


def voice_dialog(window, voice):
    tr = window.trx
    person = window.people[voice["person"]]
    dlg, form = edit_dialog(window, tr("Modifier la voix", "Edit voice"))
    form.addRow(label(f"{person['name']}   /   v{voice['version']}", "category"))
    name = QLineEdit(voice["alias"] or "")
    name.setMaxLength(60)
    name.setPlaceholderText(person["name"])
    form.addRow(tr("Nom de la voix", "Voice name"), name)
    picture = PictureEditor(window)
    picture.load(person, voice)
    form.addRow(picture)
    form.addRow(confirm_buttons(window, dlg))
    if dlg.exec():
        window.lib.update_voice(voice["id"], name.text(), picture.source)
        window.refresh()


class Player:
    def __init__(self, owner):
        self.owner = owner
        self.player = None

    def stop(self):
        old, self.player = self.player, None
        if old:
            old.stop()
            old.deleteLater()

    def pause(self):
        p = self.player
        if p:
            if p.playbackState() == QMediaPlayer.PlayingState:
                p.pause()
            elif p.playbackState() == QMediaPlayer.PausedState:
                p.play()

    def play(self, path, done=None):
        self.stop()
        if not path or not path.is_file():
            raise ValueError(self.owner.trx("Audio indisponible", "Audio unavailable"))
        player = self.player = QMediaPlayer(self.owner)
        output = QAudioOutput(player)
        output.setVolume(0.75)
        player.setAudioOutput(output)
        player.output = output
        player.started = False
        fmt = QAudioFormat()
        fmt.setChannelCount(1)
        fmt.setSampleRate(24000)
        fmt.setSampleFormat(QAudioFormat.Int16)
        levels = QAudioBufferOutput(fmt, player)
        self.owner.waveform.levels.clear()
        levels.audioBufferReceived.connect(
            lambda buf: self.owner.waveform.append(buf) if self.player is player else None
        )
        player.setAudioBufferOutput(levels)

        def status(event):
            if self.player is not player:
                return
            if (
                event == QMediaPlayer.EndOfMedia
                and player.started
                and done
                and player.error() == QMediaPlayer.NoError
                and not output.device().isNull()
            ):
                done()

        def failed(*_):
            if self.player is player:
                self.owner.notice(player.errorString() or "Audio ?")
                self.stop()

        if output.device().isNull():
            self.stop()
            raise ValueError(self.owner.trx("Sortie audio absente", "No audio output"))
        player.playbackStateChanged.connect(
            lambda state: setattr(player, "started", True) if state == QMediaPlayer.PlayingState else None
        )
        player.mediaStatusChanged.connect(status)
        player.errorOccurred.connect(failed)
        player.setSource(QUrl.fromLocalFile(str(path.resolve())))
        player.play()
