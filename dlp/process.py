"""Running and stopping child processes (environment, path lookup, kill-tree)."""
import os
import re
import subprocess

from dlp.constants import BIN_DIR, NOWIN


# A failure that choosing the Standard code cannot fix (the site, the network, the disk or FFmpeg is the problem):
# those are never retried.
NO_FALLBACK_RX = re.compile(
    r"sign in to confirm|not a bot|use --cookies|HTTP Error (?:403|429)|403: Forbidden|Too Many Requests|"
    r"video unavailable|private video|been removed|not available in your country|members-only|age-restricted|"
    r"confirm your age|Unsupported URL|permission denied|access is denied|winerror 5\b|errno 13|"
    r"no space left|not enough space|winerror 112|errno 28|disk full|getaddrinfo|name or service not known|"
    r"unable to connect|timed out|connection reset|connection aborted|urlopen error|network is unreachable|"
    r"remote end closed|file name too long|winerror 206|errno 36|"
    r"ffmpeg.{0,40}(?:not found|not installed)|ffprobe.{0,40}(?:not found|not installed)", re.I)


# A failure that starting again will NOT fix: the content itself is unavailable or protected, the link is not
# supported, the disk is full, or a program is missing. Everything else (timeouts, resets, DNS hiccups, server
# errors, a locked cookie database, "could not start") is retried automatically.
NO_AUTORETRY_RX = re.compile(
    r"unsupported url|video unavailable|private video|been removed|does not exist|not available in your country|"
    r"members-only|age-restricted|confirm your age|sign in to confirm|drm|no space left|not enough space|"
    r"winerror 112|errno 28|disk full|file name too long|winerror 206|errno 36|blocked option|blocked yt-dlp|"
    r"ffmpeg.{0,40}(?:not found|not installed)|ffprobe.{0,40}(?:not found|not installed)|file check failed|"
    r"points to this pc or the local network|HTTP Error 404|HTTP Error 410", re.I)


def make_env():
    env = os.environ.copy()
    env["PATH"] = BIN_DIR + os.pathsep + env.get("PATH", "")  # ffmpeg + deno found here
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def resolve_path(path):
    """yt-dlp may print a title containing a character the console code page cannot show
    (the curly apostrophe in "Don't", accents, emoji...). It reaches us as U+FFFD or '?',
    so the printed path does not exist. Find the real file by treating those characters
    as wildcards. Returns the real path, or the original when nothing (or too much) matches."""
    if not path or os.path.exists(path):
        return path
    folder, base = os.path.split(path)
    if not re.search("[\ufffd?]", base) or not os.path.isdir(folder):
        return path
    try:
        names = os.listdir(folder)
    except OSError:
        return path
    for wild in (".", ".+?"):          # one character per symbol first, then more lenient
        rx = re.compile("".join(wild if c in "\ufffd?" else re.escape(c) for c in base), re.S)
        hits = [n for n in names if rx.fullmatch(n)]
        if len(hits) == 1:
            return os.path.join(folder, hits[0])
    return path


def kill_tree(proc):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, creationflags=NOWIN)
        else:
            proc.kill()
    except Exception:
        pass
