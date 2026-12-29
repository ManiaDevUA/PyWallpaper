"""Settings and the wallpaper library, stored as JSON."""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

log = logging.getLogger(__name__)

VIDEO_EXTENSIONS = (".mp4", ".webm", ".mkv", ".avi", ".mov")
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp", ".webp")
SUPPORTED_EXTENSIONS = (".gif",) + VIDEO_EXTENSIONS + IMAGE_EXTENSIONS
HISTORY_LIMIT = 40

DEFAULT_EXCLUSIONS = [
    "explorer.exe", "searchapp.exe", "searchhost.exe", "shellexperiencehost.exe",
    "startmenuexperiencehost.exe", "lockapp.exe", "textinputhost.exe",
    "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe", "browser.exe",
]


def data_dir() -> Path:
    override = os.environ.get("PYWALLPAPER_HOME")
    root = Path(override) if override else Path(os.environ.get("APPDATA", Path.home())) / "PyWallpaper"
    root.mkdir(parents=True, exist_ok=True)
    return root


def default_storage() -> Path:
    override = os.environ.get("PYWALLPAPER_HOME")
    if override:
        return Path(override) / "storage"
    from .winapi import videos_dir

    return videos_dir() / "PyWallpaper"


def prepare_storage(path: Path) -> bool:
    """Creates the folder if needed and checks that files can be written there."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=path):
            pass
        return True
    except OSError:
        log.exception("Data folder is not writable: %s", path)
        return False


def copy_storage(source: Path, target: Path) -> None:
    """Copies app data to a new folder without overwriting or deleting anything."""
    files = [source / "history.json", *(source / "thumbnails").glob("*.png")]
    for item in files:
        destination = target / item.relative_to(source)
        if item.is_file() and not destination.exists():
            try:
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, destination)
            except OSError:
                log.exception("Could not copy %s", item)


def is_supported(path: str) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS


def path_key(path: str) -> str:
    """The same file gets one key regardless of case and path form."""
    return os.path.normcase(os.path.abspath(path))


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.exception("Could not read %s", path)
        try:  # keep the damaged file so a new write does not destroy it
            path.replace(path.with_suffix(".broken.json"))
        except OSError:
            pass
        return {}


def write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        log.exception("Could not write %s", path)


@dataclass
class Settings:
    game_mode: bool = True
    auto_resume: bool = True
    pause_on_battery: bool = True
    quality: str = "auto"  # auto | low | medium | high
    fps_limit: int = 0  # 0 = unlimited
    scaling: str = "fill"  # fill | fit | stretch
    monitor: str = "primary"  # primary | secondary | all | device name
    software_decoding: bool = False
    language: str = "uk"
    pause_when_covered: bool = True
    low_quality_warning: bool = True
    hotkeys: bool = True
    rotate_minutes: int = 0  # 0 = wallpapers do not change by themselves
    video_volume: int = 0  # sound of video wallpapers, off by default
    storage_dir: str = ""  # empty = Videos\\PyWallpaper
    exclusions: list[str] = field(default_factory=lambda: list(DEFAULT_EXCLUSIONS))

    @classmethod
    def load(cls, path: Path) -> "Settings":
        data = read_json(path)
        settings = cls()
        for item in fields(cls):
            value = data.get(item.name)
            if value is not None and type(value) is type(getattr(settings, item.name)):
                setattr(settings, item.name, value)
        return settings

    def save(self, path: Path) -> None:
        write_json(path, asdict(self))


@dataclass
class Entry:
    path: str
    added: float = 0.0
    last_used: float = 0.0
    favorite: bool = False
    in_history: bool = True
    position: int = 0  # ms for video, frame number for GIF
    title: str = ""  # name chosen by the user; the file is not renamed

    @property
    def name(self) -> str:
        return self.title or Path(self.path).name


class Library:
    """History and favorites. One entry per file, so there are no duplicates."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.writable = True
        self.entries: dict[str, Entry] = {}
        self.current: str | None = None
        data = read_json(path)
        for raw in data.get("entries", []):
            try:
                entry = Entry(**{k: raw[k] for k in Entry.__dataclass_fields__ if k in raw})
                self.entries[path_key(entry.path)] = entry
            except (TypeError, KeyError):
                log.warning("Skipped a damaged history entry: %r", raw)
        self.current = data.get("current")
        self.stopped = bool(data.get("stopped", False))
        saved = data.get("assignments")
        self.assignments: dict[str, str] = dict(saved) if isinstance(saved, dict) else {}

    def save(self) -> None:
        if not self.writable:
            return
        write_json(self.path, {
            "current": self.current,
            "stopped": self.stopped,
            "assignments": self.assignments,
            "entries": [asdict(e) for e in self.entries.values()],
        })

    def get(self, path: str) -> Entry | None:
        return self.entries.get(path_key(path))

    def _ensure(self, path: str) -> Entry:
        key = path_key(path)
        if key not in self.entries:
            self.entries[key] = Entry(path=os.path.abspath(path), added=time.time())
        return self.entries[key]

    def mark_used(self, path: str, current: bool = True) -> None:
        entry = self._ensure(path)
        entry.last_used = time.time()
        entry.in_history = True
        if current:
            self.current = entry.path
        self.stopped = False
        self._trim()
        self.save()

    def rename(self, path: str, title: str) -> None:
        entry = self.get(path)
        if entry:
            entry.title = title.strip()[:120]
            self.save()

    def toggle_favorite(self, path: str) -> bool:
        entry = self._ensure(path)
        entry.favorite = not entry.favorite
        self._drop_if_orphan(entry)
        self.save()
        return entry.favorite

    def remove_from_history(self, path: str) -> None:
        entry = self.get(path)
        if entry:
            entry.in_history = False
            self._drop_if_orphan(entry)
            self.save()

    def set_position(self, path: str, position: int) -> None:
        entry = self.get(path)
        if entry:
            entry.position = max(0, int(position))

    def history(self) -> list[Entry]:
        items = [e for e in self.entries.values() if e.in_history]
        return sorted(items, key=lambda e: e.last_used, reverse=True)

    def favorites(self) -> list[Entry]:
        items = [e for e in self.entries.values() if e.favorite]
        return sorted(items, key=lambda e: e.added)

    def next_after(self, path: str | None) -> str | None:
        """Next file in the order of adding (stable across switches)."""
        items = sorted((e for e in self.entries.values() if e.in_history), key=lambda e: e.added)
        paths = [e.path for e in items if os.path.isfile(e.path)]
        if not paths:
            return None
        keys = [path_key(p) for p in paths]
        if path and path_key(path) in keys:
            index = keys.index(path_key(path))
            if len(paths) == 1:
                return None
            return paths[(index + 1) % len(paths)]
        return paths[0]

    def _drop_if_orphan(self, entry: Entry) -> None:
        if not entry.favorite and not entry.in_history:
            self.entries.pop(path_key(entry.path), None)

    def _trim(self) -> None:
        for entry in self.history()[HISTORY_LIMIT:]:
            entry.in_history = False
            self._drop_if_orphan(entry)
