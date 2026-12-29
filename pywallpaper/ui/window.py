"""Main window (an HTML page in QtWebEngine) and the tray icon."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QCloseEvent, QColor, QDragEnterEvent, QDropEvent
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMenu, QSystemTrayIcon

from .. import winapi
from ..config import SUPPORTED_EXTENSIONS, is_supported
from ..controller import Controller
from ..i18n import install_qt_translator, tr
from .bridge import Bridge
from .theme import app_icon

log = logging.getLogger(__name__)

PAGE = QUrl.fromLocalFile(str(Path(__file__).with_name("web") / "index.html"))


class Page(QWebEnginePage):
    """Shows only the bundled page: no navigation elsewhere."""

    def acceptNavigationRequest(self, url: QUrl, _kind, _main_frame: bool) -> bool:
        return url == PAGE

    def javaScriptConsoleMessage(self, level, message: str, line: int, _source: str) -> None:
        log.warning("Page line %s: %s", line, message)


class View(QWebEngineView):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__(window)
        self.window_ = window
        page = Page(self)
        page.setBackgroundColor(QColor("#0b0c14"))  # no white flash while loading
        channel = QWebChannel(page)
        channel.registerObject("bridge", window.bridge)
        page.setWebChannel(channel)
        self.setPage(page)
        self.setContextMenuPolicy(self.contextMenuPolicy().NoContextMenu)
        self.setAcceptDrops(True)
        self.load(PAGE)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        self.window_.dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        self.window_.dropEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, controller: Controller) -> None:
        super().__init__()
        self.controller = controller
        self.view: View | None = None
        self.bridge = Bridge(controller, self)
        self.setWindowTitle("PyWallpaper")
        self.setWindowIcon(app_icon())
        screen = QApplication.primaryScreen().availableGeometry()  # always open on the primary monitor
        self.setMinimumSize(760, 560)
        self.resize(min(1040, screen.width() - 40), min(760, screen.height() - 40))
        self.move(screen.x() + (screen.width() - self.width()) // 2, screen.y())
        self.setAcceptDrops(True)
        self._tray_hint_shown = False
        self._build_tray()
        winapi.dark_title_bar(int(self.winId()))
        controller.changed.connect(self.refresh_state)
        controller.library_changed.connect(self.bridge.schedule)
        controller.error.connect(self.show_error)
        controller.thumbnails.ready.connect(self.bridge.schedule)
        self.refresh_state()

    # ---- page lifetime --------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.view is None:
            self.view = View(self)
            self.setCentralWidget(self.view)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if not self.isVisible() and self.view is not None:  # in the tray: free the web engine's memory
            self.bridge.disconnect_page()
            view, self.view = self.takeCentralWidget(), None
            view.deleteLater()

    # ---- tray ------------------------------------------------------------

    def _build_tray(self) -> None:
        if not hasattr(self, "tray"):
            self.tray = QSystemTrayIcon(app_icon(), self)
            self.tray.activated.connect(self._tray_activated)
        menu = QMenu(self)
        self.tray_pause = QAction(self)
        self.tray_pause.triggered.connect(lambda _=False: self.controller.toggle_pause())
        for action in (
                self._action(tr("tray_open"), self.open_window), self.tray_pause,
                self._action(tr("tray_next"), self.controller.next),
                self._action(tr("tray_stop"), self.controller.stop), None,
                self._action(tr("tray_music"), self.controller.music.toggle),
                self._action(tr("tray_music_next"), lambda: self.controller.music.step(1)), None,
                self._action(tr("tray_quit"), self.exit_app)):
            menu.addSeparator() if action is None else menu.addAction(action)
        self.tray.setContextMenu(menu)
        self.tray.show()

    def _action(self, text: str, slot) -> QAction:
        action = QAction(text, self)
        action.triggered.connect(lambda _=False: slot())
        return action

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.open_window()

    # ---- state -----------------------------------------------------------

    def status_text(self) -> str:
        engine = self.controller.engine
        state = engine.state
        text = tr(state)
        if state == "paused":
            reasons = engine.focused().reasons
            if "game" in reasons:
                text += tr("reason_game", name=self.controller.game_process or tr("full_screen"))
            elif "covered" in reasons:
                text += tr("reason_covered")
            elif "battery" in reasons:
                text += tr("reason_battery")
        return text

    def pause_label(self) -> str:
        state = self.controller.engine.state
        return tr("resume") if state == "paused" else tr("play") if state == "stopped" else tr("pause")

    def can_play(self) -> bool:
        library = self.controller.library
        return bool(self.controller.engine.active or library.current or library.assignments)

    def refresh_state(self) -> None:
        self.tray_pause.setText(self.pause_label())
        self.tray_pause.setEnabled(self.can_play())
        self.tray.setToolTip(f"PyWallpaper — {self.status_text()[3:].strip()}")
        self.bridge.schedule()

    def retranslate(self) -> None:
        """Applies a new language without a restart."""
        install_qt_translator(self.controller.settings.language)
        old_menu = self.tray.contextMenu()
        self._build_tray()
        if old_menu:
            old_menu.deleteLater()
        self.refresh_state()

    # ---- actions ---------------------------------------------------------

    def open_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.bridge.schedule()

    def choose_file(self) -> None:
        pattern = " ".join(f"*{ext}" for ext in SUPPORTED_EXTENSIONS)
        path, _ = QFileDialog.getOpenFileName(self, tr("choose_media"), "", f"{tr('media_filter')} ({pattern})")
        if path:
            self.controller.apply(path)

    def show_error(self, message: str) -> None:
        if not self.isVisible():
            self.tray.showMessage("PyWallpaper", message, QSystemTrayIcon.MessageIcon.Warning)
        else:
            self.bridge.show_toast(message)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        urls = event.mimeData().urls()
        if urls and is_supported(urls[0].toLocalFile()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        if urls:
            self.controller.apply(urls[0].toLocalFile())
            event.acceptProposedAction()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.exit_app()
            return
        event.ignore()
        self.hide()
        if not self._tray_hint_shown:
            self._tray_hint_shown = True
            self.tray.showMessage("PyWallpaper", tr("tray_hint"), app_icon(), 3000)

    def exit_app(self) -> None:
        self.tray.hide()
        QApplication.instance().quit()
