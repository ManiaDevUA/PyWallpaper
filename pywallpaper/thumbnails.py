"""Thumbnails: one at a time, cached on disk."""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QImageReader
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink

from .config import IMAGE_EXTENSIONS

log = logging.getLogger(__name__)

SIZE = QSize(480, 270)


class Thumbnailer(QObject):
    ready = Signal(str)  # source file path

    def __init__(self, cache: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.set_cache(cache)
        self._queue: list[str] = []
        self._failed: set[str] = set()
        self._player: QMediaPlayer | None = None
        self._sink: QVideoSink | None = None
        self._path: str | None = None
        self._suspended = False
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(lambda: self._finish(None))

    def set_cache(self, cache: Path) -> None:
        self.cache = cache
        try:
            cache.mkdir(parents=True, exist_ok=True)
        except OSError:
            log.warning("Thumbnail folder is unavailable: %s", cache)

    def file_for(self, path: str) -> Path:
        try:
            stamp = os.stat(path).st_mtime_ns
        except OSError:
            stamp = 0
        key = f"{os.path.normcase(path)}|{stamp}".encode()
        return self.cache / f"{hashlib.sha1(key).hexdigest()}.png"

    def request(self, path: str) -> Path | None:
        """Returns a ready thumbnail or queues it."""
        target = self.file_for(path)
        if target.exists():
            return target
        if os.path.isfile(path) and path not in self._failed and path != self._path and path not in self._queue:
            self._queue.append(path)
            QTimer.singleShot(0, self, self._next)
        return None

    def set_suspended(self, suspended: bool) -> None:
        self._suspended = suspended
        if not suspended:
            self._next()

    def shutdown(self) -> None:
        self._queue.clear()
        self._suspended = True
        self._release()

    def _next(self) -> None:
        if self._path or self._suspended or not self._queue:
            return
        self._path = self._queue.pop(0)
        if self._path.lower().endswith((".gif",) + IMAGE_EXTENSIONS):
            reader = QImageReader(self._path)
            reader.setAutoTransform(True)
            self._finish(reader.read())
            return
        self._player = QMediaPlayer(self)
        self._sink = QVideoSink(self)
        self._player.setVideoOutput(self._sink)
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(lambda *_: self._finish(None))
        self._timeout.start(8000)
        self._player.setSource(QUrl.fromLocalFile(self._path))

    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if not self._player:
            return
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            self._position = min(self._player.duration() // 3, 30000)
            self._player.setPosition(self._position)
            self._player.play()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._finish(None)

    def _on_frame(self, frame) -> None:
        if self._player and frame.isValid() and frame.startTime() >= (self._position - 500) * 1000:
            self._finish(frame.toImage())

    def _finish(self, image: QImage | None) -> None:
        path = self._path
        if path is None:
            return
        self._path = None
        self._release()
        try:
            if image is None or image.isNull():
                self._failed.add(path)
                log.warning("Could not create a thumbnail: %s", path)
            else:
                small = image.scaled(SIZE, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                     Qt.TransformationMode.SmoothTransformation)
                x, y = (small.width() - SIZE.width()) // 2, (small.height() - SIZE.height()) // 2
                small.copy(x, y, SIZE.width(), SIZE.height()).save(str(self.file_for(path)), "PNG")
                self.ready.emit(path)
        finally:
            QTimer.singleShot(0, self, self._next)

    def _release(self) -> None:
        self._timeout.stop()
        player, self._player = self._player, None
        if player:
            player.setVideoOutput(None)
            player.stop()
            player.setSource(QUrl())
            player.deleteLater()
        if self._sink:
            self._sink.deleteLater()
            self._sink = None
