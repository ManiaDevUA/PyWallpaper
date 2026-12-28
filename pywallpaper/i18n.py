"""Interface strings: Ukrainian (default) and English."""

from __future__ import annotations

LANGUAGES = {"uk": "Українська", "en": "English"}
_current = "uk"
_translator = None

# key: (Ukrainian, English)
STRINGS: dict[str, tuple[str, str]] = {
    "add": ("＋  Додати шпалери", "＋  Add wallpaper"),
    "target": ("Куди:", "Apply to:"),
    "target_all": ("Усі вибрані монітори", "All selected monitors"),
    "monitor_name": ("Монітор {index}: {name} — {width}×{height}", "Monitor {index}: {name} — {width}×{height}"),
    "primary_mark": (" (основний)", " (primary)"),
    "playing": ("●  Відтворюється", "●  Playing"),
    "loading": ("◌  Завантаження…", "◌  Loading…"),
    "stopped": ("■  Зупинено", "■  Stopped"),
    "paused": ("❚❚  Пауза", "❚❚  Paused"),
    "reason_game": (" — триває гра ({name})", " — game running ({name})"),
    "full_screen": ("повний екран", "full screen"),
    "reason_battery": (" — живлення від батареї", " — on battery power"),
    "resume": ("▶  Продовжити", "▶  Resume"),
    "play": ("▶  Запустити", "▶  Play"),
    "pause": ("❚❚  Пауза", "❚❚  Pause"),
    "restart": ("↺  Спочатку", "↺  Restart"),
    "stop": ("■  Стоп", "■  Stop"),
    "next": ("»  Наступні", "»  Next"),
    "favorite_add": ("☆  До обраного", "☆  Add to favorites"),
    "favorite_on": ("★  В обраному", "★  In favorites"),
    "drop_hint": ("Перетягніть сюди GIF або відео", "Drop a GIF or video here"),
    "preparing": ("Готуємо попередній перегляд…", "Preparing preview…"),
    "no_preview": ("Немає попереднього перегляду", "No preview"),
    "file_missing": ("Файл не знайдено", "File not found"),
    "tip_favorite": ("Обране", "Favorite"),
    "tip_remove": ("Прибрати з історії", "Remove from history"),
    "tab_home": ("Головна", "Home"),
    "tab_history": ("Останні шпалери", "Recent wallpapers"),
    "tab_favorites": ("Обране", "Favorites"),
    "tab_settings": ("Налаштування", "Settings"),
    "history_empty": ("Історія порожня. Додайте GIF або відео — файл можна перетягнути у вікно.",
                      "History is empty. Add a GIF or video — you can drag a file into the window."),
    "favorites_empty": ("В обраному поки нічого немає. Натисніть ☆ біля будь-яких шпалер.",
                        "No favorites yet. Press ☆ on any wallpaper."),
    "choose_media": ("Виберіть GIF або відео", "Choose a GIF or video"),
    "media_filter": ("Медіафайли", "Media files"),
    "tray_open": ("Відкрити PyWallpaper", "Open PyWallpaper"),
    "tray_next": ("Наступні шпалери", "Next wallpaper"),
    "tray_stop": ("Зупинити", "Stop"),
    "tray_quit": ("Вийти", "Quit"),
    "tray_hint": ("Шпалери продовжують працювати. Керування — у системному треї.",
                  "The wallpaper keeps running. Control it from the system tray."),
    "behaviour": ("Поведінка", "Behavior"),
    "game_mode": ("Ігровий режим: пауза під час повноекранних ігор", "Game Mode: pause during full-screen games"),
    "auto_resume": ("Автоматично відновлювати після гри", "Resume automatically after a game"),
    "pause_on_battery": ("Пауза під час роботи від батареї", "Pause on battery power"),
    "autostart": ("Запускати разом із Windows (одразу в трей)", "Start with Windows (in the tray)"),
    "image": ("Зображення", "Picture"),
    "language": ("Мова інтерфейсу", "Interface language"),
    "quality": ("Якість", "Quality"),
    "quality_auto": ("Автоматична", "Automatic"),
    "quality_low": ("Низька (до 24 FPS, GIF до 720p)", "Low (up to 24 FPS, GIF up to 720p)"),
    "quality_medium": ("Середня (до 30 FPS, GIF до 1080p)", "Medium (up to 30 FPS, GIF up to 1080p)"),
    "quality_high": ("Висока (як у файлі)", "High (same as the file)"),
    "fps_limit": ("Обмеження FPS", "FPS limit"),
    "unlimited": ("Без обмеження", "Unlimited"),
    "scaling": ("Масштабування", "Scaling"),
    "scaling_fill": ("Заповнити екран", "Fill"),
    "scaling_fit": ("Умістити повністю", "Fit"),
    "scaling_stretch": ("Розтягнути", "Stretch"),
    "monitor": ("Монітор", "Monitor"),
    "monitor_primary": ("Основний", "Primary"),
    "monitor_secondary": ("Другий", "Secondary"),
    "monitor_all": ("Усі монітори", "All monitors"),
    "fps_note": ("Обмеження FPS зменшує частоту малювання, але декодер усе одно читає всі кадри відео.",
                 "The FPS limit lowers the drawing rate, but the decoder still reads every video frame."),
    "storage": ("Тека даних", "Data folder"),
    "storage_note": ("Тут зберігаються історія, обране та мініатюри. Оригінальні файли не переміщуються.",
                     "History, favorites and thumbnails are stored here. Original files are never moved."),
    "storage_choose": ("Змінити…", "Change…"),
    "storage_open": ("Відкрити теку", "Open folder"),
    "storage_default": ("За замовчуванням", "Use default"),
    "exclusions": ("Винятки ігрового режиму", "Game Mode exclusions"),
    "exclusions_hint": ("Ці програми не вважаються іграми навіть на весь екран.",
                        "These programs are not treated as games, even in full screen."),
    "exclusions_input": ("назва процесу, наприклад vlc.exe", "process name, for example vlc.exe"),
    "button_add": ("Додати", "Add"),
    "button_remove": ("Видалити", "Remove"),
    "unsupported": ("Підтримуються GIF, MP4, WEBM, MKV, AVI та MOV.",
                    "Supported formats: GIF, MP4, WEBM, MKV, AVI and MOV."),
    "autostart_failed": ("Не вдалося змінити автозапуск Windows.", "Could not change Windows autostart."),
    "open_failed": ("Не вдалося відкрити теку.", "Could not open the folder."),
    "storage_unavailable": ("Тека даних недоступна: {path}\nЗміни історії та обраного не збережуться, "
                            "доки теку не буде відновлено або не виберете іншу.",
                            "The data folder is unavailable: {path}\nHistory and favorite changes are not saved "
                            "until it is restored or you choose another one."),
    "err_not_found": ("Файл не знайдено або його формат не підтримується.",
                      "The file was not found or its format is not supported."),
    "err_desktop": ("Немає доступу до робочого столу (Провідник не запущено?).",
                    "The desktop is not accessible (is Explorer running?)."),
    "err_timeout": ("Файл не вдалося завантажити за 15 секунд.", "The file did not load within 15 seconds."),
    "err_no_video": ("У файлі немає відеодоріжки.", "The file has no video track."),
    "err_decode": ("Не вдалося декодувати відео. Можливо, файл пошкоджений або кодек не підтримується.",
                   "Could not decode the video. The file may be damaged or the codec unsupported."),
    "err_playback": ("Відтворення перервано через помилку декодування.",
                     "Playback stopped because of a decoding error."),
    "err_gif": ("Не вдалося прочитати GIF. Можливо, файл пошкоджений.",
                "Could not read the GIF. The file may be damaged."),
}


def set_language(code: str) -> None:
    global _current
    _current = code if code in LANGUAGES else "uk"


def language() -> str:
    return _current


def tr(key: str, **values) -> str:
    text = STRINGS[key][0 if _current == "uk" else 1]
    return text.format(**values) if values else text


def install_qt_translator(code: str) -> None:
    """Translates Qt's own strings (context menus, non-native dialogs)."""
    from PySide6.QtCore import QCoreApplication, QLibraryInfo, QTranslator

    global _translator
    app = QCoreApplication.instance()
    if _translator is not None:
        app.removeTranslator(_translator)
        _translator = None
    if code == "uk":
        translator = QTranslator(app)
        if translator.load("qtbase_uk", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(translator)
            _translator = translator
