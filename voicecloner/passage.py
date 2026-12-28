"""Self-contained CyberFlux waveform with two keyboard-accessible trim handles."""

from PySide6.QtCore import (
    QObject,
    QRectF,
    QRunnable,
    QSignalBlocker,
    Qt,
    QThreadPool,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSlider, QWidget

from .cyber import Theme, cut_path


class _Result(QObject):
    ready = Signal(object)


class _Envelope(QRunnable):
    """Reduce actual samples to peak bins without loading the complete track."""

    def __init__(self, path):
        super().__init__()
        self.path = path
        self.result = _Result()
        self.cancelled = False

    def _read_peaks(self, stream, peaks):
        from .native_audio import pcm_peaks, peak_bins

        if pcm_peaks(stream, peaks, lambda: self.cancelled):
            return
        import numpy as np
        import soundfile as sf

        stream.seek(0)
        peaks.fill(0)
        with sf.SoundFile(stream) as wav:
            size = len(wav)
            for data in wav.blocks(blocksize=65536, dtype="float32", always_2d=True):
                if self.cancelled:
                    return
                end = wav.tell()
                if peak_bins(data, end - len(data), size, peaks):
                    continue
                positions = np.arange(end - len(data), end, dtype=np.int64)
                bins = positions * len(peaks) // size
                np.maximum.at(peaks, bins, np.abs(data).max(axis=1))

    def run(self):
        import numpy as np

        peaks = np.zeros(1600, dtype=np.float32)
        try:
            with self.path.open("rb") as stream:
                self._read_peaks(stream, peaks)
        except (OSError, ValueError, RuntimeError):
            return
        if not self.cancelled:
            self.result.ready.emit((self, (np.nan_to_num(peaks) / max(float(peaks.max()), 0.001)).tolist()))


class _Handle(QSlider):
    def __init__(self, owner, title, color):
        super().__init__(Qt.Horizontal, owner)
        self.setAccessibleName(title)
        self.setToolTip(title)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setSingleStep(10)
        self.setPageStep(1000)
        self.color = QColor(color)
        self.setFocusPolicy(Qt.StrongFocus)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            path = cut_path(QRectF(self.rect()).adjusted(1, 1, -1, -1), 4)
            p.fillPath(path, self.color.lighter(145) if self.hasFocus() else self.color)
            p.setPen(QPen(QColor(Theme.background), 1.6))
            y = self.height() // 2
            for x in (self.width() // 2 - 2, self.width() // 2 + 2):
                p.drawLine(x, y - 8, x, y + 8)


class Passage(QWidget):
    """Endpoints are absolute milliseconds. A selection is at least one second."""

    changed = Signal()
    grip = 18

    def __init__(self, tr):
        super().__init__()
        self.setFixedHeight(86)
        self.setMinimumWidth(220)
        self.left = _Handle(self, tr("Début du passage", "Selection start"), Theme.accent)
        self.right = _Handle(self, tr("Fin du passage", "Selection end"), "#ff76c1")
        self.setMouseTracking(True)
        self.left.valueChanged.connect(lambda value: self.set_bounds(value, self.end))
        self.right.valueChanged.connect(lambda value: self.set_bounds(self.start, value))
        self.task = None
        self.load(None)

    def span(self):
        return max(1, self.width() - 2 * self.grip)

    def position(self, ms):
        return self.grip + round(self.span() * ms / max(1, self.total))

    def load(self, path):
        self.drag = None
        self.playhead = None
        self.peaks = []
        if self.task:
            self.task.cancelled = True
            self.task = None
        self.total = 0
        if path and path.is_file():
            import soundfile as sf

            try:
                with path.open("rb") as stream, sf.SoundFile(stream) as wav:
                    # Round the right edge outwards so the full selection keeps
                    # the last partial millisecond. Short WAVs stay ineligible.
                    ticks = len(wav) * 1000
                    self.total = (
                        (ticks + wav.samplerate - 1) // wav.samplerate
                        if len(wav) >= wav.samplerate
                        else ticks // wav.samplerate
                    )
            except (OSError, RuntimeError, ValueError):
                pass
        self.start, self.end = 0, self.total
        self.setEnabled(self.total >= 1000)
        for h in (self.left, self.right):
            h.setVisible(self.total >= 1000)
        if self.total >= 1000:
            self.set_bounds(0, self.total)
            self.task = _Envelope(path)
            self.task.result.ready.connect(self._receive, Qt.QueuedConnection)
            QThreadPool.globalInstance().start(self.task)
        self.update()

    def _receive(self, data):
        task, peaks = data
        if task is self.task:
            self.peaks = peaks
            self.task = None
            self.update()

    def interval(self):
        return self.start / 1000, (self.end - self.start) / 1000

    def set_bounds(self, start, end):
        if self.total < 1000:
            return
        self.start = max(0, min(self.total - 1000, start))
        self.end = min(self.total, max(self.start + 1000, end))
        with QSignalBlocker(self.left), QSignalBlocker(self.right):
            self.left.setRange(0, self.end - 1000)
            self.right.setRange(self.start + 1000, self.total)
            self.left.setValue(self.start)
            self.right.setValue(self.end)
        self._layout()
        self.changed.emit()

    def _layout(self):
        self.left.setGeometry(self.position(self.start) - self.grip, 4, self.grip, self.height() - 8)
        self.right.setGeometry(self.position(self.end), 4, self.grip, self.height() - 8)
        self.update()

    def resizeEvent(self, event):
        self._layout()

    def _hit(self, x):
        a, b = self.position(self.start), self.position(self.end)
        if a + 3 < x < b - 3:
            return "both"
        return "left" if x < (a + b) / 2 else "right"

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        x = event.position().x()
        part = self._hit(x)
        if part != "both":
            h = self.left if part == "left" else self.right
            h.setFocus()
            if not h.geometry().contains(event.position().toPoint()):
                h.setValue(round((x - self.grip) * self.total / self.span()))
        self.drag = part, x, self.start, self.end

    def mouseMoveEvent(self, event):
        x = event.position().x()
        self.setCursor(Qt.SizeAllCursor if self._hit(x) == "both" else Qt.SizeHorCursor)
        if not self.drag:
            return
        part, origin, start, end = self.drag
        delta = round((x - origin) * self.total / self.span())
        if part == "both":
            delta = max(-start, min(self.total - end, delta))
            self.set_bounds(start + delta, end + delta)
        elif part == "left":
            self.left.setValue(start + delta)
        else:
            self.right.setValue(end + delta)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.mouseMoveEvent(event)
            self.drag = None

    def play_at(self, ms):
        self.playhead = ms
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor("#081725"))
            if self.total < 1000:
                return
            a, b = self.position(self.start), self.position(self.end)
            p.fillRect(a, 5, b - a, self.height() - 10, QColor("#0c3544"))
            center = self.height() // 2
            for x in range(0, self.span(), 3):
                i = x * len(self.peaks) // self.span()
                j = (x + 3) * len(self.peaks) // self.span()
                peak = max(self.peaks[i : max(i + 1, j)], default=0)
                h = 1 + int(30 * min(1, peak) ** 0.65)
                px = x + self.grip
                p.setPen(QPen(QColor(Theme.accent if a <= px < b else "#386078"), 2))
                p.drawLine(px, center - h, px, center + h)
            if self.playhead is not None:
                p.setPen(QPen(QColor("#ffffff"), 2))
                x = self.position(self.playhead)
                p.drawLine(x, 0, x, self.height())
