"""Self-contained PySide6 port of the CyberFlux island and cut-corner controls."""

from functools import lru_cache
from pathlib import Path

from PySide6 import QtCore as core
from PySide6 import QtGui as gui
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QPushButton,
    QTabBar,
    QTabWidget,
    QWidget,
)


class Theme:
    background = "#050911"
    panel = "#091928"
    accent = "#00e5ff"
    border_color = "#163b50"


@lru_cache(maxsize=1)
def fonts():
    for face in ("Exo2", "Orbitron"):
        gui.QFontDatabase.addApplicationFont(str(Path(__file__).parent / "assets" / (face + ".ttf")))
    QApplication.styleHints().setColorScheme(Qt.ColorScheme.Dark)


def cut_path(r, c):
    x, y, a, b = r.left(), r.top(), r.right(), r.bottom()
    p = QPainterPath()
    p.moveTo(x + c, y)
    for u, v in [(a - c, y), (a, y + c), (a, b - c), (a - c, b), (x + c, b), (x, b - c), (x, y + c)]:
        p.lineTo(u, v)
    p.closeSubpath()
    return p


def paint_island(painter, rectangle, theme, *, accent=None, border=True):
    painter.save()
    try:
        painter.setRenderHint(gui.QPainter.RenderHint.Antialiasing)
        bounds = core.QRectF(rectangle).adjusted(4, 4, -5, -5)
        cut = min(24.0, bounds.width() / 5, bounds.height() / 5)
        path = cut_path(bounds, cut)
        fill = gui.QLinearGradient(bounds.topLeft(), bounds.bottomRight())
        fill.setColorAt(0, gui.QColor(theme.panel).lighter(115))
        fill.setColorAt(0.45, gui.QColor(theme.background))
        fill.setColorAt(1, gui.QColor(theme.panel))
        painter.fillPath(path, fill)
        painter.save()
        try:
            painter.setClipPath(path)
            light_pool = gui.QRadialGradient(bounds.bottomLeft(), max(120.0, bounds.width() * 0.65))
            tint = gui.QColor(accent or theme.accent)
            tint.setAlpha(16)
            light_pool.setColorAt(0, tint)
            tint.setAlpha(0)
            light_pool.setColorAt(1, tint)
            painter.fillPath(path, light_pool)
        finally:
            painter.restore()
        if border:
            edge = gui.QLinearGradient(bounds.topLeft(), bounds.bottomRight())
            edge.setColorAt(0, gui.QColor(accent or theme.accent))
            edge.setColorAt(0.35, gui.QColor(theme.border_color))
            edge.setColorAt(0.75, gui.QColor(theme.border_color))
            edge.setColorAt(1, gui.QColor(theme.border_color).lighter(170))
            painter.setBrush(core.Qt.BrushStyle.NoBrush)
            glow = gui.QColor(accent or theme.accent)
            glow.setAlpha(4)
            painter.setPen(gui.QPen(glow, 5))
            painter.drawPath(path)
            painter.setPen(gui.QPen(gui.QBrush(edge), 1))
            painter.drawPath(path)
            light = gui.QColor(accent or theme.accent)
            segments = gui.QPainterPath()
            segments.moveTo(bounds.left() + cut, bounds.top())
            segments.lineTo(bounds.left() + min(bounds.width() * 0.26, 150), bounds.top())
            segments.moveTo(bounds.left(), bounds.top() + cut + 8)
            segments.lineTo(bounds.left(), bounds.bottom() - cut)
            segments.lineTo(bounds.left() + cut, bounds.bottom())
            segments.lineTo(bounds.left() + cut + 32, bounds.bottom())
            segments.moveTo(bounds.right() - cut - 48, bounds.bottom())
            segments.lineTo(bounds.right() - cut, bounds.bottom())
            segments.lineTo(bounds.right(), bounds.bottom() - cut)
            for width, alpha in ((14, 5), (8, 14), (4, 30), (1.5, 255)):
                light.setAlpha(alpha)
                painter.setPen(gui.QPen(light, width))
                painter.drawPath(segments)
    finally:
        painter.restore()


class Island(QFrame):
    def paintEvent(self, event):
        with QPainter(self) as painter:
            paint_island(painter, self.rect(), Theme)


def surface(p, r, color, active=False, solid=False, enabled=True):
    path = cut_path(QRectF(r).adjusted(1, 1, -1, -1), min(10, r.height() / 4))
    grad = QLinearGradient(r.topLeft(), r.bottomRight())
    grad.setColorAt(
        0, QColor("#88faff" if active else "#16edff") if solid else QColor("#0b3544" if active else "#08202e")
    )
    grad.setColorAt(1, QColor("#00c7ee" if solid else "#08121e"))
    p.setOpacity(1 if enabled else 0.53)
    p.fillPath(path, grad)
    accent = QColor(color)
    accent.setAlpha(255 if active or solid else 94)
    p.setPen(QPen(accent, 1.6 if active else 1))
    p.drawPath(path)
    p.setOpacity(1)


class Button(QPushButton):
    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            accent = "#ff3d9b" if self.objectName() == "danger" else Theme.accent
            surface(
                p,
                self.rect(),
                accent,
                self.underMouse() or self.hasFocus(),
                self.objectName() == "primary" and self.isEnabled(),
                self.isEnabled(),
            )
        super().paintEvent(event)


class Combo(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(Theme.accent), 1.6))
            x, y = self.width() - 18, self.height() // 2
            p.drawLine(x - 5, y - 2, x, y + 3)
            p.drawLine(x, y + 3, x + 5, y - 2)


class Brand(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(312, 52)
        self.setAccessibleName("VoiceCloner")

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            for i, h in enumerate([4, 9, 16, 6, 12, 22, 14, 7, 11, 5, 2]):
                p.setPen(QPen(QColor(Theme.accent if i < 7 else "#eb62dc"), 3, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(4 + i * 5, 26 - h, 4 + i * 5, 26 + h)
            face = QFont("Orbitron")
            face.setPixelSize(26)
            face.setWeight(QFont.Black)
            p.setFont(face)
            p.setPen(QColor("#eef8ff"))
            p.drawText(70, 36, "VOICE")
            p.setPen(QColor(Theme.accent))
            p.drawText(70 + p.fontMetrics().horizontalAdvance("VOICE"), 36, "CLONER")


class NeonBar(QTabBar):
    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setDrawBase(False)
        self.setExpanding(True)
        self.setFont(QFont("Orbitron", 11, QFont.Bold))

    def tabSizeHint(self, index):
        return QSize(max(150, self.fontMetrics().horizontalAdvance(self.tabText(index)) + 74), 46)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            for i in range(self.count()):
                r = self.tabRect(i).adjusted(2, 1, -2, -1)
                chosen = i == self.currentIndex()
                hover = r.contains(self.mapFromGlobal(gui.QCursor.pos()))
                surface(p, r, Theme.accent, hover or (chosen and self.hasFocus()), chosen)
                face = QFont("Orbitron", 11, QFont.Bold)
                p.setFont(face)
                title = self.tabText(i)
                x = r.center().x() - (p.fontMetrics().horizontalAdvance(title) + 38) // 2
                p.setPen(QColor("#044d63" if chosen else Theme.accent))
                p.drawText(QRectF(x, r.top(), 34, r.height()), Qt.AlignVCenter, f"{i + 1:02d}")
                p.setPen(QColor("#001523" if chosen else "#def3ff"))
                p.drawText(QRectF(x + 36, r.top(), r.width() - 36, r.height()), Qt.AlignVCenter, title)


class Tabs(QTabWidget):
    def __init__(self):
        super().__init__()
        self.setTabBar(NeonBar())

    def resizeEvent(self, event):
        self.tabBar().setFixedWidth(self.width())
        super().resizeEvent(event)


class Waveform(QWidget):
    """Live audio levels from the Qt decoder, frozen when playback ends."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(36)
        self.setMinimumWidth(90)
        self.levels = []

    def append(self, buffer):
        if buffer.frameCount() == 0:
            return
        from array import array

        values = array("h", bytes(buffer.constData()))
        self.levels.extend(
            max(abs(v) for v in values[i : i + 480]) / 32768 for i in range(0, len(values), 480)
        )
        self.levels = self.levels[-240:]
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            n = self.width() // 4
            peaks = self.levels[-n:]
            for i in range(n):
                h = 1 if i >= len(peaks) else 1 + round(16 * peaks[i] ** 0.6)
                p.setPen(QPen(QColor("#125269" if h == 1 else Theme.accent if h < 14 else "#f454d8"), 2))
                p.drawLine(4 * i, 18 - h, 4 * i, 18 + h)


STYLE = """
QWidget {font: 11pt "Exo 2";color:#e1f3ff;background:transparent}
QWidget#desktop, QDialog, QMessageBox {background:#050911}
QLabel#category {font:bold 10pt "Orbitron";color:#00e5ff;letter-spacing:1px}
QLabel#heading {font:800 16pt "Orbitron";color:#eff9ff}
QLabel#muted {color:#a1bbd3}
QLabel#explanation {background:#0b2132;color:#deefff;border-left:3px solid #00e5ff;padding:14px}
QLabel#message {color:#36eaf8;font-weight:600}
QTabWidget::pane {border:0;border-top:1px solid #136176;top:3px}
QTabBar {font:bold 11pt "Orbitron"}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit,QListWidget {
 background:#091726;border:1px solid #20526a;padding:8px;selection-background-color:#00556c;selection-color:white}
QComboBox {border:1px solid #008ca5;padding-right:24px;color:#8ef6ff}
QComboBox::drop-down {width:23px;border:0}
QComboBox::down-arrow {image:none}
QComboBox QAbstractItemView, QMenu {background:#0b1c2b;selection-background-color:#075266;selection-color:white;border:1px solid #007995;outline:0}
QComboBox QAbstractItemView::item {min-height:32px}
QMenu::item {padding:10px 24px}
QMenu::item:selected {background:#075266}
QMenu::item:disabled {color:#738b9e}
QListWidget {outline:0;padding:4px}
QListWidget::item {padding:7px;border-bottom:1px solid #123044}
QListWidget::item:selected {background:#063947;color:#64f7ff;border-left:3px solid #00e5ff}
QListWidget::item:hover {background:#0a2b3a}
QPushButton {background:#0a2e40;border:1px solid #167691;padding:8px 13px;font-weight:600}
Button {background:transparent;border:none;padding:9px 14px;min-height:20px}
Button:hover {color:#73faff}
Button:pressed {padding-top:11px;padding-bottom:7px}
Button#primary {font-weight:bold;color:#001a26}
Button#danger {color:#ff84bb}
QPushButton:disabled,Button#primary:disabled,Button#danger:disabled {color:#70869a}
QCheckBox {spacing:10px}
QCheckBox::indicator {width:16px;height:16px;border:1px solid #00dbf7;background:#091726}
QCheckBox::indicator:checked {background:#00e5ff;border:3px solid #18596b;width:12px;height:12px}
QCheckBox:focus {color:#ff84bb}
QComboBox:focus,QLineEdit:focus,QListWidget:focus,QPlainTextEdit:focus,QSpinBox:focus,QDoubleSpinBox:focus {border:1px solid #00e5ff}
QProgressBar {background:#124052;border:none;height:6px;max-height:6px}
QProgressBar::chunk {background:#00e5ff}
QScrollArea {border:0}
QScrollBar {background:#07121d;border:none}
QScrollBar:vertical {width:10px}
QScrollBar:horizontal {height:10px}
QScrollBar::handle {background:#00798c;min-height:18px;min-width:18px}
QScrollBar::add-line,QScrollBar::sub-line {height:0;width:0}
QToolTip {color:white;background:#103245;padding:6px}
"""
