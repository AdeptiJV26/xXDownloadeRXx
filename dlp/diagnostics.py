"""Diagnostics report and support-zip builder."""
import json
import os
import sys
import time

from dlp.constants import (
    APP_DIR, APP_LOG, APP_VERSION, BIN_DIR, CRASH_LOG, DENO, FFMPEG, FFPROBE, INSTALL_LOG, PRESETS_FILE,
    QUEUE_FILE, SETTINGS_FILE, USAGE_FILE, YTDLP,
)
from dlp.disk import check_folder
from dlp.folders import clean_dir
from dlp.probe import _run_capture
from dlp.util import fmt_size, short_text


# --------------------------------------------------------------------------
# diagnostics
# --------------------------------------------------------------------------
def read_tail(path, n=40):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-n:]).rstrip()
    except OSError:
        return ""


def _first_line(*texts):
    for t in texts:
        for ln in (t or "").splitlines():
            ln = ln.strip()
            if ln:
                return ln[:110]
    return ""


def collect_diagnostics(out_dir):
    """Runs in a worker thread. Returns [(level, name, detail)], level = ok / warn / bad / info."""
    res = []

    def add(lv, name, detail):
        res.append((lv, name, detail))

    add("info", "App version", APP_VERSION)
    add("info", "App folder", APP_DIR)
    try:
        import tkinter as _tk
        add("ok", "Python", f"{sys.version.split()[0]}, tkinter {getattr(_tk, 'TkVersion', '?')}")
    except Exception as e:
        add("bad", "Python", f"tkinter problem: {e}")
    for name, path, args, min_size in (("yt-dlp", YTDLP, ["--version"], 3_000_000),
                                       ("FFmpeg", FFMPEG, ["-version"], 10_000_000),
                                       ("FFprobe", FFPROBE, ["-version"], 10_000_000),
                                       ("Deno", DENO, ["--version"], 10_000_000)):
        if not os.path.exists(path):
            add("bad", name, "missing - use Repair")
            continue
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        if size < min_size:
            add("bad", name, f"incomplete ({fmt_size(size)}) - use Repair")
            continue
        try:
            rc, out, err = _run_capture([path] + args, None, 60)
        except OSError as e:
            add("bad", name, f"cannot start: {e} - use Repair")
            continue
        if rc == 0:
            add("ok", name, f"{_first_line(out, err)}   [{fmt_size(size)}]")
        else:
            add("bad", name, "does not start - antivirus may have blocked it. " + short_text(err or out, 120))
    level, msg = check_folder(out_dir)
    add({"ok": "ok", "low": "warn", "bad": "bad"}[level], "Save folder", f"{clean_dir(out_dir)}  -  {msg}")
    for label, path in (("settings.json", SETTINGS_FILE), ("presets.json", PRESETS_FILE),
                        ("queue.json", QUEUE_FILE), ("usage.json", USAGE_FILE)):
        if not os.path.exists(path):
            add("info", label, "not created yet")
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                json.load(f)
            add("ok", label, f"readable ({fmt_size(os.path.getsize(path))})")
        except (OSError, ValueError) as e:
            add("bad", label, f"damaged ({e}) - close the app and delete this file to reset it")
    if os.path.exists(os.path.join(APP_DIR, "_install.lock")):
        add("warn", "Installer", "an installation did not finish - use Repair")
    if os.path.isdir(os.path.join(APP_DIR, "python.bak")):
        add("warn", "Python backup", "python.bak was left behind by an interrupted install - use Repair")
    try:
        left = [n for n in os.listdir(BIN_DIR) if n.endswith((".bak", ".new"))]
    except OSError:
        left = []
    if left:
        add("warn", "bin folder", "leftovers from an interrupted update: " + ", ".join(left[:4]) + " - use Repair")
    if os.path.exists(CRASH_LOG):
        add("warn", "crash.log", f"exists ({fmt_size(os.path.getsize(CRASH_LOG))}) - include it when asking for help")
    last = read_tail(INSTALL_LOG, 1)
    add("info", "Last install log line", last or "no install log yet")
    return res


def format_report(res, with_logs=True):
    import platform
    icon = {"ok": "[OK]  ", "warn": "[WARN]", "bad": "[FAIL]", "info": "[info]"}
    lines = ["Windows-DLP diagnostics   " + time.strftime("%Y-%m-%d %H:%M:%S"),
             "Windows: " + platform.platform(), ""]
    lines += [f"{icon.get(lv, '[?]   ')} {name}: {detail}" for lv, name, detail in res]
    if with_logs:
        for label, path in (("install-log.txt", INSTALL_LOG), ("crash.log", CRASH_LOG)):
            tail = read_tail(path, 40)
            if tail:
                lines += ["", f"---- {label} (last 40 lines) ----", tail]
    return "\n".join(lines)


def build_support_zip(zip_path, report_text, include_queue=False):
    import zipfile
    files = [("install-log.txt", INSTALL_LOG), ("crash.log", CRASH_LOG), ("app.log", APP_LOG),
             ("app.log.1", APP_LOG + ".1"), ("presets.json", PRESETS_FILE), ("settings.json", SETTINGS_FILE)]
    if include_queue:
        files.append(("queue.json", QUEUE_FILE))
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.txt", report_text)
        for arc, p in files:
            if os.path.isfile(p):
                z.write(p, arc)
