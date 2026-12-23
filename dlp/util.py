"""Small helpers: JSON read/write, size and duration formatting, text shortening."""
import json
import os
import re
from copy import deepcopy

from dlp.constants import ID_SUFFIX


def strip_id_suffix(name):
    """Title without the ' [video id]' that the file name carries."""
    return ID_SUFFIX.sub("", name or "")


def norm_url(url):
    """A link in a form that is the same for the same video: no #fragment, no trailing slash, lower-case host,
    and the tracking-only bits of common video links dropped (so '...watch?v=ID&t=30s' equals '...watch?v=ID')."""
    from urllib.parse import parse_qsl, urlencode, urlsplit
    u = str(url or "").strip()
    try:
        p = urlsplit(u)
    except ValueError:
        return u
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = p.path.rstrip("/")
    q = parse_qsl(p.query, keep_blank_values=False)
    if host in ("youtube.com", "m.youtube.com", "music.youtube.com") and path == "/watch":
        keep = [(k, v) for k, v in q if k in ("v", "list")]
    elif host == "youtu.be":
        keep, path = [], "/" + path.lstrip("/")
    else:
        drop = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid", "t", "si", "feature"}
        keep = [(k, v) for k, v in q if k.lower() not in drop]
    return f"{p.scheme.lower()}://{host}{path}" + ("?" + urlencode(keep) if keep else "")


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return deepcopy(default)


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def fmt_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0


def fmt_rate(bps):
    return fmt_size(bps or 0) + "/s"


def parse_size(num, unit):
    """yt-dlp size text ('120.50', 'MiB') -> bytes. MiB/GiB are binary, a plain MB/GB would be decimal."""
    try:
        n = float(num)
    except (TypeError, ValueError):
        return 0
    prefix = unit[:1] if unit[:1] in ("K", "M", "G", "T") else ""
    base = 1024 if "i" in unit else 1000
    return int(n * base ** ("KMGT".find(prefix) + 1)) if prefix else int(n)


def short_text(text, n=90):
    one = " ".join(str(text).split())
    return one if len(one) <= n else one[:n - 1] + "\u2026"


def fmt_dur(sec):
    try:
        sec = int(round(float(sec)))
    except (TypeError, ValueError):
        return ""
    if sec <= 0:
        return ""
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def parse_speed(text):
    """yt-dlp speed text such as '5.20MiB/s' -> bytes per second (0 if unknown)."""
    m = re.match(r"\s*([\d.]+)\s*([KMGT]?)(i?)B/s", text or "")
    if not m:
        return 0.0
    base = 1024 if m.group(3) else 1000
    return float(m.group(1)) * base ** ("KMGT".find(m.group(2)) + 1 if m.group(2) else 0)
