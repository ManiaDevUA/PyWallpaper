"""The only link between the HTML page and the application."""

from __future__ import annotations

import json
import logging
import os

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog

from .. import winapi
from ..config import path_key
from ..controller import Controller
from ..i18n import STRINGS, language, tr
from ..music import AUDIO_EXTENSIONS

log = logging.getLogger(__name__)

TOGGLES = ("game_mode", "auto_resume", "pause_on_battery", "pause_when_covered", "low_quality_warning",
           "hotkeys")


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


class Bridge(QObject):
    state = Signal(str)   # full interface state as JSON
    toast = Signal(str)
    progress = Signal(int, int)  # music position and duration

    def __init__(self, controller: Controller, window) -> None:
        super().__init__(window)
        self.controller = controller
        self.window = window
        self.connected = False
        self._pending_toast = ""
        self._push_timer = QTimer(self)  # merges bursts of changes into one update
        self._push_timer.setSingleShot(True)
        self._push_timer.timeout.connect(self.push)
        controller.music.changed.connect(self.schedule)
        controller.tags.updated.connect(self.schedule)
        controller.music.progress.connect(self._on_progress)

    def _on_progress(self, position: int, duration: int) -> None:
        if self.connected:
            self.progress.emit(position, duration)

    def schedule(self, *_args) -> None:
        if self.connected:
            self._push_timer.start(30)

    def show_toast(self, message: str) -> None:
        if self.connected:
            self.toast.emit(message)
        else:
            self._pending_toast = message

    def disconnect_page(self) -> None:
        self.connected = False
        self._push_timer.stop()

    # ---- page -> application -------------------------------------------

    @Slot(str, str)
    def call(self, action: str, payload: str) -> None:
        try:
            value = json.loads(payload)
        except ValueError:
            log.warning("Bad payload for %s", action)
            return
        # Deferred: dialogs must not run inside the web channel callback.
        QTimer.singleShot(0, self, lambda: self.handle(action, value))

    def handle(self, action: str, value) -> None:
        c = self.controller
        simple = {"toggle_pause": c.toggle_pause, "restart": c.restart, "stop": c.stop, "next": c.next,
                  "add": self.window.choose_file}
        if action == "ready":
            self.connected = True
            self.push()
            if self._pending_toast:
                self.toast.emit(self._pending_toast)
                self._pending_toast = ""
            return
        if action in simple:
            simple[action]()
        elif action.startswith("music_"):
            self._music(action[6:], value)
        elif action == "rename":
            c.library.rename(*value)
        elif action == "apply":
            c.apply(value)
        elif action == "favorite":
            c.toggle_favorite(value)
        elif action == "favorite_current":
            path = c.engine.path or c.library.current
            if path:
                c.toggle_favorite(path)
        elif action == "remove":
            c.remove_from_history(value)
        elif action == "target":
            c.set_target(value)
        elif action == "set":
            self._set(*value)
        elif action == "storage_choose":
            folder = QFileDialog.getExistingDirectory(self.window, tr("storage"), str(c.storage_path))
            if folder:
                c.change_storage(os.path.normpath(folder))
        elif action == "storage_default":
            c.change_storage("")
        elif action == "storage_open":
            try:
                os.startfile(c.storage_path)
            except OSError:
                c.error.emit(tr("open_failed"))
        elif action == "exclusion_add":
            name = str(value).strip().lower()
            if name and not name.endswith(".exe"):
                name += ".exe"
            if name and name not in c.settings.exclusions:
                c.update_setting("exclusions", c.settings.exclusions + [name])
        elif action == "exclusion_remove":
            c.update_setting("exclusions", [n for n in c.settings.exclusions if n != value])
        else:
            log.warning("Unknown action from the page: %s", action)
        self.schedule()

    def _set(self, name: str, value) -> None:
        c = self.controller
        if name == "autostart":
            c.set_autostart(bool(value))
        elif name in TOGGLES:
            c.update_setting(name, bool(value))
        elif name in ("scaling", "monitor", "quality", "fps_limit", "language", "rotate_minutes", "video_volume"):
            c.update_setting(name, value)
            if name == "language":
                self.window.retranslate()

    def _music(self, action: str, value) -> None:
        c = self.controller
        music, library = c.music, c.music_library
        if action in ("add_files", "add_folder"):
            if action == "add_files":
                pattern = " ".join(f"*{ext}" for ext in AUDIO_EXTENSIONS)
                paths = QFileDialog.getOpenFileNames(self.window, tr("music_add_files"), "",
                                                     f"{tr('audio_filter')} ({pattern})")[0]
            else:
                folder = QFileDialog.getExistingDirectory(self.window, tr("music_add_folder"))
                paths = [folder] if folder else []
            library.add(paths)
            c.tags.start()
        elif action == "play":
            music.play(*value)
        elif action == "toggle":
            music.toggle()
        elif action == "step":
            music.step(int(value))
        elif action == "seek":
            music.seek(value)
        elif action == "volume":
            music.set_volume(value)
        elif action == "shuffle":
            library.shuffle = not library.shuffle
            library.save()
        elif action == "repeat":
            modes = ["off", "all", "one"]
            library.repeat = modes[(modes.index(library.repeat) + 1) % 3 if library.repeat in modes else 0]
            library.save()
        elif action == "like":
            library.toggle_liked(value)
        elif action == "remove":
            if music.current == value:
                music.stop()
            library.remove(value)
        elif action == "new_list":
            library.create_playlist(str(value))
        elif action == "delete_list":
            library.delete_playlist(value)
        elif action == "toggle_in_list":
            library.toggle_in_playlist(*value)

    def _music_state(self) -> dict:
        music, library = self.controller.music, self.controller.music_library
        url = lambda p: QUrl.fromLocalFile(p).toString() if p else ""
        return {
            "tracks": {key: {"title": t.title, "artist": t.artist, "duration": t.duration, "liked": t.liked,
                             "cover": url(t.cover)} for key, t in library.tracks.items()},
            "playlists": library.playlists, "current": music.current, "playing": music.playing,
            "position": music.position, "volume": library.volume, "shuffle": library.shuffle,
            "repeat": library.repeat,
        }

    # ---- application -> page -------------------------------------------

    def _thumb(self, path: str) -> str:
        image = self.controller.thumbnails.request(path)
        return QUrl.fromLocalFile(str(image)).toString() if image else ""

    def _items(self, entries, active: set[str]) -> list[dict]:
        return [{"path": e.path, "name": e.name, "fav": e.favorite, "active": path_key(e.path) in active,
                 "missing": not os.path.isfile(e.path), "thumb": self._thumb(e.path)} for e in entries]

    def snapshot(self) -> dict:
        c = self.controller
        engine, library, settings = c.engine, c.library, c.settings
        monitors = winapi.monitors()
        if engine.target and engine.target not in [m.name for m in monitors]:
            engine.target = ""
        path = engine.path or library.current
        entry = library.get(path) if path else None
        active = engine.paths()
        labels = monitor_labels(monitors)
        return {
            "lang": language(),
            "s": {key: tr(key) for key, (uk, _en) in STRINGS.items() if "{" not in uk},
            "status": self.window.status_text(),
            "playing": engine.state in ("playing", "loading"),
            "pauseLabel": self.window.pause_label(),
            "canPlay": self.window.can_play(),
            "canRestart": engine.current is not None,
            "canStop": engine.active,
            "hero": {"path": path or "", "name": entry.name if entry else "", "fav": bool(entry and entry.favorite),
                     "thumb": self._thumb(path) if path else ""},
            "history": self._items(library.history(), active),
            "favorites": self._items(library.favorites(), active),
            "targets": [("", tr("target_all"))] + labels,
            "target": engine.target,
            "settings": {name: getattr(settings, name) for name in
                         TOGGLES + ("scaling", "monitor", "quality", "fps_limit", "exclusions",
                                   "rotate_minutes", "video_volume")},
            "choices": {
                "scaling": [(v, tr(f"scaling_{v}")) for v in ("fill", "fit", "stretch")],
                "monitor": [("primary", tr("monitor_primary")), ("secondary", tr("monitor_secondary")),
                            ("all", tr("monitor_all"))] + labels,
                "quality": [(v, tr(f"quality_{v}")) for v in ("auto", "low", "medium", "high")],
                "fps_limit": [(0, tr("unlimited"))] + [(v, str(v)) for v in (60, 30, 24, 15)],
                "rotate_minutes": [(0, tr("off"))] + [(v, tr("minutes", count=v)) for v in (10, 30, 60)],
                "video_volume": [(0, tr("off")), (25, "25%"), (50, "50%"), (100, "100%")],
            },
            "autostart": winapi.autostart_enabled(),
            "music": self._music_state(),
            "storage": str(c.storage_path),
        }

    def push(self) -> None:
        if self.connected:
            self.state.emit(json.dumps(self.snapshot(), ensure_ascii=False))
