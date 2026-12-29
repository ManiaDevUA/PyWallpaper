"""Startup: logging, single instance, main window and clean shutdown."""

from __future__ import annotations

import faulthandler
import getpass
import hashlib
import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler

from .config import Settings, data_dir

log = logging.getLogger("pywallpaper")


def setup_logging() -> None:
    """Logging must never prevent the application from starting."""
    try:
        handler: logging.Handler = RotatingFileHandler(
            data_dir() / "pywallpaper.log", maxBytes=512_000, backupCount=2, encoding="utf-8")
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    sys.excepthook = lambda *info: log.critical("Unhandled exception", exc_info=info)
    threading.excepthook = lambda a: log.critical(
        "Exception in thread", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    try:
        faulthandler.enable()
    except (OSError, ValueError, RuntimeError, AttributeError):
        # IDLE and pythonw have no real stderr file descriptor.
        log.info("faulthandler is unavailable in this environment")


def main(argv: list[str] | None = None) -> int:
    if sys.platform != "win32":
        raise SystemExit("PyWallpaper supports Windows 10/11 only.")
    argv = sys.argv if argv is None else argv
    setup_logging()

    # The FFmpeg backend reads these when QtMultimedia loads, so set them before importing it.
    software = Settings.load(data_dir() / "settings.json").software_decoding
    os.environ.setdefault("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", "," if software else "d3d11va,dxva2")

    from PySide6.QtCore import QTimer, QtMsgType, qInstallMessageHandler
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication

    from .controller import Controller
    from .hotkeys import Hotkeys
    from .i18n import install_qt_translator, tr
    from .ui.theme import STYLE, app_icon
    from .ui.window import MainWindow

    def qt_message(kind, _context, text: str) -> None:
        if kind != QtMsgType.QtDebugMsg:
            log.log(logging.INFO if kind == QtMsgType.QtInfoMsg else logging.WARNING, "Qt: %s", text)

    qInstallMessageHandler(qt_message)
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("PyWallpaper")
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(STYLE)
    app.setWindowIcon(app_icon())

    # A second launch does not create a second process; it opens the running one.
    name = "PyWallpaper-" + hashlib.sha1(f"{getpass.getuser()}|{data_dir()}".encode()).hexdigest()[:12]
    probe = QLocalSocket()
    probe.connectToServer(name)
    if probe.waitForConnected(300):
        probe.disconnectFromServer()
        log.info("Already running; asked the existing instance to open its window")
        if sys.stdout is not None:
            print("PyWallpaper is already running / PyWallpaper вже запущено")
        return 0
    QLocalServer.removeServer(name)
    server = QLocalServer()
    if not server.listen(name):
        log.warning("Single-instance server failed: %s", server.errorString())

    controller = Controller()
    install_qt_translator(controller.settings.language)
    window = MainWindow(controller)

    def second_instance() -> None:
        connection = server.nextPendingConnection()
        if connection:
            connection.deleteLater()
        window.open_window()

    server.newConnection.connect(second_instance)
    hotkeys = Hotkeys({"P": controller.toggle_pause, "N": controller.next, "M": controller.music.toggle})
    hotkeys.set_enabled(controller.settings.hotkeys)
    controller.hotkeys_changed.connect(hotkeys.set_enabled)
    app.aboutToQuit.connect(lambda: hotkeys.set_enabled(False))
    app.aboutToQuit.connect(controller.shutdown)
    app.commitDataRequest.connect(lambda _: controller.save_position())  # Windows shutdown
    if "--tray" not in argv:
        window.show()

    def start() -> None:
        controller.start()
        if controller.storage_error:
            window.show_error(tr("storage_unavailable", path=controller.storage_error))

    QTimer.singleShot(0, start)
    log.info("PyWallpaper started")
    code = app.exec()
    server.close()
    log.info("PyWallpaper finished")
    return code
