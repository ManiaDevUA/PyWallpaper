"""Main window and tray icon."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFileDialog, QFrame, QGraphicsOpacityEffect,
                               QHBoxLayout, QLabel, QMainWindow, QMenu, QPushButton, QScrollArea,
                               QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

from .. import winapi
from ..config import SUPPORTED_EXTENSIONS, is_supported, path_key
from ..controller import Controller
from ..i18n import install_qt_translator, tr
from .settings_page import SettingsPage, monitor_labels
from .theme import app_icon
from .widgets import Preview, Tile, TileGrid


class MainWindow(QMainWindow):
    def __init__(self, controller: Controller) -> None:
        super().__init__()
        self.controller = controller
        self.setWindowTitle("PyWallpaper")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(740, 620)
        self.resize(740, min(800, QApplication.primaryScreen().availableGeometry().height() - 40))
        self.setAcceptDrops(True)
        self._tray_hint_shown = False
        self._hero_path: str | None = None
        self._monitor_names: list = []
        self._build_ui()
        self._build_tray()
        screen = QApplication.primaryScreen().availableGeometry()  # always open on the primary monitor
        self.move(screen.x() + (screen.width() - self.width()) // 2, screen.y())
        winapi.dark_title_bar(int(self.winId()))
        controller.changed.connect(self.refresh_state)
        controller.library_changed.connect(self.refresh_library)
        controller.error.connect(self.show_error)
        controller.thumbnails.ready.connect(self._thumbnail_ready)
        self.refresh_state()

    # ---- construction --------------------------------------------------

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("PyWallpaper")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        add = QPushButton(tr("add"))
        add.setObjectName("primary")
        add.clicked.connect(self.choose_file)
        header.addWidget(add)
        layout.addLayout(header)

        target_row = QHBoxLayout()
        target_row.addWidget(QLabel(tr("target")))
        self.target_box = QComboBox()
        self.target_box.activated.connect(
            lambda _: self.controller.set_target(self.target_box.currentData()))
        target_row.addWidget(self.target_box, 1)
        layout.addLayout(target_row)
        self._monitor_names = []
        self._fill_targets()

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 12, 12, 12)
        self.hero = Preview(radius=14, hover=False)
        self.hero.setFixedHeight(200)
        card_layout.addWidget(self.hero)
        self.status = QLabel()
        card_layout.addWidget(self.status)
        controls = QHBoxLayout()
        self.pause_button = self._button(controls, "", self.controller.toggle_pause)
        self.restart_button = self._button(controls, tr("restart"), self.controller.restart)
        self.stop_button = self._button(controls, tr("stop"), self.controller.stop)
        self.next_button = self._button(controls, tr("next"), self.controller.next)
        controls.addStretch()
        self.favorite_button = self._button(controls, "☆", self._toggle_current_favorite)
        card_layout.addLayout(controls)
        layout.addWidget(card)

        tabs = QHBoxLayout()
        group = self.tab_group = QButtonGroup(self)
        self.pages = QStackedWidget()
        self.history_grid = TileGrid(tr("history_empty"))
        self.favorite_grid = TileGrid(tr("favorites_empty"))
        for index, (text, page) in enumerate((
                (tr("tab_history"), self.history_grid), (tr("tab_favorites"), self.favorite_grid),
                (tr("tab_settings"), SettingsPage(self.controller, self._retranslate)))):
            button = QPushButton(text)
            button.setObjectName("tab")
            button.setCheckable(True)
            button.setChecked(index == 0)
            group.addButton(button, index)
            tabs.addWidget(button)
            page.setObjectName("page")
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidget(page)
            self.pages.addWidget(scroll)
        tabs.addStretch()
        group.idClicked.connect(self._show_page)
        layout.addLayout(tabs)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(root)

        self.toast = QLabel(root)
        self.toast.setObjectName("toast")
        self.toast.setWordWrap(True)
        self.toast.hide()
        self.toast_timer = QTimer(self)
        self.toast_timer.setSingleShot(True)
        self.toast_timer.timeout.connect(self.toast.hide)

    @staticmethod
    def _button(layout: QHBoxLayout, text: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.clicked.connect(lambda _=False: slot())
        layout.addWidget(button)
        return button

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

    # ---- updates -------------------------------------------------------

    def open_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.refresh_state()
        self.refresh_library()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh_state()
        self.refresh_library()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if not self.isVisible():  # pictures are not needed in the tray; free memory
            self.history_grid.set_tiles([])
            self.favorite_grid.set_tiles([])
            self.hero.set_image(None)
            self._hero_path = None

    def _fill_targets(self) -> None:
        monitors = winapi.monitors()
        signature = [(m.name, m.rect, m.primary) for m in monitors]
        if signature == self._monitor_names:
            return
        self._monitor_names = signature
        self.target_box.clear()
        self.target_box.addItem(tr("target_all"), "")
        for device, label in monitor_labels(monitors):
            self.target_box.addItem(label, device)
        index = self.target_box.findData(self.controller.engine.target)
        if index < 0:
            self.controller.engine.target = ""
        self.target_box.setCurrentIndex(max(0, index))

    def _retranslate(self) -> None:
        """Rebuilds the interface in the new language without a restart."""
        install_qt_translator(self.controller.settings.language)
        page = self.pages.currentIndex()
        old_menu = self.tray.contextMenu()
        self._hero_path = None
        self._build_ui()
        self._build_tray()
        if old_menu:
            old_menu.deleteLater()
        self.pages.setCurrentIndex(page)
        self.tab_group.button(page).setChecked(True)
        self.refresh_state()
        self.refresh_library()

    def refresh_state(self) -> None:
        engine = self.controller.engine
        state = engine.state
        reasons = engine.reasons
        text = tr(state)
        reasons = engine.focused().reasons
        self._fill_targets()
        if state == "paused":
            if "game" in reasons:
                text += tr("reason_game", name=self.controller.game_process or tr("full_screen"))
            elif "battery" in reasons:
                text += tr("reason_battery")
        self.status.setText(text)
        paused = state in ("paused", "stopped")
        label = tr("resume") if state == "paused" else tr("play") if paused else tr("pause")
        has_any = bool(engine.active or self.controller.library.current or self.controller.library.assignments)
        self.pause_button.setText(label)
        self.pause_button.setEnabled(has_any)
        self.tray_pause.setText(label)
        self.tray_pause.setEnabled(has_any)
        self.restart_button.setEnabled(engine.current is not None)
        self.stop_button.setEnabled(engine.active)
        self.tray.setToolTip(f"PyWallpaper — {text[3:].strip()}")
        if self.isVisible():
            self._refresh_hero()
            active = engine.paths()
            for grid in (self.history_grid, self.favorite_grid):
                for tile in grid.tiles:
                    tile.preview.active = path_key(tile.path) in active
                    tile.preview.update()

    def _refresh_hero(self) -> None:
        path = self.controller.engine.path or self.controller.library.current
        entry = self.controller.library.get(path) if path else None
        self.favorite_button.setEnabled(bool(path))
        self.favorite_button.setText(tr("favorite_on") if entry and entry.favorite else tr("favorite_add"))
        self.hero.caption = entry.name if entry else ""
        self.hero.placeholder = tr("drop_hint") if not path else tr("preparing")
        if path != self._hero_path or self.hero.pixmap.isNull():
            self._hero_path = path
            self.hero.set_image(self.controller.thumbnails.request(path) if path else None)
        self.hero.update()

    def refresh_library(self) -> None:
        if not self.isVisible():
            return
        library = self.controller.library
        active = self.controller.engine.paths()
        for grid, entries, removable in ((self.history_grid, library.history(), True),
                                         (self.favorite_grid, library.favorites(), False)):
            tiles = []
            for entry in entries:
                tile = Tile(entry.path, entry.favorite, removable,
                            path_key(entry.path) in active,
                            self.controller.thumbnails.request(entry.path))
                tile.apply.connect(self.controller.apply)
                # Deferred: a tile must not be destroyed inside its own click.
                tile.favorite.connect(self.controller.toggle_favorite, Qt.ConnectionType.QueuedConnection)
                tile.remove.connect(self.controller.remove_from_history, Qt.ConnectionType.QueuedConnection)
                tiles.append(tile)
            grid.set_tiles(tiles)
        self._refresh_hero()

    def _thumbnail_ready(self, path: str) -> None:
        if not self.isVisible():
            return
        image = self.controller.thumbnails.file_for(path)
        for grid in (self.history_grid, self.favorite_grid):
            for tile in grid.tiles:
                if tile.path == path:
                    tile.preview.set_image(image)
        if path == self._hero_path:
            self.hero.set_image(image)

    def _show_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        page = self.pages.currentWidget()
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", effect)
        animation.setDuration(180)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(lambda: page.setGraphicsEffect(None))
        animation.start()

    # ---- actions -------------------------------------------------------

    def choose_file(self) -> None:
        pattern = " ".join(f"*{ext}" for ext in SUPPORTED_EXTENSIONS)
        path, _ = QFileDialog.getOpenFileName(self, tr("choose_media"), "", f"{tr('media_filter')} ({pattern})")
        if path:
            self.controller.apply(path)

    def _toggle_current_favorite(self) -> None:
        path = self.controller.engine.path or self.controller.library.current
        if path:
            self.controller.toggle_favorite(path)

    def show_error(self, message: str) -> None:
        if not self.isVisible():
            self.tray.showMessage("PyWallpaper", message, QSystemTrayIcon.MessageIcon.Warning)
            return
        self.toast.setText(message)
        width = self.centralWidget().width() - 40
        self.toast.setFixedWidth(width)
        self.toast.adjustSize()
        self.toast.move(20, self.centralWidget().height() - self.toast.height() - 20)
        self.toast.show()
        self.toast.raise_()
        self.toast_timer.start(6000)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        urls = event.mimeData().urls()
        if urls and is_supported(urls[0].toLocalFile()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        self.controller.apply(event.mimeData().urls()[0].toLocalFile())
        event.acceptProposedAction()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.exit_app()
            return
        event.ignore()
        self.hide()
        if not self._tray_hint_shown:
            self._tray_hint_shown = True
            self.tray.showMessage("PyWallpaper", tr("tray_hint"),
                                  app_icon(), 3000)

    def exit_app(self) -> None:
        self.tray.hide()
        QApplication.instance().quit()
