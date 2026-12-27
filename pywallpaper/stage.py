"""Coordinates playback across monitors.

One "general" engine serves every selected monitor that has no wallpaper of its
own (the file is decoded once). Each monitor with its own assignment gets a
separate engine. A disconnected monitor keeps its assignment for later.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from . import winapi
from .config import Library, Settings, path_key
from .engine import Engine

log = logging.getLogger(__name__)


def selected_monitors(selection: str, available: list[winapi.Monitor]) -> list[winapi.Monitor]:
    """Resolves the monitor setting; falls back to the primary monitor."""
    primary = [m for m in available if m.primary] or available[:1]
    if selection == "all":
        return list(available)
    if selection == "secondary":
        return [m for m in available if not m.primary][:1] or primary
    return [m for m in available if m.name == selection] or primary


class Stage(QObject):
    changed = Signal()
    applied = Signal(str)
    failed = Signal(str, str)  # path, message key

    def __init__(self, settings: Settings, library: Library, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.library = library
        self.target = ""  # "" = all selected monitors, otherwise a device name
        self.on_battery = False
        self.reasons: set[str] = set()
        self.engines: dict[str, Engine] = {}
        self._signature: list = []
        self._replacing = False  # a common wallpaper is loading over individual ones
        self._timer = QTimer(self)
        self._timer.setInterval(3000)
        self._timer.timeout.connect(self.check_monitors)
        self._timer.start()
        self.engines[""] = self._create("")

    # ---- engines -------------------------------------------------------

    def _create(self, device: str) -> Engine:
        engine = Engine(self.settings, self, lambda d=device: self.monitors_for(d))
        engine.on_battery = self.on_battery
        engine.reasons = set(self.reasons)
        engine.position_saved = self.library.set_position
        engine.changed.connect(self.changed)
        engine.applied.connect(lambda path, d=device: self._on_applied(d, path))
        engine.failed.connect(lambda path, key, d=device: self._on_failed(d, path, key))
        return engine

    def monitors_for(self, device: str) -> list[winapi.Monitor]:
        available = winapi.monitors()
        if device:
            return [m for m in available if m.name == device]
        taken = set() if self._replacing else set(self.library.assignments)
        return [m for m in selected_monitors(self.settings.monitor, available) if m.name not in taken]

    def focused(self) -> Engine:
        """The engine whose state the interface shows."""
        if self.target in self.engines:
            return self.engines[self.target]
        general = self.engines[""]
        if general.path or general.pending or len(self.engines) == 1:
            return general
        return next(e for device, e in self.engines.items() if device)

    @property
    def path(self) -> str | None:
        return self.focused().path

    @property
    def pending(self):
        return self.focused().pending

    @property
    def current(self):
        return self.focused().current

    @property
    def state(self) -> str:
        return self.focused().state

    @property
    def active(self) -> bool:
        return any(e.path or e.pending for e in self.engines.values())

    def paths(self) -> set[str]:
        return {path_key(e.path) for e in self.engines.values() if e.path}

    # ---- loading -------------------------------------------------------

    def load(self, path: str, position: int = 0) -> None:
        if self.target:
            engine = self.engines.get(self.target) or self._create(self.target)
            self.engines[self.target] = engine
            engine.load(path, position)
        else:
            # A common wallpaper replaces the individual ones, but only once it is on screen.
            self._replacing = True
            self.engines[""].load(path, position)

    def restore(self) -> None:
        """Starts the saved wallpapers."""
        for device, path in list(self.library.assignments.items()):
            if self.monitors_for(device):
                self._start(device, path)
        if self.library.current and self.monitors_for(""):
            self._start("", self.library.current)

    def _start(self, device: str, path: str) -> None:
        entry = self.library.get(path)
        engine = self.engines.get(device) or self._create(device)
        self.engines[device] = engine
        engine.load(path, entry.position if entry else 0, user=False)

    def _on_applied(self, device: str, path: str) -> None:
        if device:
            self.library.assignments[device] = path
            self.library.mark_used(path, current=False)
            QTimer.singleShot(0, self.sync)  # the general engine gives up this monitor
        else:
            if self._replacing:
                self._replacing = False
                self.library.assignments.clear()
                self.engines[""].rebuild_if_moved()
                for other in [d for d in self.engines if d]:
                    self._drop(other)
            self.library.mark_used(path)
        self.applied.emit(path)

    def _on_failed(self, device: str, path: str, key: str) -> None:
        if not device and self._replacing:
            self._replacing = False
            QTimer.singleShot(0, self.engines[""].rebuild_if_moved)
        self.failed.emit(path, key)

    def _drop(self, device: str) -> None:
        engine = self.engines.pop(device)
        if engine.path:
            self.library.set_position(engine.path, engine.current_position())
        engine.shutdown()
        engine.deleteLater()

    # ---- monitors ------------------------------------------------------

    def check_monitors(self) -> None:
        signature = [(m.name, m.rect, m.primary) for m in winapi.monitors()]
        if signature and signature != self._signature:
            changed = bool(self._signature)
            self._signature = signature
            if changed:
                log.info("Monitor configuration changed: %s", signature)
                self.sync()
                for engine in self.engines.values():
                    engine.rebuild_surfaces()
                self.changed.emit()

    def sync(self) -> None:
        """Brings the engines in line with connected monitors and assignments."""
        if self.library.stopped:
            return
        for device in [d for d in self.engines if d]:
            if not self.monitors_for(device):
                self._drop(device)
        for device, path in list(self.library.assignments.items()):
            if device not in self.engines and self.monitors_for(device):
                self._start(device, path)
        general = self.engines[""]
        if not self.monitors_for(""):
            if general.path or general.pending:
                general.shutdown()
        elif not general.path and not general.pending and self.library.current:
            self._start("", self.library.current)
        else:
            general.rebuild_if_moved()

    def select_monitor(self) -> None:
        """Applies a new monitor selection without restarting."""
        was_active = self.active
        self.sync()
        if was_active:
            self.engines[""].rebuild_surfaces()

    # ---- controls ------------------------------------------------------

    def set_reason(self, reason: str, active: bool) -> None:
        self.reasons.add(reason) if active else self.reasons.discard(reason)
        for engine in self.engines.values():
            engine.set_reason(reason, active)

    def pause(self) -> None:
        self.set_reason("user", True)

    def resume(self) -> None:
        self.reasons.clear()
        for engine in self.engines.values():
            engine.resume()

    def restart(self) -> None:
        for engine in self.engines.values():
            engine.restart()

    def stop(self) -> None:
        self.reasons.discard("user")
        for engine in self.engines.values():
            if engine.path:
                self.library.set_position(engine.path, 0)
            engine.stop()

    def save_positions(self) -> None:
        for engine in self.engines.values():
            if engine.path:
                self.library.set_position(engine.path, engine.current_position())

    def apply_settings(self) -> None:
        for engine in self.engines.values():
            engine.on_battery = self.on_battery
            engine.apply_settings()

    def shutdown(self) -> None:
        self._timer.stop()
        for engine in self.engines.values():
            engine.shutdown()
