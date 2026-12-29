"""Offline music: a library of local files, playlists and a player."""

from __future__ import annotations

import hashlib
import logging
import os
import random
from dataclasses import asdict, dataclass
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer

from .config import path_key, read_json, write_json

log = logging.getLogger(__name__)

AUDIO_EXTENSIONS = (".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus", ".wma")


@dataclass
class Track:
    path: str
    title: str = ""
    artist: str = ""
    duration: int = 0  # ms
    liked: bool = False
    cover: str = ""
    scanned: bool = False


class MusicLibrary:
    """Tracks and playlists. Removing a track never deletes the file itself."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.writable = True
        self.tracks: dict[str, Track] = {}
        data = read_json(path)
        for raw in data.get("tracks", []):
            try:
                track = Track(**{k: raw[k] for k in Track.__dataclass_fields__ if k in raw})
                self.tracks[path_key(track.path)] = track
            except (TypeError, KeyError):
                log.warning("Skipped a damaged track entry: %r", raw)
        self.playlists: dict[str, list[str]] = {
            str(name): [k for k in keys if k in self.tracks]
            for name, keys in data.get("playlists", {}).items()}
        self.last: str = data.get("last", "")
        self.volume: int = int(data.get("volume", 70))
        self.shuffle: bool = bool(data.get("shuffle", False))
        self.repeat: str = data.get("repeat", "all")  # off | all | one

    def save(self) -> None:
        if self.writable:
            write_json(self.path, {
                "tracks": [asdict(t) for t in self.tracks.values()], "playlists": self.playlists,
                "last": self.last, "volume": self.volume, "shuffle": self.shuffle, "repeat": self.repeat})

    def add(self, paths: list[str]) -> int:
        """Adds audio files and, for folders, everything inside them."""
        added = 0
        for item in paths:
            if os.path.isdir(item):
                files = [os.path.join(root, f) for root, _dirs, names in os.walk(item) for f in sorted(names)]
            else:
                files = [item]
            for file in files:
                key = path_key(file)
                if file.lower().endswith(AUDIO_EXTENSIONS) and key not in self.tracks and os.path.isfile(file):
                    self.tracks[key] = Track(os.path.abspath(file), title=Path(file).stem)
                    added += 1
        if added:
            self.save()
        return added

    def remove(self, key: str) -> None:
        self.tracks.pop(key, None)
        for keys in self.playlists.values():
            while key in keys:
                keys.remove(key)
        self.save()

    def listing(self, source: str) -> list[str]:
        """Keys of "all", "liked" or a playlist ("list:<name>")."""
        if source == "liked":
            return [k for k, t in self.tracks.items() if t.liked]
        if source.startswith("list:"):
            return list(self.playlists.get(source[5:], []))
        return list(self.tracks)

    def create_playlist(self, name: str) -> None:
        name = name.strip()[:60]
        if name and name not in self.playlists:
            self.playlists[name] = []
            self.save()

    def delete_playlist(self, name: str) -> None:
        if self.playlists.pop(name, None) is not None:
            self.save()

    def toggle_in_playlist(self, name: str, key: str) -> None:
        keys = self.playlists.get(name)
        if keys is not None and key in self.tracks:
            keys.remove(key) if key in keys else keys.append(key)
            self.save()

    def toggle_liked(self, key: str) -> None:
        if key in self.tracks:
            self.tracks[key].liked = not self.tracks[key].liked
            self.save()


class TagScanner(QObject):
    """Reads title, artist, duration and cover art, one file at a time."""

    updated = Signal()

    def __init__(self, library: MusicLibrary, covers: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.library = library
        self.covers = covers
        self._player: QMediaPlayer | None = None
        self._key = ""
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self._finish)

    def start(self) -> None:
        if self._player:
            return
        self._key = next((k for k, t in self.library.tracks.items() if not t.scanned), "")
        if not self._key:
            return
        self._player = QMediaPlayer(self)
        self._player.mediaStatusChanged.connect(self._status)
        self._player.errorOccurred.connect(lambda *_: self._finish())
        self._timeout.start(5000)
        self._player.setSource(QUrl.fromLocalFile(self.library.tracks[self._key].path))

    def _status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            self._finish()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._finish()

    def _finish(self) -> None:
        player, self._player = self._player, None
        if not player:
            return
        self._timeout.stop()
        track = self.library.tracks.get(self._key)
        if track:
            data = player.metaData()
            track.scanned = True
            track.title = data.stringValue(QMediaMetaData.Key.Title) or track.title
            track.artist = (data.stringValue(QMediaMetaData.Key.ContributingArtist)
                            or data.stringValue(QMediaMetaData.Key.AlbumArtist))
            track.duration = player.duration()
            track.cover = self._save_cover(data, self._key)
        player.stop()
        player.setSource(QUrl())
        player.deleteLater()
        self.updated.emit()
        QTimer.singleShot(0, self, self.start)

    def _save_cover(self, data: QMediaMetaData, key: str) -> str:
        for field in (QMediaMetaData.Key.ThumbnailImage, QMediaMetaData.Key.CoverArtImage):
            image = data.value(field)
            if image is not None and not image.isNull():
                target = self.covers / f"{hashlib.sha1(key.encode()).hexdigest()}.png"
                try:
                    self.covers.mkdir(parents=True, exist_ok=True)
                except OSError:
                    return ""
                image.scaled(160, 160, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation).save(str(target), "PNG")
                return str(target)
        return ""


class MusicPlayer(QObject):
    changed = Signal()
    progress = Signal(int, int)  # position, duration
    failed = Signal(str)  # path

    def __init__(self, library: MusicLibrary, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.library = library
        self.current = library.last if library.last in library.tracks else ""
        self.queue: list[str] = []
        self._player: QMediaPlayer | None = None
        self._output: QAudioOutput | None = None
        self._errors = 0

    def _ensure(self) -> QMediaPlayer:
        if not self._player:
            self._player = QMediaPlayer(self)
            self._output = QAudioOutput(self)
            self._player.setAudioOutput(self._output)
            self._output.setVolume(self.library.volume / 100)
            self._player.positionChanged.connect(lambda p: self.progress.emit(p, self._player.duration()))
            self._player.playbackStateChanged.connect(lambda _: self.changed.emit())
            self._player.mediaStatusChanged.connect(self._status)
            self._player.errorOccurred.connect(self._error)
        return self._player

    @property
    def playing(self) -> bool:
        return bool(self._player) and self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    @property
    def position(self) -> int:
        return self._player.position() if self._player else 0

    def play(self, key: str, source: str | None = None) -> None:
        track = self.library.tracks.get(key)
        if not track:
            return
        if source is not None:
            self.queue = self.library.listing(source)
        if not os.path.isfile(track.path):
            self.failed.emit(track.path)
            return
        self.current = self.library.last = key
        player = self._ensure()
        player.setSource(QUrl.fromLocalFile(track.path))
        player.play()
        self.library.save()
        self.changed.emit()

    def toggle(self) -> None:
        if self.playing:
            self._player.pause()
        elif self._player and self._player.source().isValid():
            self._player.play()
        else:
            keys = self.queue or list(self.library.tracks)
            if keys:
                self.play(self.current if self.current in keys else keys[0], None if self.queue else "all")

    def step(self, direction: int, automatic: bool = False) -> None:
        keys = [k for k in (self.queue or list(self.library.tracks)) if k in self.library.tracks]
        if not keys:
            return
        if automatic and self.library.repeat == "one" and self.current in keys:
            self.play(self.current)
            return
        if self.library.shuffle and len(keys) > 1:
            self.play(random.choice([k for k in keys if k != self.current]))
            return
        index = keys.index(self.current) + direction if self.current in keys else 0
        if automatic and self.library.repeat == "off" and index >= len(keys):
            self.stop()
            return
        self.play(keys[index % len(keys)])

    def stop(self) -> None:
        if self._player:
            self._player.stop()
            self._player.setSource(QUrl())
        self.changed.emit()

    def seek(self, position: int) -> None:
        if self._player:
            self._player.setPosition(max(0, int(position)))

    def set_volume(self, value: int) -> None:
        self.library.volume = max(0, min(100, int(value)))
        if self._output:
            self._output.setVolume(self.library.volume / 100)
        self.library.save()

    def _status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            QTimer.singleShot(0, self, lambda: self.step(1, automatic=True))
        elif status == QMediaPlayer.MediaStatus.LoadedMedia:
            self._errors = 0

    def _error(self, *_args) -> None:
        track = self.library.tracks.get(self.current)
        log.error("Cannot play %s: %s", track.path if track else "?", self._player.errorString())
        self.failed.emit(track.path if track else "")
        self._errors += 1
        if self._errors < 3:  # skip a broken file, but never loop over a broken library
            QTimer.singleShot(0, self, lambda: self.step(1, automatic=True))
