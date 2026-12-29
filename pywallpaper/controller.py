"""Connects playback, library, settings and the system monitor."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from . import winapi
from .config import (Library, Settings, copy_storage, data_dir, default_storage, is_supported,
                     prepare_storage)
from .i18n import set_language, tr
from .monitor import SystemMonitor
from .music import MusicLibrary, MusicPlayer, TagScanner
from .stage import Stage
from .thumbnails import Thumbnailer

log = logging.getLogger(__name__)


class Controller(QObject):
    changed = Signal()
    library_changed = Signal()
    error = Signal(str)
    hotkeys_changed = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        root = data_dir()
        self.settings_path = root / "settings.json"
        self.settings = Settings.load(self.settings_path)
        set_language(self.settings.language)
        self.storage_error = ""
        storage = self.storage_path
        if not prepare_storage(storage):
            self.storage_error = str(storage)
        elif not self.settings.storage_dir:
            copy_storage(root, storage)  # data of the previous version
        self.library = Library(storage / "history.json")
        self.library.writable = not self.storage_error
        self.engine = Stage(self.settings, self.library, self)
        self.monitor = SystemMonitor(self.settings, self)
        self.thumbnails = Thumbnailer(storage / "thumbnails", self)
        self.game_process = ""
        self.music_library = MusicLibrary(storage / "music.json")
        self.music_library.writable = not self.storage_error
        self.music = MusicPlayer(self.music_library, self)
        self.tags = TagScanner(self.music_library, storage / "covers", self)
        self.music.failed.connect(
            lambda path: self.error.emit(f"{os.path.basename(path)}: {tr('err_track')}"))
        self.music.changed.connect(self._update_sound)
        self.engine.changed.connect(self._update_sound)
        self._covered = False
        self.monitor.covered_changed.connect(self._on_covered)
        self._rotation = QTimer(self)
        self._rotation.timeout.connect(self._rotate)

        self.engine.changed.connect(self.changed)
        self.engine.applied.connect(self._on_applied)
        self.engine.failed.connect(self._on_failed)
        self.monitor.game_changed.connect(self._on_game)
        self.monitor.battery_changed.connect(self._on_battery)

        self._autosave = QTimer(self)
        self._autosave.setInterval(60_000)
        self._autosave.timeout.connect(self.save_position)

    def start(self) -> None:
        self.monitor.start()
        self._autosave.start()
        self._apply_rotation()
        self.tags.start()
        if not self.library.stopped:
            self.engine.restore()

    def shutdown(self) -> None:
        self.monitor.stop()
        self._autosave.stop()
        self.save_position()
        self.thumbnails.shutdown()
        self._rotation.stop()
        self.music_library.save()
        self.music.stop()
        self.engine.shutdown()

    # ---- commands ------------------------------------------------------

    def apply(self, path: str) -> None:
        if not is_supported(path):
            self.error.emit(tr("unsupported"))
            return
        entry = self.library.get(path)
        self.library.stopped = False
        self.engine.load(path, entry.position if entry else 0)

    def next(self) -> None:
        current = self.engine.pending.path if self.engine.pending else self.engine.path
        path = self.library.next_after(current or self.library.current)
        if path:
            self.apply(path)

    def play(self) -> None:
        """Play/Resume: after Stop, starts the saved wallpapers again."""
        if self.engine.active:
            self.engine.resume()
        else:
            self.library.stopped = False
            self.engine.restore()

    def toggle_pause(self) -> None:
        if not self.engine.active or self.engine.focused().reasons:
            self.play()
        else:
            self.engine.pause()
            self.save_position()

    def stop(self) -> None:
        self.engine.stop()
        self.library.stopped = True  # stays stopped after a restart
        self.library.save()

    def restart(self) -> None:
        self.engine.restart()

    def set_target(self, device: str) -> None:
        self.engine.target = device
        self.changed.emit()

    def toggle_favorite(self, path: str) -> None:
        self.library.toggle_favorite(path)
        self.library_changed.emit()

    def remove_from_history(self, path: str) -> None:
        self.library.remove_from_history(path)
        self.library_changed.emit()

    def save_position(self) -> None:
        self.engine.save_positions()
        self.library.save()

    # ---- storage -------------------------------------------------------

    @property
    def storage_path(self):
        return Path(self.settings.storage_dir) if self.settings.storage_dir else default_storage()

    def change_storage(self, folder: str) -> bool:
        """Switches the data folder ("" = default). Nothing is deleted or overwritten."""
        target = Path(folder) if folder else default_storage()
        if not prepare_storage(target):
            self.error.emit(tr("storage_unavailable", path=str(target)))
            return False
        self.save_position()
        old_folder, old = self.library.path.parent, self.library
        if target.resolve() != old_folder.resolve():
            copy_storage(old_folder, target)
        new = Library(target / "history.json")
        if not new.entries and old.entries:  # unavailable old folder: keep what is in memory
            new.entries, new.current, new.assignments = old.entries, old.current, old.assignments
        self.library = self.engine.library = new
        self.thumbnails.set_cache(target / "thumbnails")
        self.music_library.path = target / "music.json"
        self.music_library.writable = True
        self.music_library.save()
        self.tags.covers = target / "covers"
        self.settings.storage_dir = folder
        self.settings.save(self.settings_path)
        self.storage_error = ""
        new.save()
        self.library_changed.emit()
        return True

    # ---- settings ------------------------------------------------------

    def update_setting(self, name: str, value) -> None:
        if getattr(self.settings, name) == value:
            return
        setattr(self.settings, name, value)
        self.settings.save(self.settings_path)
        if name == "language":
            set_language(value)
        elif name in ("quality", "fps_limit", "scaling"):
            self.engine.apply_settings()
        elif name == "monitor":
            self.engine.select_monitor()
        elif name == "pause_on_battery":
            self._on_battery(self.monitor.battery)
        elif name == "game_mode":
            self.monitor.poll()
        elif name == "hotkeys":
            self.hotkeys_changed.emit(value)
        elif name == "rotate_minutes":
            self._apply_rotation()
        elif name == "video_volume":
            self._update_sound()
        elif name == "pause_when_covered":
            self.monitor.poll()
        elif name == "auto_resume" and value:
            self.changed.emit()

    def set_autostart(self, enabled: bool) -> None:
        try:
            winapi.set_autostart(enabled)
        except OSError:
            log.exception("Could not change autostart")
            self.error.emit(tr("autostart_failed"))

    # ---- events --------------------------------------------------------

    def _on_applied(self, path: str) -> None:
        self.library_changed.emit()
        self._update_sound()
        self._warn_low_quality(path)

    def _warn_low_quality(self, path: str) -> None:
        if not self.settings.low_quality_warning:
            return
        for engine in self.engine.engines.values():
            source = engine.current
            if source and engine.path == path and source.size.isValid() and engine.surfaces:
                left, top, right, bottom = engine.surfaces[0].monitor_rect
                width, height = source.size.width(), source.size.height()
                if max((right - left) / width, (bottom - top) / height) > 1.6:
                    self.error.emit(tr("low_quality", width=width, height=height,
                                       screen_width=right - left, screen_height=bottom - top))
                return

    def _update_sound(self) -> None:
        """Only the wallpaper shown in the interface may be heard, and never over the music."""
        audible = self.engine.focused()
        for engine in self.engine.engines.values():
            source = engine.current
            if source is not None and hasattr(source, "set_volume"):
                source.set_volume(self.settings.video_volume
                                  if engine is audible and not self.music.playing else 0)

    def _on_covered(self, covered: set) -> None:
        rects = {s.monitor_rect for e in self.engine.engines.values() for s in e.surfaces}
        names = {m.name for m in winapi.monitors() if m.rect in rects}
        hidden = bool(names) and names <= covered
        if hidden != self._covered:
            self._covered = hidden
            self.engine.set_reason("covered", hidden)

    def _apply_rotation(self) -> None:
        if self.settings.rotate_minutes > 0:
            self._rotation.start(self.settings.rotate_minutes * 60_000)
        else:
            self._rotation.stop()

    def _rotate(self) -> None:
        """Next favorite (or history entry) while the wallpaper is really on screen."""
        if self.engine.state != "playing":
            return
        entries = self.library.favorites()
        if len(entries) < 2:
            entries = self.library.history()[::-1]
        paths = [e.path for e in entries if os.path.isfile(e.path)]
        if len(paths) > 1:
            current = self.engine.path
            index = paths.index(current) + 1 if current in paths else 0
            self.apply(paths[index % len(paths)])

    def _on_failed(self, path: str, message: str) -> None:
        self.error.emit(f"{os.path.basename(path)}: {tr(message)}")

    def _on_game(self, active: bool, process: str) -> None:
        self.game_process = process
        self.thumbnails.set_suspended(active)
        if active:
            self.save_position()
            self.engine.set_reason("game", True)
        else:
            if not self.settings.auto_resume and "game" in self.engine.reasons:
                self.engine.set_reason("user", True)
            self.engine.set_reason("game", False)

    def _on_battery(self, battery: bool) -> None:
        self.engine.on_battery = battery
        self.engine.set_reason("battery", battery and self.settings.pause_on_battery)
        self.engine.apply_settings()
