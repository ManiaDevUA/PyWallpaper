"""Preview with caption, wallpaper tile and tile grid."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEasingCurve, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..i18n import tr
from .theme import ACCENT


class Preview(QWidget):
    """Rounded picture that zooms and highlights smoothly on hover."""

    clicked = Signal()

    def __init__(self, radius: int = 12, hover: bool = True) -> None:
        super().__init__()
        self.radius = radius
        self.pixmap = QPixmap()
        self.placeholder = tr("no_preview")
        self.caption = ""
        self.active = False
        self._glow = 0.0
        self._hover = hover
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(160)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._set_glow)
        if hover:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_image(self, path: Path | None) -> None:
        self.pixmap = QPixmap(str(path)) if path else QPixmap()
        self.update()

    def _set_glow(self, value: float) -> None:
        self._glow = value
        self.update()

    def _animate(self, end: float) -> None:
        if self._hover:
            self._animation.stop()
            self._animation.setStartValue(self._glow)
            self._animation.setEndValue(end)
            self._animation.start()

    def enterEvent(self, event) -> None:
        self._animate(1.0)

    def leaveEvent(self, event) -> None:
        self._animate(0.0)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        clip = QPainterPath()
        clip.addRoundedRect(area, self.radius, self.radius)
        painter.setClipPath(clip)
        painter.fillRect(area, QColor("#1d1e2b"))
        if self.pixmap.isNull():
            painter.setPen(QColor("#6b6d82"))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, self.placeholder)
        else:
            zoom = 1.0 + 0.04 * self._glow
            ratio = max(area.width() / self.pixmap.width(), area.height() / self.pixmap.height()) * zoom
            width, height = self.pixmap.width() * ratio, self.pixmap.height() * ratio
            target = QRectF(area.center().x() - width / 2, area.center().y() - height / 2, width, height)
            painter.drawPixmap(target, self.pixmap, QRectF(self.pixmap.rect()))
        if self.caption:
            shade = QLinearGradient(0, area.bottom() - 60, 0, area.bottom())
            shade.setColorAt(0, QColor(0, 0, 0, 0))
            shade.setColorAt(1, QColor(0, 0, 0, 190))
            painter.fillRect(QRectF(area.left(), area.bottom() - 60, area.width(), 60), shade)
            font = QFont(self.font())
            font.setPixelSize(16)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor("white"))
            text = painter.fontMetrics().elidedText(self.caption, Qt.TextElideMode.ElideMiddle,
                                                    int(area.width() - 28))
            painter.drawText(area.adjusted(14, 0, -14, -12),
                             Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft, text)
        painter.setClipping(False)
        if self.active or self._glow > 0:
            color = QColor(ACCENT)
            color.setAlphaF(1.0 if self.active else self._glow)
            painter.setPen(QPen(color, 2))
            painter.drawRoundedRect(area, self.radius, self.radius)


class Tile(QWidget):
    apply = Signal(str)
    favorite = Signal(str)
    remove = Signal(str)

    WIDTH = 214

    def __init__(self, path: str, favorite: bool, removable: bool, active: bool, thumbnail: Path | None) -> None:
        super().__init__()
        self.path = path
        self.setFixedWidth(self.WIDTH)
        self.setToolTip(path)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.preview = Preview()
        self.preview.active = active
        self.preview.setFixedHeight(120)
        self.preview.set_image(thumbnail)
        if not Path(path).is_file():
            self.preview.placeholder = tr("file_missing")
        self.preview.clicked.connect(lambda: self.apply.emit(path))
        layout.addWidget(self.preview)
        row = QHBoxLayout()
        row.setSpacing(2)
        name = QLabel()
        name.setText(name.fontMetrics().elidedText(Path(path).name, Qt.TextElideMode.ElideMiddle, 140))
        row.addWidget(name, 1)
        row.addWidget(self._button("★" if favorite else "☆", tr("tip_favorite"), lambda: self.favorite.emit(path)))
        if removable:
            row.addWidget(self._button("✕", tr("tip_remove"), lambda: self.remove.emit(path)))
        layout.addLayout(row)

    @staticmethod
    def _button(text: str, tip: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setToolTip(tip)
        button.setFixedSize(30, 28)
        button.setStyleSheet("padding: 0; border: none; font-size: 15px;")
        button.clicked.connect(slot)
        return button


class TileGrid(QWidget):
    def __init__(self, empty_text: str) -> None:
        super().__init__()
        self.tiles: list[Tile] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.empty = QLabel(empty_text)
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty)
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        layout.addLayout(self.grid)
        layout.addStretch()
        self._columns = 0

    def set_tiles(self, tiles: list[Tile]) -> None:
        for tile in self.tiles:
            tile.hide()
            self.grid.removeWidget(tile)
            tile.deleteLater()
        self.tiles = tiles
        self.empty.setVisible(not tiles)
        self._columns = 0
        self._arrange()

    def _arrange(self) -> None:
        columns = max(1, (self.width() + 12) // (Tile.WIDTH + 12))
        if columns == self._columns:
            return
        self._columns = columns
        for index, tile in enumerate(self.tiles):
            self.grid.addWidget(tile, index // columns, index % columns)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._arrange()
