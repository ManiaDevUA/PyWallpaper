"""Global keyboard shortcuts (Ctrl+Alt+letter)."""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication

log = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
MODIFIERS = 0x0001 | 0x0002 | 0x4000  # Alt, Ctrl, no auto-repeat
user32 = ctypes.WinDLL("user32")
user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)


class Hotkeys(QAbstractNativeEventFilter):
    def __init__(self, actions: dict[str, Callable[[], None]]) -> None:
        super().__init__()
        self.actions = {index: (key, slot) for index, (key, slot) in enumerate(actions.items(), 1)}
        self.enabled = False

    def set_enabled(self, enabled: bool) -> None:
        if enabled == self.enabled:
            return
        self.enabled = enabled
        app = QCoreApplication.instance()
        if enabled:
            app.installNativeEventFilter(self)
        else:
            app.removeNativeEventFilter(self)
        for index, (key, _slot) in self.actions.items():
            if not enabled:
                user32.UnregisterHotKey(None, index)
            elif not user32.RegisterHotKey(None, index, MODIFIERS, ord(key)):
                log.warning("Ctrl+Alt+%s is already used by another program", key)

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam in self.actions:
                self.actions[msg.wParam][1]()
                return True, 0
        return False, 0
