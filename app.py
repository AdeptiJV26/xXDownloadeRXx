#!/usr/bin/env python3
"""
Windows-DLP - multi-download GUI for yt-dlp.
Pure standard library (tkinter) - nothing to pip install.

This file is only the launcher. The program lives in the dlp\\ package:
  dlp\\constants.py, util.py, args.py ...   core logic (no GUI)
  dlp\\job.py                              one download
  dlp\\ui\\                                 themes, widgets, dialogs and the main window (one mixin per area)
"""
import os
import subprocess
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

try:                                   # self-update engine (also the crash guard for a freshly installed update)
    import appupdate
    if appupdate.startup_guard(APP_DIR):         # the new version failed to start 3 times: the old files are back
        subprocess.Popen([sys.executable, os.path.abspath(__file__)], cwd=APP_DIR)
        sys.exit(0)
except Exception:                      # noqa: BLE001 - without it the app simply has no self-update
    appupdate = None

from dlp.main import main              # noqa: E402

if __name__ == "__main__":
    main()
