#!/usr/bin/env python3
"""
Windows-DLP browser helper (standard library only).

Two ways in:
  * Native Messaging  - Chrome / Edge / Brave start this program for the extension and talk over stdin/stdout.
                        Only the extension ID listed in the host manifest is allowed to start it.
  * windlp:// links   - Windows runs this program with the link as its argument (fallback without the extension).

Either way it only drops a small request file into browser-queue/inbox. The app reads that folder itself,
so no network port is opened anywhere. Only http and https links are accepted, and links that point at this PC or
the local network are refused unless the person allowed them in the app (see ../urlpolicy.py).
"""
import json
import os
import struct
import subprocess
import sys
import time
import uuid
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)          # found from this file's own location, so renaming/moving the folder is safe
sys.path.insert(0, APP_DIR)
try:
    from urlpolicy import check_link
except Exception:                         # noqa: BLE001 - without the rules file nothing is accepted (fail closed)
    def check_link(url, allow_local=False):
        return "", "urlpolicy.py is missing - extract the whole zip again"
SETTINGS = os.path.join(APP_DIR, "settings.json")
RATE_FILE = os.path.join(APP_DIR, "browser-queue", "protocol-rate.json")
PROTOCOL_MAX_PER_MIN = 5                 # windlp:// links any web page can fire: at most this many a minute
INBOX_MAX_PENDING = 25
DATA = os.path.join(APP_DIR, "browser-queue")
INBOX = os.path.join(DATA, "inbox")
LOOKUPS = os.path.join(DATA, "lookups")
STATUS = os.path.join(DATA, "status.json")
INFO = os.path.join(DATA, "info.json")
LAUNCH_LOCK = os.path.join(DATA, "launching.lock")
NOWIN = 0x08000000 if os.name == "nt" else 0
DETACHED = (0x00000008 | 0x00000200) if os.name == "nt" else 0
MAX_ITEMS = 200
KINDS = ("page", "webpage", "embed", "media", "stream", "link", "tab")      # what the extension says each link is


def allow_local():
    """The person's 'Allow local-network links from the browser' choice (default: off)."""
    try:
        with open(SETTINGS, "r", encoding="utf-8") as f:
            return bool(json.load(f).get("allow_local_links"))
    except (OSError, ValueError, AttributeError):
        return False


def ok_url(u, local=None):
    return check_link(u, allow_local() if local is None else local)[0]


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def app_running():
    st = read_json(STATUS)
    return isinstance(st, dict) and time.time() - float(st.get("ts") or 0) < 8


def launch_app():
    """Start the app when it is not running. Returns True when a start was attempted."""
    try:
        if time.time() - os.path.getmtime(LAUNCH_LOCK) < 40:
            return False                       # a start is already under way
    except OSError:
        pass
    os.makedirs(DATA, exist_ok=True)
    try:
        with open(LAUNCH_LOCK, "w") as f:
            f.write(str(time.time()))
    except OSError:
        pass
    pyw = os.path.join(APP_DIR, "python", "pythonw.exe")
    try:
        if os.path.exists(pyw):
            subprocess.Popen([pyw, os.path.join(APP_DIR, "app.py")], cwd=APP_DIR, creationflags=DETACHED | NOWIN,
                             close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(["cmd", "/c", os.path.join(APP_DIR, "START.bat")], cwd=APP_DIR,
                             creationflags=NOWIN, close_fds=True)
        return True
    except OSError:
        return False


def drop(req):
    """Write one request file atomically (the app never sees a half-written file)."""
    os.makedirs(INBOX, exist_ok=True)
    req["ts"] = time.time()
    name = f"{int(time.time() * 1000):013d}-{uuid.uuid4().hex[:8]}"
    tmp = os.path.join(INBOX, name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(req, f)
    os.replace(tmp, os.path.join(INBOX, name + ".json"))


def clean_items(raw, why=None):
    """Keep the acceptable links. `why`, when given, is a list that receives the reason for the first refusal."""
    items, seen = [], set()
    rejected = 0
    local = allow_local()
    for it in (raw if isinstance(raw, list) else [])[:MAX_ITEMS]:
        if isinstance(it, str):
            it = {"url": it}
        if not isinstance(it, dict):
            rejected += 1
            continue
        url, reason = check_link(it.get("url"), local)
        if not url:
            rejected += 1
            if why is not None and reason and not why:
                why.append(reason)
            continue
        if url in seen:
            continue
        seen.add(url)
        kind = str(it.get("kind") or "")
        items.append({"url": url, "referer": ok_url(it.get("referer"), local),
                      "title": str(it.get("title") or "")[:200], "playlist": bool(it.get("playlist")),
                      "kind": kind if kind in KINDS else ""})
    return items, rejected


def handle(msg):
    cmd = msg.get("cmd") if isinstance(msg, dict) else None
    running = app_running()
    if cmd == "hello":
        return {"ok": True, "running": running, "version": 1}
    if cmd == "info":
        info = read_json(INFO) or {}
        return {"ok": True, "running": running, "info": info}
    if cmd == "status":
        st = read_json(STATUS) or {}
        return {"ok": True, "running": running, "jobs": st.get("jobs", []) if running else []}
    if cmd == "add":
        why = []
        items, rejected = clean_items(msg.get("items"), why)
        if not items:
            detail = f" ({why[0]})" if why else ""
            return {"ok": False, "error": "No acceptable links to send" + detail + ".", "rejected": rejected}
        drop({"op": "add", "source": "extension", "items": items,
              "category": str(msg.get("category") or ""), "code": str(msg.get("code") or "")})
        launched = launch_app() if not running else False
        return {"ok": True, "queued": len(items), "rejected": rejected, "running": running, "launched": launched}
    if cmd == "lookup":
        url, reason = check_link(msg.get("url"), allow_local())
        if not url:
            return {"ok": False, "error": "Link not accepted: " + (reason or "not an http(s) link") + "."}
        if not running:
            return {"ok": False, "error": "The app is not running. Send the link once to start it, then check again."}
        rid = uuid.uuid4().hex
        drop({"op": "lookup", "id": rid, "url": url, "playlist": bool(msg.get("playlist")),
              "category": str(msg.get("category") or "")})
        return {"ok": True, "id": rid}
    if cmd == "result":
        rid = "".join(c for c in str(msg.get("id") or "") if c in "0123456789abcdef")[:32]
        res = read_json(os.path.join(LOOKUPS, rid + ".json")) if rid else None
        return {"ok": True, "pending": True} if res is None else {"ok": True, "pending": False, "result": res}
    return {"ok": False, "error": "Unknown command."}


def native_loop():
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    while True:
        head = stdin.read(4)
        if len(head) < 4:
            return
        size = struct.unpack("<I", head)[0]
        if size > 8 * 1024 * 1024:
            return
        try:
            msg = json.loads(stdin.read(size).decode("utf-8"))
        except ValueError:
            msg = None
        try:
            reply = handle(msg)
        except Exception as e:                                   # never crash the pipe
            reply = {"ok": False, "error": f"Helper error: {e}"}
        if isinstance(msg, dict) and "req" in msg:
            reply["req"] = msg["req"]
        data = json.dumps(reply).encode("utf-8")
        stdout.write(struct.pack("<I", len(data)) + data)
        stdout.flush()


def protocol_allowed():
    """Any web page can fire a windlp:// link, so the number of them is limited: at most PROTOCOL_MAX_PER_MIN a
    minute, and none while many requests are already waiting for the app."""
    now = time.time()
    try:
        if len([n for n in os.listdir(INBOX) if n.endswith(".json")]) >= INBOX_MAX_PENDING:
            return False
    except OSError:
        pass
    stamps = read_json(RATE_FILE)
    stamps = [t for t in (stamps if isinstance(stamps, list) else []) if isinstance(t, (int, float)) and now - t < 60]
    if len(stamps) >= PROTOCOL_MAX_PER_MIN:
        return False
    stamps.append(now)
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(RATE_FILE, "w", encoding="utf-8") as f:
            json.dump(stamps, f)
    except OSError:
        pass
    return True


def protocol(link):
    """windlp://add?url=...&url=...&kind=MP3&code=Name&playlist=1&referer=..."""
    if not protocol_allowed():
        return
    q = parse_qs(urlparse(link).query)
    items, _ = clean_items([{"url": u, "referer": (q.get("referer") or [""])[0],
                             "playlist": (q.get("playlist") or ["0"])[0] in ("1", "true")}
                            for u in q.get("url", [])[:50]])
    if not items:
        return
    kind = (q.get("kind") or [""])[0].upper()
    drop({"op": "add", "source": "link", "items": items,          # the app always asks before adding these
          "category": kind if kind in ("MP3", "MP4", "MKV") else "", "code": (q.get("code") or [""])[0][:100]})
    if not app_running():
        launch_app()


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg.lower().startswith("windlp:"):
        protocol(arg)
    else:
        native_loop()
