"""Read a bounded thumbnail, respecting EXIF orientation. No external service."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImageReader

FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.webp)"


def read_picture(path):
    path = Path(path)
    if (
        path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
        or path.stat().st_size > 32 * 1024 * 1024
    ):
        raise ValueError("PNG, JPG, BMP, WebP · 32 MB max.")
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid() or size.isEmpty() or size.width() * size.height() > 32000000:
        raise ValueError("Image invalide / Invalid image · 32 MP max.")
    if max(size.width(), size.height()) > 768:
        reader.setScaledSize(size.scaled(768, 768, Qt.KeepAspectRatio))
    pic = reader.read()
    if pic.isNull():
        raise ValueError(reader.errorString())
    return pic
