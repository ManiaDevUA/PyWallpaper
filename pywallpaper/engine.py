"""Playback engine: desktop windows, seamless switching and pauses."""

from __future__ import annotations

import logging
import os
from typing import Callable

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QVideoFrame
from PySide6.QtMultimediaWidgets import QVideoWidget

from . import winapi
from .config import Settings, is_supported, path_key
from .sources import Source, create_source

log = logging.getLogger(__name__)

QUALITY_FPS = {"low": 24, "medium": 30, "high": 0, "auto": 0}
ASPECT = {
    "fill": Qt.AspectRatioMode.KeepAspectRatioByExpanding,
    "fit": Qt.AspectRatioMode.KeepAspectRatio,
    "stretch": Qt.AspectRatioMode.IgnoreAspectRatio,
}
# Pause reasons that release the decoder completely (the GPU is needed elsewhere).
RELEASE_REASONS = {"game", "battery"}


class Surface(QVideoWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                            | Qt.WindowType.WindowDoesNotAcceptFocus
                            | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


class Engine(QObject):
    changed = Signal()                # state or file changed
    applied = Signal(str)             # a new wallpaper is on screen
    failed = Signal(str, str)         # path, message key

    def __init__(self, settings: Settings, parent: QObject | None, targets: Callable[[], list]) -> None:
        super().__init__(parent)
        self.settings = settings
        self.targets = targets
        self.path: str | None = None
        self.current: Source | None = None
        self.pending: Source | None = None
        self.position = 0
        self.reasons: set[str] = set()
        self.on_battery = False
        self.surfaces: list[Surface] = []
        self._host = 0
        self._game_override = False

        self._health = QTimer(self)
        self._health.setInterval(3000)
        self._health.timeout.connect(self._check_surfaces)
    # ---- state ---------------------------------------------------------

    @property
    def state(self) -> str:
        if self.path is None:
            return "loading" if self.pending else "stopped"
        if self.reasons:
            return "paused"
        return "loading" if self.pending or self.current is None else "playing"

    def current_position(self) -> int:
        return self.current.position() if self.current else self.position

    # ---- loading and switching ----------------------------------------

    def load(self, path: str, position: int = 0, user: bool = True) -> None:
        """Prepares the file in the background; the old one plays until the first frame."""
        path = os.path.abspath(path)
        if not is_supported(path) or not os.path.isfile(path):
            self.failed.emit(path, "err_not_found")
            return
        if user:
            self.reasons.discard("user")
        if self.pending and path_key(self.pending.path) == path_key(path):
            return
        self._cancel_pending()
        if self.current and self.path and path_key(path) == path_key(self.path):
            # The same file is already open: do not restart it.
            self._apply_pause_state()
            self.applied.emit(self.path)
            self.changed.emit()
            return
        source = create_source(path, position, self, self._gif_max_size())
        self.pending = source
        source.ready.connect(lambda s=source: self._on_ready(s))
        source.failed.connect(lambda message, s=source: self._on_failed(s, message))
        self.changed.emit()
        source.prepare()

    def _on_ready(self, source: Source) -> None:
        if source is not self.pending:
            return
        self.pending = None
        previous = winapi.foreground_window()  # before any window is created or shown
        if not self.surfaces and not self._create_surfaces():
            source.release()
            self.failed.emit(source.path, "err_desktop")
            self.changed.emit()
            return
        old, self.current = self.current, source
        switching = not self.path or path_key(self.path) != path_key(source.path)
        if old and switching:
            self.position_saved(old.path, old.position())
        self.path = source.path
        if old:
            old.release()  # detaches; its last frame stays visible
        self._connect_current()
        self._show_surfaces()
        self._keep_focus(previous)
        self._apply_pause_state()
        if switching:
            self.applied.emit(source.path)
        self.changed.emit()

    def position_saved(self, path: str, position: int) -> None:
        """Overridden by the owner to remember the position of a file."""

    def _on_failed(self, source: Source, message: str) -> None:
        if source is self.pending:
            self.pending = None
            if self.current:  # choosing a file cleared the manual pause; apply that to the old one
                self._apply_pause_state()
        elif source is self.current:
            # Error during playback: keep the last frame.
            self._freeze_frame()
            self.current = None
            self.path = None
        else:
            return
        source.release()
        self.failed.emit(source.path, message)
        self.changed.emit()

    def _cancel_pending(self) -> None:
        if self.pending:
            source, self.pending = self.pending, None
            source.release()

    def _connect_current(self) -> None:
        if self.current and self.surfaces:
            surface = self.surfaces[0]
            self.current.activate(surface.videoSink(), surface, self.fps_cap())

    # ---- controls ------------------------------------------------------

    def set_reason(self, reason: str, active: bool) -> None:
        if reason == "game":
            if not active:
                self._game_override = False
            elif self._game_override:
                return
        if active == (reason in self.reasons):
            return
        self.reasons.add(reason) if active else self.reasons.discard(reason)
        self._apply_pause_state()
        self.changed.emit()

    def pause(self) -> None:
        self.set_reason("user", True)

    def resume(self) -> None:
        """Manual resume overrides automatic pauses."""
        if "game" in self.reasons:
            self._game_override = True
        self.reasons.clear()
        self._apply_pause_state()
        self.changed.emit()

    def toggle_pause(self) -> None:
        self.resume() if self.reasons else self.pause()

    def restart(self) -> None:
        self.position = 0
        if self.current:
            self.current.restart()

    def stop(self) -> None:
        self._cancel_pending()
        if self.current:
            self.current.release()
            self.current = None
        self.path = None
        self.position = 0
        self.reasons.discard("user")
        self._destroy_surfaces()
        winapi.refresh_desktop(self._host)
        self.changed.emit()

    def shutdown(self) -> None:
        self.stop()

    def _apply_pause_state(self) -> None:
        if self.reasons & RELEASE_REASONS:
            if self.current:
                self.position = self.current.position()
                self._freeze_frame()
                self.current.release()
                self.current = None
        elif self.current:
            self.current.pause() if self.reasons else self.current.play()
        elif self.path and not self.pending and not self.reasons:
            self.load(self.path, self.position, user=False)

    def _freeze_frame(self) -> None:
        """Replaces the decoder frame with a plain image to free video memory."""
        if not self.surfaces:
            return
        sink = self.surfaces[0].videoSink()
        image = sink.videoFrame().toImage()
        if not image.isNull():
            sink.setVideoFrame(QVideoFrame(image.convertToFormat(QImage.Format.Format_RGB32)))

    # ---- quality -------------------------------------------------------

    def fps_cap(self) -> int:
        caps = [QUALITY_FPS.get(self.settings.quality, 0), self.settings.fps_limit]
        if self.settings.quality == "auto" and self.on_battery:
            caps.append(30)
        caps = [c for c in caps if c > 0]
        return min(caps) if caps else 0

    def _gif_max_size(self) -> QSize:
        if self.settings.quality == "low":
            return QSize(1280, 720)
        if self.settings.quality == "medium":
            return QSize(1920, 1080)
        sizes = [(m.rect[2] - m.rect[0], m.rect[3] - m.rect[1]) for m in self.targets()]
        return QSize(max(w for w, _ in sizes), max(h for _, h in sizes)) if sizes else QSize(1920, 1080)

    def apply_settings(self, rebuild: bool = False) -> None:
        if rebuild:
            self.rebuild_surfaces()
        else:
            for surface in self.surfaces:
                surface.setAspectRatioMode(ASPECT.get(self.settings.scaling, ASPECT["fill"]))
            self._connect_current()
        self.changed.emit()

    # ---- desktop windows ----------------------------------------------

    def _create_surfaces(self) -> bool:
        self._host = winapi.find_desktop_host()
        targets = self.targets()
        if not self._host or not targets:
            log.error("Desktop not found: host=%s monitors=%d", self._host, len(targets))
            return False
        for monitor in targets:
            surface = Surface()
            surface.setAspectRatioMode(ASPECT.get(self.settings.scaling, ASPECT["fill"]))
            surface.monitor_rect = monitor.rect
            # The size must also be set through Qt, otherwise show() resizes the window to the
            # frame size and the inner video window stays a small square in the corner.
            left, top, right, bottom = monitor.rect
            scale = surface.devicePixelRatio()
            surface.resize(round((right - left) / scale), round((bottom - top) / scale))
            winapi.attach_to_desktop(int(surface.winId()), self._host, monitor.rect)
            self.surfaces.append(surface)
        # Extra monitors show the same frames: the file is decoded once.
        for mirror in self.surfaces[1:]:
            self.surfaces[0].videoSink().videoFrameChanged.connect(mirror.videoSink().setVideoFrame)
        self._health.start()
        return True

    def _show_surfaces(self) -> None:
        for surface in self.surfaces:
            if not surface.isVisible():
                surface.show()
                winapi.attach_to_desktop(int(surface.winId()), self._host, surface.monitor_rect)
                winapi.fit_children(int(surface.winId()))

    def _keep_focus(self, previous: int) -> None:
        def restore() -> None:
            winapi.restore_foreground(previous, {int(s.winId()) for s in self.surfaces})

        restore()
        QTimer.singleShot(150, self, restore)  # activation can arrive asynchronously

    def _destroy_surfaces(self) -> None:
        self._health.stop()
        for surface in self.surfaces:
            surface.hide()
            surface.deleteLater()
        self.surfaces.clear()

    def rebuild_if_moved(self) -> None:
        if self.surfaces and [s.monitor_rect for s in self.surfaces] != [m.rect for m in self.targets()]:
            self.rebuild_surfaces()

    def rebuild_surfaces(self) -> None:
        """Recreates windows after monitor changes or an Explorer restart."""
        if not self.surfaces:
            return
        image = self.surfaces[0].videoSink().videoFrame().toImage()
        previous = winapi.foreground_window()
        old, self.surfaces = self.surfaces, []
        if not self._create_surfaces():
            self.surfaces = old
            self._health.start()
            return
        if not image.isNull():
            self.surfaces[0].videoSink().setVideoFrame(QVideoFrame(image))
        if self.current:
            self._connect_current()
        self._show_surfaces()
        self._keep_focus(previous)
        for surface in old:
            surface.hide()
            surface.deleteLater()

    def _check_surfaces(self) -> None:
        if not winapi.window_exists(self._host) or any(
                not winapi.window_exists(int(s.winId())) for s in self.surfaces):
            log.warning("Desktop layer is gone (Explorer restart?), restoring")
            self.rebuild_surfaces()
