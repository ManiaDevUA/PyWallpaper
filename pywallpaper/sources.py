"""Frame sources: video (QMediaPlayer) and GIF (QMovie).

A source is prepared off screen and reports ready(); only then does the engine
attach it to the screen, so switching wallpapers never shows black frames.
"""

from __future__ import annotations

import logging
import os
import time

from PySide6.QtCore import QObject, QSize, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QImageReader, QMovie
from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer, QVideoFrame, QVideoSink

from .config import IMAGE_EXTENSIONS

log = logging.getLogger(__name__)

LOAD_TIMEOUT_MS = 15000
GIF_CACHE_BYTES = 128 * 1024 * 1024


class FrameLimiter:
    def __init__(self) -> None:
        self.fps = 0
        self._next = 0.0

    def allow(self) -> bool:
        if not self.fps:
            return True
        now = time.monotonic()
        step = 1.0 / self.fps
        if now < self._next - step * 0.25:
            return False
        self._next = max(self._next + step, now)
        return True


class Source(QObject):
    ready = Signal()
    failed = Signal(str)

    def __init__(self, path: str, position: int, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.path = path
        self.start_position = max(0, position)
        self.limiter = FrameLimiter()
        self.target: QVideoSink | None = None
        self.is_ready = False
        self.size = QSize()  # size of the media in pixels
        self._done = False
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(lambda: self._fail("err_timeout"))

    def _succeed(self) -> None:
        if not self._done:
            self._done = self.is_ready = True
            self._timeout.stop()
            QTimer.singleShot(0, self, self.ready.emit)

    def _fail(self, message: str) -> None:
        self._timeout.stop()
        self._done = True
        QTimer.singleShot(0, self, lambda: self.failed.emit(message))


class VideoSource(Source):
    def __init__(self, path: str, position: int, parent: QObject | None = None) -> None:
        super().__init__(path, position, parent)
        self.player: QMediaPlayer | None = None
        self.staging: QVideoSink | None = None
        self.first_frame: QVideoFrame | None = None
        self.source_fps = 0.0
        self.direct = False
        self.audio: QAudioOutput | None = None
        self._started = False
        self._frames_seen = 0

    def prepare(self) -> None:
        self.player = QMediaPlayer(self)  # no audio output: sound is not decoded
        self.staging = QVideoSink(self)
        self.player.setVideoOutput(self.staging)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.errorOccurred.connect(self._on_error)
        self.staging.videoFrameChanged.connect(self._on_frame)
        self._timeout.start(LOAD_TIMEOUT_MS)
        self.player.setSource(QUrl.fromLocalFile(self.path))

    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if not self.player:
            return
        if status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._on_error(None, "")
        elif status == QMediaPlayer.MediaStatus.LoadedMedia and not self._started:
            self._started = True
            if not self.player.hasVideo():
                self._fail("err_no_video")
                return
            self.source_fps = float(self.player.metaData().value(QMediaMetaData.Key.VideoFrameRate) or 0)
            if self.start_position >= self.player.duration() - 500:
                self.start_position = 0
            if self.start_position:
                self.player.setPosition(self.start_position)
            self.player.play()

    def _on_error(self, _error, text: str) -> None:
        if not self.player:
            return
        log.error("Decoding error %s: %s", self.path, text or self.player.errorString())
        if not self._done:
            self._fail("err_decode")
        elif self.is_ready:
            self.failed.emit("err_playback")

    def _on_frame(self, frame: QVideoFrame) -> None:
        if not frame.isValid():
            return
        if not self._done:
            self._frames_seen += 1
            # After seeking an old frame may arrive first; wait for one near the target.
            early = self.start_position and 0 <= frame.startTime() < (self.start_position - 500) * 1000
            if early and self._frames_seen < 90:
                return
            self.first_frame = QVideoFrame(frame)
            self.size = frame.size()
            self._succeed()
        elif self.target is not None and not self.direct and self.limiter.allow():
            self.target.setVideoFrame(frame)

    def activate(self, sink: QVideoSink, output: QObject, fps_cap: int) -> None:
        """Attaches the player to the screen; calling again changes mode without reloading.

        Direct output keeps frames in GPU textures. Forwarding through an intermediate
        sink is used only when frames must be dropped for the FPS limit.
        """
        if not self.player:
            return
        self.target = sink
        self.limiter.fps = fps_cap
        direct = not fps_cap or (0 < self.source_fps <= fps_cap * 1.05)
        if direct:
            self.direct = True
            self.player.setVideoOutput(output)
        else:
            self.direct = False
            self.player.setVideoOutput(self.staging)
        if self.first_frame is not None:
            sink.setVideoFrame(self.first_frame)
            self.first_frame = None  # do not keep an extra decoder texture

    def play(self) -> None:
        if self.player:
            self.player.play()

    def pause(self) -> None:
        if self.player:
            self.player.pause()

    def set_volume(self, volume: int) -> None:
        """Sound is decoded only while the volume is above zero."""
        if not self.player:
            return
        if volume <= 0:
            if self.audio:
                self.player.setAudioOutput(None)
                self.audio.deleteLater()
                self.audio = None
            return
        if not self.audio:
            self.audio = QAudioOutput(self)
            self.player.setAudioOutput(self.audio)
        self.audio.setVolume(volume / 100)

    def restart(self) -> None:
        if self.player:
            self.player.setPosition(0)

    def position(self) -> int:
        return self.player.position() if self.player else self.start_position

    def release(self) -> None:
        self._done = True
        self._timeout.stop()
        self.target = None
        self.first_frame = None
        player, self.player = self.player, None
        if player:
            player.setVideoOutput(None)
            player.stop()
            player.setSource(QUrl())
            player.deleteLater()
        self.deleteLater()


class GifSource(Source):
    def __init__(self, path: str, position: int, parent: QObject | None = None,
                 max_size: QSize | None = None) -> None:
        super().__init__(path, position, parent)
        self.max_size = max_size
        self.movie: QMovie | None = None

    def prepare(self) -> None:
        reader = QImageReader(self.path)
        size, count = reader.size(), reader.imageCount()
        movie = QMovie(self.path, parent=self)
        if not reader.canRead() or not size.isValid() or not movie.isValid():
            self._fail("err_gif")
            return
        target = size
        if self.max_size and (size.width() > self.max_size.width() or size.height() > self.max_size.height()):
            target = size.scaled(self.max_size, _keep_aspect())
            movie.setScaledSize(target)
        # Small GIFs are cached to avoid re-decoding; large ones are streamed.
        fits = 0 < count and count * target.width() * target.height() * 4 <= GIF_CACHE_BYTES
        movie.setCacheMode(QMovie.CacheMode.CacheAll if fits else QMovie.CacheMode.CacheNone)
        if not movie.jumpToFrame(0) or movie.currentImage().isNull():
            self._fail("err_gif")
            return
        if 0 < self.start_position < count:
            while movie.currentFrameNumber() < self.start_position:
                if not movie.jumpToNextFrame():
                    break
        self.movie = movie
        self.size = size
        self._succeed()

    def activate(self, sink: QVideoSink, _output: QObject, fps_cap: int) -> None:
        if not self.movie:
            return
        first = self.target is None
        self.target = sink
        self.limiter.fps = fps_cap
        self._push(self.movie.currentImage(), force=True)
        if first:
            self.movie.frameChanged.connect(self._on_frame)
            self.movie.finished.connect(self.movie.start)  # GIFs with a finite loop count
            self.movie.start()

    def _on_frame(self, _number: int) -> None:
        if self.movie:
            self._push(self.movie.currentImage())

    def _push(self, image: QImage, force: bool = False) -> None:
        if self.target is not None and not image.isNull() and (force or self.limiter.allow()):
            self.target.setVideoFrame(QVideoFrame(image))

    def play(self) -> None:
        if self.movie:
            if self.movie.state() == QMovie.MovieState.NotRunning:
                self.movie.start()
            else:
                self.movie.setPaused(False)

    def pause(self) -> None:
        if self.movie:
            self.movie.setPaused(True)

    def restart(self) -> None:
        if self.movie:
            running = self.movie.state() == QMovie.MovieState.Running
            self.movie.stop()
            self.movie.jumpToFrame(0)
            self.movie.start()
            self._push(self.movie.currentImage(), force=True)
            if not running:
                self.movie.setPaused(True)

    def position(self) -> int:
        return max(0, self.movie.currentFrameNumber()) if self.movie else self.start_position

    def release(self) -> None:
        self._done = True
        self._timeout.stop()
        self.target = None
        movie, self.movie = self.movie, None
        if movie:
            movie.stop()
            movie.deleteLater()
        self.deleteLater()


class ImageSource(Source):
    """A still picture: one frame, no timers."""

    def __init__(self, path: str, position: int, parent: QObject | None = None,
                 max_size: QSize | None = None) -> None:
        super().__init__(path, 0, parent)
        self.max_size = max_size
        self.image = QImage()

    def prepare(self) -> None:
        reader = QImageReader(self.path)
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            self._fail("err_image")
            return
        self.size = image.size()
        if self.max_size:  # keep enough pixels to cover the screen, not more
            scale = max(self.max_size.width() / image.width(), self.max_size.height() / image.height())
            if scale < 1:
                from PySide6.QtCore import Qt
                image = image.scaled(round(image.width() * scale), round(image.height() * scale),
                                     Qt.AspectRatioMode.IgnoreAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
        self.image = image
        self._succeed()

    def activate(self, sink: QVideoSink, _output: QObject, _fps_cap: int) -> None:
        self.target = sink
        sink.setVideoFrame(QVideoFrame(self.image))

    def play(self) -> None:
        pass

    def pause(self) -> None:
        pass

    def restart(self) -> None:
        pass

    def position(self) -> int:
        return 0

    def release(self) -> None:
        self._done = True
        self._timeout.stop()
        self.target = None
        self.image = QImage()
        self.deleteLater()


def _keep_aspect():
    from PySide6.QtCore import Qt
    return Qt.AspectRatioMode.KeepAspectRatio


def create_source(path: str, position: int, parent: QObject, gif_max_size: QSize | None) -> Source:
    if os.path.splitext(path)[1].lower() == ".gif":
        return GifSource(path, position, parent, gif_max_size)
    if path.lower().endswith(IMAGE_EXTENSIONS):
        return ImageSource(path, position, parent, gif_max_size)
    return VideoSource(path, position, parent)
