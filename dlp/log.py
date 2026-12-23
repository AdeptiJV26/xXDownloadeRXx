"""One rolling activity log for the whole app (app.log next to app.py).

    from dlp.log import get_logger
    log = get_logger(__name__)
    log.info("something happened")

* app.log is limited to 3 files of 512 KB, so it can never fill the disk.
* Nothing in here may ever raise: when the log file cannot be opened the app simply runs without a log.
* Web addresses are NOT written (they can contain tokens): lines carry the download id and the site name.
* install_hooks() also records errors in background threads, which used to disappear without a trace.
"""
import logging
import logging.handlers
import sys
import threading

from dlp.constants import APP_LOG

ROOT = "windlp"
_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
_ready = [False]
_quiet = logging.NullHandler()                    # until the file is set up, log lines go nowhere (not to the console)
logging.getLogger(ROOT).addHandler(_quiet)


class _QuietFileHandler(logging.handlers.RotatingFileHandler):
    """A rotating log file that stays silent when it cannot write (read-only folder, full disk ...)."""

    def handleError(self, record):                    # logging would otherwise print a traceback to the console
        pass


def get_logger(name=None):
    """A logger below the app's root logger. Pass __name__ (the 'dlp.' prefix is dropped)."""
    short = (name or "").replace("dlp.", "", 1).replace("dlp", "").strip(".")
    return logging.getLogger(ROOT + ("." + short if short else ""))


def setup_logging(path=APP_LOG, debug=False):
    """Attach the rotating file handler (once). Returns True when a log file is being written."""
    root = logging.getLogger(ROOT)
    if _ready[0]:
        root.setLevel(logging.DEBUG if debug else logging.INFO)
        return True
    root.propagate = False
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    try:
        handler = _QuietFileHandler(path, maxBytes=512 * 1024, backupCount=2,
                                                       encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter(_FORMAT))
        root.addHandler(handler)
        _ready[0] = True
        return True
    except Exception:                                 # noqa: BLE001 - a log must never stop the app
        _ready[0] = True
        return False


def set_debug(on):
    logging.getLogger(ROOT).setLevel(logging.DEBUG if on else logging.INFO)


def shutdown_logging():
    """Flush and release app.log (tests use this so the file can be deleted)."""
    root = logging.getLogger(ROOT)
    for h in list(root.handlers):
        if h is _quiet:
            continue
        try:
            h.flush()
            h.close()
        except Exception:                             # noqa: BLE001
            pass
        root.removeHandler(h)
    _ready[0] = False


def install_hooks():
    """Record uncaught errors (main thread and background threads) in the log, then carry on as before."""
    log = get_logger("crash")
    old_sys = sys.excepthook

    def _sys_hook(exc_type, exc, tb):
        try:
            log.critical("Uncaught error", exc_info=(exc_type, exc, tb))
        except Exception:                             # noqa: BLE001
            pass
        old_sys(exc_type, exc, tb)

    sys.excepthook = _sys_hook
    if hasattr(threading, "excepthook"):
        old_thread = threading.excepthook

        def _thread_hook(args):
            try:
                name = args.thread.name if args.thread else "?"
                log.error("Error in thread %s", name, exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
            except Exception:                         # noqa: BLE001
                pass
            old_thread(args)

        threading.excepthook = _thread_hook


def tail(n=200, path=APP_LOG):
    """The last n lines of app.log as text ('' when there is none)."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-n:])
    except OSError:
        return ""
