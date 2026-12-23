"""Paths, regular expressions, default presets/settings and tuning numbers shared by the whole app."""
import os
import re


APP_VERSION = "17.1"


APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # the folder that holds app.py
LAUNCHER = os.path.join(APP_DIR, "app.py")                                   # what a restart starts again


BIN_DIR = os.path.join(APP_DIR, "bin")


YTDLP = os.path.join(BIN_DIR, "yt-dlp.exe")


FFMPEG = os.path.join(BIN_DIR, "ffmpeg.exe")


FFPROBE = os.path.join(BIN_DIR, "ffprobe.exe")


DENO = os.path.join(BIN_DIR, "deno.exe")


PRESETS_FILE = os.path.join(APP_DIR, "presets.json")


SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")


QUEUE_FILE = os.path.join(APP_DIR, "queue.json")


INSTALL_LOG = os.path.join(APP_DIR, "install-log.txt")


CRASH_LOG = os.path.join(APP_DIR, "crash.log")
APP_LOG = os.path.join(APP_DIR, "app.log")                 # rolling activity log (see dlp\log.py)
ARCHIVE_FILE = os.path.join(APP_DIR, "download-archive.txt")   # ids of everything already downloaded (yt-dlp --download-archive)


NOWIN = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW


LOWPRI = 0x00004000 if os.name == "nt" else 0  # BELOW_NORMAL priority; child programs (ffmpeg) inherit it


ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


PROG = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")


SPEED_RE = re.compile(r"\bat\s+([\d.]+\s*[KMGT]?i?B/s)")     # captured on its own: it used to be skipped


ETA_RE = re.compile(r"\bETA\s+(\S+)")


FORMATS_RE = re.compile(r"Downloading\s+\d+\s+format\(s\):\s*(\S+)")   # e.g. "137+140" = video + audio


AUDIO_EXT = {"m4a", "mp3", "opus", "ogg", "aac", "flac", "wav", "weba"}


DEST = re.compile(r'(?:Destination:\s*|Merging formats into\s+)(.+?)\s*$')


ALREADY = re.compile(r"\[download\]\s+(.+?) has already been downloaded")


SIZE_RE = re.compile(r"\bof\s+(~)?\s*([\d.]+)\s*([KMGT]?i?B)\b")                # "of ~ 120.50MiB" (~ = only an estimate)


UNK_RE = re.compile(r"\[download\]\s+([\d.]+)\s*([KMGT]?i?B)\s+(?:at|in)\b")   # live streams: size so far, no total


RESUME_RE = re.compile(r"Resuming download at byte\s+(\d+)")
ARCHIVED_RE = re.compile(r"has already been recorded in (?:the )?archive", re.I)   # yt-dlp skipped it: it is in the archive
BAR_W = 14                                                    # width of the little text progress bar


# Browser extension bridge: the helper (Browser-Integration\\bridge.py) drops small request files into "inbox",
# the app answers lookups in "lookups" and publishes its state in status.json / info.json.
BRIDGE_DIR = os.path.join(APP_DIR, "browser-queue")


INBOX_DIR = os.path.join(BRIDGE_DIR, "inbox")


LOOKUP_DIR = os.path.join(BRIDGE_DIR, "lookups")


STATUS_FILE = os.path.join(BRIDGE_DIR, "status.json")


INFO_FILE = os.path.join(BRIDGE_DIR, "info.json")


BRIDGE_BIG_BATCH = 15                  # a batch bigger than this always asks first


USAGE_FILE = os.path.join(APP_DIR, "usage.json")     # hour-by-hour bandwidth history


HISTORY_DAYS = 365                                   # hourly detail is kept this long (the all-time total is kept forever)


# Focus mode + safety nets
FOCUS_STALL_SECS = 120                 # a focused download that is silent this long gives the focus up


BOOST_CONNECTIONS = "8"                # parallel fragment connections for the focused download


DISK_FLOOR = 512 * 1024 ** 2           # below this much free space, downloads pause by themselves


DISK_RESUME = 768 * 1024 ** 2          # ...and carry on once this much is free again


# --------------------------------------------------------------------------
# Default "codes" (yt-dlp argument sets). Users can add / edit / delete them.
# Each MP3 code ends up with ONLY an .mp3 ; each MP4 code ends up with ONLY .mp4
# --------------------------------------------------------------------------
MP4_TAIL = "--merge-output-format mp4 --remux-video mp4"


DEFAULT_PRESETS = {
    "MP3": [
        {"name": "Best quality (VBR)", "args": "-f ba/b -x --audio-format mp3 --audio-quality 0"},
        {"name": "320 kbps", "args": "-f ba/b -x --audio-format mp3 --audio-quality 320K"},
        {"name": "192 kbps", "args": "-f ba/b -x --audio-format mp3 --audio-quality 192K"},
        {"name": "128 kbps", "args": "-f ba/b -x --audio-format mp3 --audio-quality 128K"},
        {"name": "Best + cover art & tags",
         "args": "-f ba/b -x --audio-format mp3 --audio-quality 0 --embed-metadata "
                 "--embed-thumbnail --convert-thumbnails jpg"},
    ],
    "MP4": [
        {"name": "Best compatible (H.264 + AAC)",
         "args": "-f bv*+ba/b -S vcodec:h264,res,acodec:m4a " + MP4_TAIL},
        {"name": "Best resolution (up to 8K)",
         "args": "-f bv*+ba/b -S res,vcodec:h264,acodec:m4a " + MP4_TAIL},
        {"name": "1080p", "args": '-f "bv*[height<=1080]+ba/b[height<=1080]" -S vcodec:h264,res,acodec:m4a ' + MP4_TAIL},
        {"name": "720p", "args": '-f "bv*[height<=720]+ba/b[height<=720]" -S vcodec:h264,res,acodec:m4a ' + MP4_TAIL},
        {"name": "480p", "args": '-f "bv*[height<=480]+ba/b[height<=480]" -S vcodec:h264,res,acodec:m4a ' + MP4_TAIL},
        {"name": "360p", "args": '-f "bv*[height<=360]+ba/b[height<=360]" -S vcodec:h264,res,acodec:m4a ' + MP4_TAIL},
    ],
    "MKV": [
        {"name": "Best quality", "args": "-f bv*+ba/b --merge-output-format mkv --remux-video mkv"},
        {"name": "1080p", "args": '-f "bv*[height<=1080]+ba/b[height<=1080]" --merge-output-format mkv --remux-video mkv'},
    ],
}


DEFAULT_SETTINGS = {
    "out_dir": os.path.join(APP_DIR, "Downloads"),
    "max_parallel": 3,
    "cookies": "none",
    "playlist": False,
    "extras": [],             # optional extras ticked on the main screen (see EXTRAS)
    "fallback_standard": True,    # a failed download is retried once with the Standard code
    "category": "MP3",
    "code": "",
    "recent_dirs": [],
    "ask_each_time": False,
    "verify_files": True,
    "deep_check": False,
    "polite": True,           # downloads run at low priority so other apps stay smooth
    "disk_guard": True,       # pause downloads when the save drive is almost full
    "focus_boost": True,      # focused download uses extra connections
    "allow_local_links": False,   # links from the browser may NOT point at this PC / the local network
    "video_id_in_name": True,     # file names end in [video id] so two videos with the same title never collide
    "use_archive": False,         # skip videos that were downloaded before (needs download-archive.txt)
    "debug_log": False,           # also write detailed (DEBUG) lines to app.log
    # the Dashboard tab remembers how it was left
    "dash_range": "Last 30 days", "dash_grain": "Auto", "dash_metric": "Data size", "dash_top": 6,
    "dash_compare": True, "dash_from": "", "dash_to": "", "dash_anim": True,
    "check_app_updates": True,    # look for a newer version of this app once a day (only if update-config.json is set up)
    # look of the app (chosen in the "Appearance" window; read once when the app starts)
    "theme": "Tony Stark",
    "look_rev": 3,               # which default look this file was saved under (see upgrade_look)
    "ui_font": "Consolas", "ui_size": 9,         # buttons, labels, lists
    "text_font": "Consolas", "text_size": 9,     # link box, logs, details
    "title_font": "Consolas", "title_size": 20,  # the logo in the header
}


LOOK_REV = DEFAULT_SETTINGS["look_rev"]
OLD_DEFAULT_THEME = "Cyberpunk"


def upgrade_look(raw):
    """Settings saved before the Tony Stark look was the default (no look_rev yet) and still on the old default theme
    move to the new default ONCE; any other theme the person picked is left alone. Returns a new dict."""
    raw = dict(raw) if isinstance(raw, dict) else {}
    rev = raw.get("look_rev")
    if not isinstance(rev, int) or rev < LOOK_REV:
        if raw.get("theme", OLD_DEFAULT_THEME) == OLD_DEFAULT_THEME:
            raw["theme"] = DEFAULT_SETTINGS["theme"]
        raw["look_rev"] = LOOK_REV
    if not isinstance(rev, int) or rev < 3:                    # look 3: smaller text. Only sizes still on the old defaults move.
        for key, old, new in (("ui_size", 10, 9), ("text_size", 10, 9), ("title_size", 26, 20)):
            if raw.get(key, old) == old:
                raw[key] = new
    return raw


BROWSERS = ["none", "chrome", "edge", "firefox", "brave", "opera", "vivaldi"]


# File names: the title is cut at 120 characters so the full path stays under Windows' 260-character limit, and
# (optionally) the video id is appended so two different videos with the same title never overwrite each other.
OUTPUT_TEMPLATE = "%(title).120s.%(ext)s"


OUTPUT_TEMPLATE_ID = "%(title).120s [%(id).40s].%(ext)s"


ID_SUFFIX = re.compile(r"\s\[[^\[\]]{1,40}\]$")


# Download resilience. These come BEFORE a code's own arguments, so a code can still override any of them.
#   retries / fragment retries: a dropped connection is retried with growing pauses (1s, 2s, 4s ... up to 30s)
#   socket timeout: a connection that goes silent for 30 s counts as failed (and is retried) instead of hanging
RESILIENCE_ARGS = ["--retries", "10", "--fragment-retries", "10", "--file-access-retries", "5",
                   "--extractor-retries", "3", "--socket-timeout", "30",
                   "--retry-sleep", "http:exp=1:30", "--retry-sleep", "fragment:exp=1:30",
                   "--retry-sleep", "extractor:exp=1:30"]


ALLOW_LOCAL_LINKS = [False]                    # mirrors the 'allow local-network links' setting (read by worker threads)


RATE_LIMIT_RX = re.compile(r"HTTP Error 429|Too Many Requests|\b429\b.{0,40}(?:rate|too many)", re.I)


RATE_WAIT_START, RATE_WAIT_MAX = 60, 600      # seconds new downloads wait after a 429; doubles while it keeps happening


AUTO_RETRIES = 2                               # automatic restarts of a failed browser download before it stays Failed
MAX_PER_SITE = 2                               # downloads running at the same time from ONE site (more gets you refused)
START_GAP = 1.5                                # seconds between two download starts, so they do not hit a site together
RATE_SLOW_SECS = 900                           # ...and only ONE download runs at a time for this long afterwards
