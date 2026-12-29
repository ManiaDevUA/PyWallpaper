"""Thin Win32 wrapper: desktop layer, monitors, windows, power, autostart."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import uuid
import winreg
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32")
ole32 = ctypes.WinDLL("ole32")
dwmapi = ctypes.WinDLL("dwmapi")

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
)


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32),
    ]


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD),
    ]


def _proto(dll, name, restype, *argtypes):
    function = getattr(dll, name)
    function.restype = restype
    function.argtypes = argtypes
    return function


HWND, BOOL, UINT, DWORD, LPCWSTR = wintypes.HWND, wintypes.BOOL, wintypes.UINT, wintypes.DWORD, wintypes.LPCWSTR

FindWindowW = _proto(user32, "FindWindowW", HWND, LPCWSTR, LPCWSTR)
FindWindowExW = _proto(user32, "FindWindowExW", HWND, HWND, HWND, LPCWSTR, LPCWSTR)
SendMessageTimeoutW = _proto(user32, "SendMessageTimeoutW", ctypes.c_ssize_t, HWND, UINT, wintypes.WPARAM,
                             wintypes.LPARAM, UINT, UINT, ctypes.c_void_p)
EnumWindows = _proto(user32, "EnumWindows", BOOL, WNDENUMPROC, wintypes.LPARAM)
SetParent = _proto(user32, "SetParent", HWND, HWND, HWND)
GetParent = _proto(user32, "GetParent", HWND, HWND)
SetWindowPos = _proto(user32, "SetWindowPos", BOOL, HWND, HWND, ctypes.c_int, ctypes.c_int,
                      ctypes.c_int, ctypes.c_int, UINT)
ShowWindow = _proto(user32, "ShowWindow", BOOL, HWND, ctypes.c_int)
SetForegroundWindow = _proto(user32, "SetForegroundWindow", BOOL, HWND)
IsWindow = _proto(user32, "IsWindow", BOOL, HWND)
IsWindowVisible = _proto(user32, "IsWindowVisible", BOOL, HWND)
IsIconic = _proto(user32, "IsIconic", BOOL, HWND)
IsZoomed = _proto(user32, "IsZoomed", BOOL, HWND)
GetForegroundWindow = _proto(user32, "GetForegroundWindow", HWND)
GetClassNameW = _proto(user32, "GetClassNameW", ctypes.c_int, HWND, wintypes.LPWSTR, ctypes.c_int)
GetWindowRect = _proto(user32, "GetWindowRect", BOOL, HWND, ctypes.POINTER(wintypes.RECT))
GetWindowLongW = _proto(user32, "GetWindowLongW", wintypes.LONG, HWND, ctypes.c_int)
MapWindowPoints = _proto(user32, "MapWindowPoints", ctypes.c_int, HWND, HWND, ctypes.c_void_p, UINT)
GetWindowThreadProcessId = _proto(user32, "GetWindowThreadProcessId", DWORD, HWND, ctypes.POINTER(DWORD))
MonitorFromWindow = _proto(user32, "MonitorFromWindow", wintypes.HMONITOR, HWND, DWORD)
GetMonitorInfoW = _proto(user32, "GetMonitorInfoW", BOOL, wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW))
EnumDisplayMonitors = _proto(user32, "EnumDisplayMonitors", BOOL, wintypes.HDC, ctypes.c_void_p,
                             MONITORENUMPROC, wintypes.LPARAM)
RedrawWindow = _proto(user32, "RedrawWindow", BOOL, HWND, ctypes.c_void_p, wintypes.HRGN, UINT)
OpenProcess = _proto(kernel32, "OpenProcess", wintypes.HANDLE, DWORD, BOOL, DWORD)
CloseHandle = _proto(kernel32, "CloseHandle", BOOL, wintypes.HANDLE)
QueryFullProcessImageNameW = _proto(kernel32, "QueryFullProcessImageNameW", BOOL, wintypes.HANDLE, DWORD,
                                    wintypes.LPWSTR, ctypes.POINTER(DWORD))
GetSystemPowerStatus = _proto(kernel32, "GetSystemPowerStatus", BOOL, ctypes.POINTER(SYSTEM_POWER_STATUS))
SHGetKnownFolderPath = _proto(shell32, "SHGetKnownFolderPath", ctypes.c_long, ctypes.c_void_p, DWORD,
                              wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p))
CoTaskMemFree = _proto(ole32, "CoTaskMemFree", None, ctypes.c_void_p)
SHQueryUserNotificationState = _proto(shell32, "SHQueryUserNotificationState", ctypes.c_long,
                                      ctypes.POINTER(ctypes.c_int))
DwmGetWindowAttribute = _proto(dwmapi, "DwmGetWindowAttribute", ctypes.c_long, HWND, DWORD,
                               ctypes.c_void_p, DWORD)
DwmSetWindowAttribute = _proto(dwmapi, "DwmSetWindowAttribute", ctypes.c_long, HWND, DWORD,
                               ctypes.c_void_p, DWORD)

SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                 "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow", "MultitaskingViewFrame"}


@dataclass(frozen=True)
class Monitor:
    name: str
    rect: tuple[int, int, int, int]  # left, top, right, bottom in physical pixels
    primary: bool


def _monitor_info(handle) -> Monitor | None:
    info = MONITORINFOEXW()
    info.cbSize = ctypes.sizeof(info)
    if not GetMonitorInfoW(handle, ctypes.byref(info)):
        return None
    r = info.rcMonitor
    return Monitor(info.szDevice, (r.left, r.top, r.right, r.bottom), bool(info.dwFlags & 1))


def monitors() -> list[Monitor]:
    found: list[Monitor] = []

    @MONITORENUMPROC
    def callback(handle, _dc, _rect, _param):
        monitor = _monitor_info(handle)
        if monitor:
            found.append(monitor)
        return True

    EnumDisplayMonitors(None, None, callback, 0)
    return sorted(found, key=lambda m: not m.primary)


def find_desktop_host() -> int:
    """WorkerW behind the desktop icons (Progman as a fallback)."""
    progman = FindWindowW("Progman", None)
    if not progman:
        return 0
    result = [0]

    @WNDENUMPROC
    def callback(hwnd, _param):
        if FindWindowExW(hwnd, None, "SHELLDLL_DefView", None):
            worker = FindWindowExW(None, hwnd, "WorkerW", None)
            if worker:
                result[0] = worker
        return True

    EnumWindows(callback, 0)  # read-only search for the icon view
    if not result[0]:
        # Ask Explorer to create the wallpaper layer, only when it does not exist yet.
        SendMessageTimeoutW(progman, 0x052C, 0, 0, 0, 1000, None)
        EnumWindows(callback, 0)
    return result[0] or progman


def owned_by_us(hwnd: int) -> bool:
    pid = DWORD()
    GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value == os.getpid()


def attach_to_desktop(hwnd: int, host: int, rect: tuple[int, int, int, int]) -> bool:
    # Safety net: only windows of this process are ever re-parented or moved.
    if not host or not owned_by_us(hwnd):
        return False
    if GetParent(hwnd) != host:
        SetParent(hwnd, host)
    point = wintypes.POINT(rect[0], rect[1])
    MapWindowPoints(None, host, ctypes.byref(point), 1)
    # SWP_NOACTIVATE | SWP_NOZORDER
    return bool(SetWindowPos(hwnd, None, point.x, point.y, rect[2] - rect[0], rect[3] - rect[1], 0x0014))


def fit_children(hwnd: int) -> None:
    """Keeps our native video child window as large as its parent (mixed-DPI safety)."""
    outer = wintypes.RECT()
    if not owned_by_us(hwnd) or not GetWindowRect(hwnd, ctypes.byref(outer)):
        return
    width, height = outer.right - outer.left, outer.bottom - outer.top
    child = FindWindowExW(hwnd, None, None, None)
    if child and owned_by_us(child):
        SetWindowPos(child, None, 0, 0, width, height, 0x0014)


def videos_dir() -> Path:
    """The user's Videos known folder (it may be redirected to another drive)."""
    guid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("18989B1D-99B5-455B-841C-AB7C74E4DDFC").bytes_le)
    result = ctypes.c_wchar_p()
    if SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(result)) == 0 and result.value:
        path = Path(result.value)
        CoTaskMemFree(result)
        return path
    return Path.home() / "Videos"


def refresh_desktop(host: int) -> None:
    """Repaints the desktop after hiding our layer without changing wallpaper settings."""
    if window_exists(host):
        # RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN | RDW_UPDATENOW
        RedrawWindow(host, None, None, 0x0185)


def covered_monitors() -> set[str]:
    """Monitors whose desktop is hidden by another program's maximized window (read-only check)."""
    found: set[str] = set()

    @WNDENUMPROC
    def callback(hwnd, _param):
        if IsWindowVisible(hwnd) and IsZoomed(hwnd) and not IsIconic(hwnd) and not owned_by_us(hwnd):
            cloaked = DWORD()  # windows on other virtual desktops are "visible" but cloaked
            DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
            monitor = _monitor_info(MonitorFromWindow(hwnd, 2))
            if monitor and not cloaked.value:
                found.add(monitor.name)
        return True

    EnumWindows(callback, 0)
    return found


def restore_foreground(previous: int, wallpapers: set[int]) -> None:
    """Gives focus back if showing a wallpaper window took it (only ever from our own window)."""
    if previous and previous not in wallpapers and foreground_window() in wallpapers and window_exists(previous):
        SetForegroundWindow(previous)


def window_exists(hwnd: int) -> bool:
    return bool(hwnd) and bool(IsWindow(hwnd))


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    pid: int
    class_name: str
    process: str
    monitor: str
    covers_monitor: bool


def process_name(pid: int) -> str:
    handle = OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        size = DWORD(len(buffer))
        if QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return os.path.basename(buffer.value).lower()
        return ""
    finally:
        CloseHandle(handle)


def window_info(hwnd: int) -> WindowInfo | None:
    if not window_exists(hwnd) or not IsWindowVisible(hwnd) or IsIconic(hwnd):
        return None
    buffer = ctypes.create_unicode_buffer(256)
    GetClassNameW(hwnd, buffer, len(buffer))
    pid = DWORD()
    GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    monitor = _monitor_info(MonitorFromWindow(hwnd, 2))
    rect = wintypes.RECT()
    if not monitor or not GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    left, top, right, bottom = monitor.rect
    covers = rect.left <= left and rect.top <= top and rect.right >= right and rect.bottom >= bottom
    # A maximized window with a title bar (hidden taskbar) is not a game.
    if covers and IsZoomed(hwnd) and GetWindowLongW(hwnd, -16) & 0x00C00000 == 0x00C00000:
        covers = False
    return WindowInfo(hwnd, pid.value, buffer.value, process_name(pid.value), monitor.name, covers)


def foreground_window() -> int:
    return GetForegroundWindow() or 0


def d3d_fullscreen_running() -> bool:
    state = ctypes.c_int()
    return SHQueryUserNotificationState(ctypes.byref(state)) == 0 and state.value == 3


def on_battery() -> bool:
    status = SYSTEM_POWER_STATUS()
    return bool(GetSystemPowerStatus(ctypes.byref(status))) and status.ACLineStatus == 0


def dark_title_bar(hwnd: int) -> None:
    value = ctypes.c_int(1)
    for attribute in (20, 19):  # 19 = older Windows 10 builds
        if DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)) == 0:
            break


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_command() -> str:
    if getattr(sys, "frozen", False):  # packaged .exe: there is no main.py to run
        return f'"{sys.executable}" --tray'
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    main = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{pythonw if pythonw.exists() else python}" "{main}" --tray'


def autostart_enabled(name: str = "PyWallpaper") -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, name)
        return True
    except OSError:
        return False


def set_autostart(enabled: bool, name: str = "PyWallpaper") -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
