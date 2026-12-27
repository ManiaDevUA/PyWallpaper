"""PyWallpaper entry point: python main.py [--tray]

Kept free of third-party imports so that any startup problem can be reported.
Messages are bilingual because settings may not be readable at this point.
"""

import os
import sys
import traceback


def show_fatal(text: str) -> None:
    if sys.stderr is not None:
        print(text, file=sys.stderr)
    if sys.platform == "win32" and not os.environ.get("PYWALLPAPER_NO_DIALOG"):
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "PyWallpaper", 0x10)


def run() -> int:
    if sys.version_info < (3, 10):
        show_fatal("Потрібен Python 3.10 або новіший.\nPython 3.10 or newer is required.")
        return 1
    root = os.path.dirname(os.path.abspath(__file__))
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        from pywallpaper.app import main

        return main()
    except ImportError as error:
        show_fatal(
            f"Не вдалося завантажити компонент / Failed to import: {error}\n\n"
            f'"{sys.executable}" -m pip install -r "{os.path.join(root, "requirements.txt")}"'
        )
    except Exception:
        show_fatal("Помилка запуску / Startup error:\n\n" + traceback.format_exc()[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(run())
