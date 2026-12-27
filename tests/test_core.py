"""Logic tests without a GUI. Run: python -m unittest discover -s tests"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pywallpaper import i18n
from pywallpaper.config import HISTORY_LIMIT, Library, Settings
from pywallpaper.monitor import GameDetector
from pywallpaper.stage import selected_monitors
from pywallpaper.winapi import Monitor, WindowInfo


def window(process="game.exe", covers=True, hwnd=10, pid=2, cls="UnityWndClass", monitor="M1"):
    return WindowInfo(hwnd, pid, cls, process, monitor, covers)


class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.library = Library(self.root / "history.json")

    def tearDown(self):
        self.tmp.cleanup()

    def media(self, name):
        path = self.root / name
        path.write_bytes(b"x")
        return str(path)

    def test_no_duplicates_and_persistence(self):
        a = self.media("a.mp4")
        self.library.mark_used(a)
        self.library.mark_used(a.upper())
        self.library.set_position(a, 1234)
        self.library.toggle_favorite(a)
        self.library.save()
        loaded = Library(self.root / "history.json")
        self.assertEqual(len(loaded.history()), 1)
        self.assertEqual(loaded.get(a).position, 1234)
        self.assertEqual(len(loaded.favorites()), 1)

    def test_favorite_survives_history_removal(self):
        a = self.media("a.gif")
        self.library.mark_used(a)
        self.library.toggle_favorite(a)
        self.library.remove_from_history(a)
        self.assertEqual((len(self.library.history()), len(self.library.favorites())), (0, 1))
        self.library.toggle_favorite(a)
        self.assertEqual(self.library.entries, {})

    def test_next_cycles_in_stable_order(self):
        paths = [self.media(f"{i}.mp4") for i in range(3)]
        for path in paths:
            self.library.mark_used(path)
        current, seen = paths[0], []
        for _ in range(3):
            current = self.library.next_after(current)
            self.library.mark_used(current)
            seen.append(current)
        self.assertEqual(seen, [paths[1], paths[2], paths[0]])

    def test_history_limit(self):
        for i in range(HISTORY_LIMIT + 5):
            self.library.mark_used(self.media(f"{i}.mp4"))
        self.assertEqual(len(self.library.history()), HISTORY_LIMIT)

    def test_broken_json_is_kept_aside(self):
        (self.root / "bad.json").write_text("{oops", encoding="utf-8")
        with self.assertLogs("pywallpaper.config", "ERROR"):
            self.assertEqual(Library(self.root / "bad.json").history(), [])
        self.assertTrue((self.root / "bad.broken.json").exists())

    def test_settings_ignore_wrong_types(self):
        path = self.root / "settings.json"
        path.write_text('{"fps_limit": "many", "quality": "low"}', encoding="utf-8")
        settings = Settings.load(path)
        self.assertEqual((settings.fps_limit, settings.quality), (0, "low"))


class GameDetectorTest(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.detector = GameDetector(own_pid=1, clock=lambda: self.now)
        self.exclusions = {"chrome.exe", "explorer.exe"}

    def poll(self, info, **kwargs):
        self.now += 1
        return self.detector.update(info, self.exclusions, **kwargs)

    def test_needs_two_samples(self):
        self.assertFalse(self.poll(window()))
        self.assertTrue(self.poll(window()))

    def test_ignored_windows(self):
        for info in (window("chrome.exe"), window(cls="Progman"), window(covers=False), window(pid=1), None):
            self.assertFalse(self.poll(info))
            self.assertFalse(self.poll(info))

    def test_short_focus_loss_keeps_pause(self):
        self.poll(window()), self.poll(window())
        other = window("notepad.exe", covers=False, hwnd=20)
        for _ in range(4):
            self.assertTrue(self.poll(other))
        self.assertTrue(self.poll(window()))
        for _ in range(5):
            self.assertTrue(self.poll(other))
        self.assertFalse(self.poll(other))

    def test_game_on_other_monitor_stays_paused(self):
        self.poll(window()), self.poll(window())
        other = window("notepad.exe", covers=False, hwnd=20, monitor="M2")
        for _ in range(20):
            self.assertTrue(self.poll(other, tracked=window()))


class MonitorAndLanguageTest(unittest.TestCase):
    MONITORS = [Monitor("A", (0, 0, 1920, 1080), True), Monitor("B", (1920, 0, 2720, 600), False)]

    def names(self, selection, available=None):
        return [m.name for m in selected_monitors(selection, self.MONITORS if available is None else available)]

    def test_selection_and_fallback(self):
        self.assertEqual(self.names("primary"), ["A"])
        self.assertEqual(self.names("secondary"), ["B"])
        self.assertEqual(self.names("all"), ["A", "B"])
        self.assertEqual(self.names("B"), ["B"])
        self.assertEqual(self.names("B", self.MONITORS[:1]), ["A"])
        self.assertEqual(self.names("secondary", self.MONITORS[:1]), ["A"])

    def test_every_string_is_translated(self):
        russian_only = set("ыэъёЫЭЪЁ")
        for key, (uk, en) in i18n.STRINGS.items():
            self.assertTrue(uk and en, key)
            self.assertFalse(russian_only & set(uk), key)
            self.assertFalse(any("\u0400" <= c <= "\u04ff" for c in en), key)

    def test_ukrainian_is_default(self):
        self.assertEqual(Settings().language, "uk")


if __name__ == "__main__":
    unittest.main()
