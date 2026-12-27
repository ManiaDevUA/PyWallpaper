"""Dark theme and application icon."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QLinearGradient, QPainter, QPixmap, QPolygonF

ACCENT = "#7c6cff"
ACCENT_2 = "#4fd1c5"

STYLE = f"""
* {{ font-family: "Segoe UI"; font-size: 13px; color: #e8e8f0; outline: none; }}
#root {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #171724, stop:1 #0f1117); }}
QWidget#page, QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
#title {{ font-size: 22px; font-weight: 700; }}
#muted {{ color: #8e90a6; }}
#card, #panel {{ background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,18); border-radius: 16px; }}
#section {{ font-size: 15px; font-weight: 600; }}
QPushButton {{ background: rgba(255,255,255,16); border: 1px solid rgba(255,255,255,18);
    border-radius: 10px; padding: 8px 16px; }}
QPushButton:hover {{ background: rgba(255,255,255,30); border-color: rgba(255,255,255,40); }}
QPushButton:pressed {{ background: rgba(255,255,255,12); }}
QPushButton:disabled {{ color: #5d5f73; background: rgba(255,255,255,6); }}
QPushButton#primary {{ background: {ACCENT}; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: #8d7fff; }}
QPushButton#tab {{ background: transparent; border: none; color: #8e90a6; padding: 8px 14px; }}
QPushButton#tab:hover {{ color: #e8e8f0; background: rgba(255,255,255,10); }}
QPushButton#tab:checked {{ color: #ffffff; background: rgba(124,108,255,70); font-weight: 600; }}
QComboBox, QLineEdit, QListWidget {{ background: #20212f; border: 1px solid rgba(255,255,255,24);
    border-radius: 9px; padding: 6px 10px; min-width: 210px; }}
QComboBox QAbstractItemView {{ background: #20212f; selection-background-color: {ACCENT}; }}
QListWidget::item:selected {{ background: rgba(124,108,255,90); border-radius: 6px; }}
QCheckBox {{ spacing: 10px; padding: 4px 0; }}
QCheckBox::indicator {{ width: 34px; height: 18px; border-radius: 9px; background: #343649; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; }}
QScrollBar:vertical {{ background: transparent; width: 8px; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,40); border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QMenu {{ background: #20212f; border: 1px solid #36384c; padding: 6px; }}
QMenu::item {{ padding: 7px 24px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT}; }}
QMenu::item:disabled {{ color: #6b6d82; }}
#toast {{ background: #3a2030; border: 1px solid #a44a66; border-radius: 12px; padding: 12px 16px; }}
"""


def app_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 0, 64, 64)
    gradient.setColorAt(0, QColor(ACCENT))
    gradient.setColorAt(1, QColor(ACCENT_2))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(gradient))
    painter.drawRoundedRect(4, 4, 56, 56, 16, 16)
    painter.setBrush(QColor("white"))
    painter.drawPolygon(QPolygonF([QPointF(25, 19), QPointF(47, 32), QPointF(25, 45)]))
    painter.end()
    return QIcon(pixmap)
