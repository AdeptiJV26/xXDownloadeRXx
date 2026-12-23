"""Program entry point: DPI setup, the main loop and the crash-log safety net."""
import os
import time

import tkinter as tk
from tkinter import messagebox

from dlp.constants import APP_DIR
from dlp.log import get_logger, install_hooks, setup_logging, shutdown_logging
from dlp.ui.window.main_window import App


def main():
    setup_logging()                    # app.log (rolling); also catches errors in background threads
    install_hooks()
    log = get_logger(__name__)
    try:  # own taskbar identity, so Windows shows the arc reactor and not Python's icon
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WindowsDLP.App")
    except Exception:
        pass
    try:  # crisp text on high-DPI screens
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    try:
        App().mainloop()
    except Exception:
        import traceback
        text = traceback.format_exc()
        log.critical("The app could not start or crashed:\n%s", text)
        try:
            with open(os.path.join(APP_DIR, "crash.log"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + text + "\n")
        except OSError:
            pass
        try:
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror("Windows-DLP could not start",
                                 "The app hit an unexpected error and had to close.\n\n"
                                 + text[-900:] + "\nThe same text was saved to crash.log.")
        except Exception:
            pass
    finally:
        log.info("Windows-DLP closed")
        shutdown_logging()
