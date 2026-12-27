"""Settings page."""

from __future__ import annotations

import os
from typing import Callable

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QPushButton, QVBoxLayout, QWidget)

from .. import winapi
from ..controller import Controller
from ..i18n import LANGUAGES, tr


def monitor_labels(monitors: list[winapi.Monitor]) -> list[tuple[str, str]]:
    """(device, label) pairs with display name, resolution and the primary mark."""
    # Qt knows the monitor model; its screen origin matches the native monitor origin.
    names = {(s.geometry().x(), s.geometry().y()): s.name() for s in QGuiApplication.screens()}
    result = []
    for index, monitor in enumerate(monitors, 1):
        left, top, right, bottom = monitor.rect
        label = tr("monitor_name", index=index, name=names.get((left, top)) or monitor.name.strip("\\."),
                   width=right - left, height=bottom - top)
        result.append((monitor.name, label + (tr("primary_mark") if monitor.primary else "")))
    return result


class SettingsPage(QWidget):
    def __init__(self, controller: Controller, retranslate: Callable[[], None]) -> None:
        super().__init__()
        self.setObjectName("page")
        self.controller = controller
        self.retranslate = retranslate
        settings = controller.settings
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(12)

        behaviour = self._panel(layout, tr("behaviour"))
        language = QFormLayout()
        behaviour.addLayout(language)
        box = self._combo("language", list(LANGUAGES.items()))
        # Deferred: the page is rebuilt, so the combo must not be destroyed inside its own signal.
        box.currentIndexChanged.connect(lambda _: QTimer.singleShot(0, self.retranslate))
        language.addRow(tr("language"), box)
        for name in ("game_mode", "auto_resume", "pause_on_battery"):
            check = QCheckBox(tr(name))
            check.setChecked(getattr(settings, name))
            check.toggled.connect(lambda value, n=name: controller.update_setting(n, value))
            behaviour.addWidget(check)
        autostart = QCheckBox(tr("autostart"))
        autostart.setChecked(winapi.autostart_enabled())
        autostart.toggled.connect(controller.set_autostart)
        behaviour.addWidget(autostart)

        video = self._panel(layout, tr("image"))
        form = QFormLayout()
        video.addLayout(form)
        form.addRow(tr("scaling"), self._combo("scaling", [
            (v, tr(f"scaling_{v}")) for v in ("fill", "fit", "stretch")]))
        screens = [("primary", tr("monitor_primary")), ("secondary", tr("monitor_secondary")),
                   ("all", tr("monitor_all"))] + monitor_labels(winapi.monitors())
        form.addRow(tr("monitor"), self._combo("monitor", screens))
        form.addRow(tr("quality"), self._combo("quality", [
            (v, tr(f"quality_{v}")) for v in ("auto", "low", "medium", "high")]))
        form.addRow(tr("fps_limit"), self._combo("fps_limit", [
            (0, tr("unlimited")), (60, "60"), (30, "30"), (24, "24"), (15, "15")]))
        video.addWidget(self._note(tr("fps_note")))

        storage = self._panel(layout, tr("storage"))
        storage.addWidget(self._note(tr("storage_note")))
        self.folder = QLineEdit(str(controller.storage_path))
        self.folder.setReadOnly(True)
        storage.addWidget(self.folder)
        row = QHBoxLayout()
        for text, slot in ((tr("storage_choose"), self._choose), (tr("storage_open"), self._open),
                           (tr("storage_default"), lambda: self._change(""))):
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, s=slot: s())
            row.addWidget(button)
        row.addStretch()
        storage.addLayout(row)

        exclusions = self._panel(layout, tr("exclusions"))
        exclusions.addWidget(self._note(tr("exclusions_hint")))
        self.list = QListWidget()
        self.list.addItems(settings.exclusions)
        self.list.setFixedHeight(130)
        exclusions.addWidget(self.list)
        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText(tr("exclusions_input"))
        self.input.returnPressed.connect(self._add)
        row.addWidget(self.input, 1)
        for text, slot in ((tr("button_add"), self._add), (tr("button_remove"), self._remove)):
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, s=slot: s())
            row.addWidget(button)
        exclusions.addLayout(row)
        layout.addStretch()

    @staticmethod
    def _note(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("muted")
        label.setWordWrap(True)
        return label

    @staticmethod
    def _panel(parent: QVBoxLayout, title: str) -> QVBoxLayout:
        frame = QFrame()
        frame.setObjectName("panel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 12, 16, 14)
        label = QLabel(title)
        label.setObjectName("section")
        layout.addWidget(label)
        parent.addWidget(frame)
        return layout

    def _combo(self, name: str, options: list[tuple]) -> QComboBox:
        combo = QComboBox()
        for value, text in options:
            combo.addItem(text, value)
        combo.setCurrentIndex(max(0, combo.findData(getattr(self.controller.settings, name))))
        combo.currentIndexChanged.connect(
            lambda _: self.controller.update_setting(name, combo.currentData()))
        return combo

    def _choose(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("storage"), str(self.controller.storage_path))
        if folder:
            self._change(os.path.normpath(folder))

    def _change(self, folder: str) -> None:
        if self.controller.change_storage(folder):
            self.folder.setText(str(self.controller.storage_path))

    def _open(self) -> None:
        try:
            os.startfile(self.controller.storage_path)
        except OSError:
            self.controller.error.emit(tr("open_failed"))

    def _add(self) -> None:
        name = self.input.text().strip().lower()
        if name and not name.endswith(".exe"):
            name += ".exe"
        if name and name not in self.controller.settings.exclusions:
            self.controller.update_setting("exclusions", self.controller.settings.exclusions + [name])
            self.list.addItem(name)
        self.input.clear()

    def _remove(self) -> None:
        item = self.list.currentItem()
        if item:
            kept = [n for n in self.controller.settings.exclusions if n != item.text()]
            self.controller.update_setting("exclusions", kept)
            self.list.takeItem(self.list.row(item))
