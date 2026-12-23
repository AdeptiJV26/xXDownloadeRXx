"""Folder write checks and free-space queries."""
import os
import shutil
import tempfile

from dlp.folders import clean_dir
from dlp.util import fmt_size


def check_folder(path):
    """Look at a save folder BEFORE downloading. Returns (level, message);
    level is 'ok', 'low' (little free space), or 'bad' (cannot be used)."""
    p = clean_dir(path)
    if not p:
        return "bad", "Choose a folder"
    if not os.path.isabs(p):
        return "bad", "Use a full path such as C:\\Users\\you\\Music"
    probe, creates = p, False
    while not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe, creates = parent, True
    if not os.path.isdir(probe):
        return "bad", "That location does not exist (drive not connected?)"
    try:
        with tempfile.NamedTemporaryFile(dir=probe, prefix=".dlp-test-"):
            pass
    except OSError as e:
        return "bad", f"Cannot write here: {e.strerror or e}"
    try:
        free = shutil.disk_usage(probe).free
    except OSError:
        free = None
    if free is None:
        return "ok", "Will be created" if creates else "Ready"
    base = f"{fmt_size(free)} free"
    if free < 1024 ** 3:
        return "low", f"Only {base}" + (" (folder will be created)" if creates else "") + " - downloads may not fit"
    return "ok", (f"Will be created - {base}" if creates else f"Ready - {base}")


def free_bytes(path):
    """Free space (bytes) on the drive that holds path, even when the folder does not exist yet. None = unknown."""
    p = clean_dir(path)
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent
    try:
        return shutil.disk_usage(p).free
    except (OSError, ValueError):
        return None
