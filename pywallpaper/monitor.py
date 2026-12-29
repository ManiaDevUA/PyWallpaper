"""Detection of full-screen games and battery power."""

from __future__ import annotations

import logging
import os
import time
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from . import winapi
from .config import Settings

log = logging.getLogger(__name__)


class GameDetector:
    """Decides whether a game is running, tolerating brief focus loss."""

    ENTER_SAMPLES = 2
    EXIT_DELAY = 5.0

    def __init__(self, own_pid: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.own_pid = own_pid
        self.clock = clock
        self.active = False
        self.process = ""
        self._hits = 0
        self._hwnd = 0
        self._lost_at: float | None = None

    def is_game(self, info: winapi.WindowInfo | None, exclusions: set[str], d3d_fullscreen: bool) -> bool:
        if info is None or info.pid == self.own_pid:
            return False
        if info.class_name in winapi.SHELL_CLASSES or info.process in exclusions:
            return False
        return info.covers_monitor or d3d_fullscreen

    def update(self, foreground: winapi.WindowInfo | None, exclusions: set[str],
               d3d_fullscreen: bool = False, tracked: winapi.WindowInfo | None = None) -> bool:
        if self.is_game(foreground, exclusions, d3d_fullscreen):
            self._hits += 1
            self._lost_at = None
            if self.active or self._hits >= self.ENTER_SAMPLES:
                self.active = True
                self._hwnd = foreground.hwnd
                self.process = foreground.process
            return self.active

        self._hits = 0
        if not self.active:
            return False
        # The game stays full screen on another monitor while the user clicks next to it.
        if (tracked and tracked.covers_monitor and tracked.process not in exclusions
                and foreground and foreground.monitor != tracked.monitor):
            self._lost_at = None
            return True
        now = self.clock()
        if self._lost_at is None:
            self._lost_at = now
        if now - self._lost_at >= self.EXIT_DELAY:
            self.reset()
        return self.active

    @property
    def tracked_hwnd(self) -> int:
        return self._hwnd

    def reset(self) -> None:
        self.active = False
        self.process = ""
        self._hits = 0
        self._hwnd = 0
        self._lost_at = None


class SystemMonitor(QObject):
    game_changed = Signal(bool, str)
    battery_changed = Signal(bool)
    covered_changed = Signal(object)  # set of monitor names

    def __init__(self, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.detector = GameDetector(os.getpid())
        self.battery = False
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.poll)

    def start(self) -> None:
        self.timer.start()
        self.poll()

    def stop(self) -> None:
        self.timer.stop()

    def poll(self) -> None:
        try:
            self._poll_game()
            self.covered_changed.emit(winapi.covered_monitors() if self.settings.pause_when_covered else set())
            battery = winapi.on_battery()
            if battery != self.battery:
                self.battery = battery
                self.battery_changed.emit(battery)
        except Exception:
            log.exception("System polling failed")

    def _poll_game(self) -> None:
        was_active = self.detector.active
        if not self.settings.game_mode:
            self.detector.reset()
        else:
            exclusions = {name.lower() for name in self.settings.exclusions}
            foreground = winapi.window_info(winapi.foreground_window())
            tracked = winapi.window_info(self.detector.tracked_hwnd) if self.detector.active else None
            self.detector.update(foreground, exclusions, winapi.d3d_fullscreen_running(), tracked)
        if self.detector.active != was_active:
            log.info("Game Mode: %s %s", "game detected" if self.detector.active else "game closed",
                     self.detector.process)
            self.game_changed.emit(self.detector.active, self.detector.process)
