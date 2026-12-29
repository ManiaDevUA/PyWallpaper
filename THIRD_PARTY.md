# Сторонні компоненти / Third-party components

Код PyWallpaper поширюється за ліцензією MIT (файл `LICENSE`). Готова збірка також містить:

| Компонент | Ліцензія | Вихідний код |
|---|---|---|
| Qt 6 / PySide6 / shiboken6 | LGPL-3.0 | https://code.qt.io |
| FFmpeg 7.1.3 (у складі Qt Multimedia) | LGPL-2.1-or-later | https://ffmpeg.org/download.html |
| Chromium (Qt WebEngine) | BSD та інші | https://code.qt.io/cgit/qt/qtwebengine.git |
| Python 3.14 | PSF License | https://www.python.org/downloads/source/ |

Тексти ліцензій лежать у теці `licenses`. Оригінали: https://www.gnu.org/licenses/lgpl-3.0.html, https://www.gnu.org/licenses/gpl-3.0.html,
https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html, https://docs.python.org/3/license.html

Бібліотеки Qt і FFmpeg лежать окремими DLL у теці `_internal\PySide6`, тож їх можна замінити власними збірками.
