"""Quality/format options, size estimates and parsing of yt-dlp's info JSON."""
import re


# --------------------------------------------------------------------------
# quality choices ("Highest possible" is always the first option)
# --------------------------------------------------------------------------
STD_HEIGHTS = [2160, 1440, 1080, 720, 480, 360]


STD_ABR = [320, 256, 192, 128]


def video_options(heights=None, top_label=""):
    hs = sorted(set(heights or STD_HEIGHTS), reverse=True)
    first = "Highest possible" + (f" ({top_label})" if top_label else "")
    return ([{"kind": "video", "res": None, "label": first}]
            + [{"kind": "video", "res": h, "label": f"{h}p"} for h in hs])


def audio_options(top_label=""):
    first = "Highest possible" + (f" ({top_label})" if top_label else "")
    return ([{"kind": "audio", "abr": None, "label": first}]
            + [{"kind": "audio", "abr": k, "label": f"{k} kbps"} for k in STD_ABR])


def quality_short(q):
    if not q:
        return ""
    if q.get("kind") == "audio":
        return "Highest" if not q.get("abr") else f"{q['abr']}k"
    return "Highest" if not q.get("res") else f"{q['res']}p"


def pick_option(opts, label):
    """Index in opts that matches a quality label chosen for many rows at once.
    A resolution this video does not have falls back to the best one below it
    (or the lowest it has)."""
    if not opts or label.startswith("Highest"):
        return 0
    try:
        want = int(label.split()[0].rstrip("p"))
    except (ValueError, IndexError):
        return 0
    if opts[0].get("kind") == "audio":
        for i, o in enumerate(opts):
            if o.get("abr") == want:
                return i
        return 0
    below = [i for i, o in enumerate(opts) if o.get("res") and o["res"] <= want]
    if below:
        return max(below, key=lambda i: opts[i]["res"])
    withres = [i for i, o in enumerate(opts) if o.get("res")]
    return min(withres, key=lambda i: opts[i]["res"]) if withres else 0


def apply_quality(tokens, q):
    """Swap the quality part of a code's arguments for the person's choice."""
    if not q:
        return list(tokens)
    audio = q.get("kind") == "audio"
    drop = {"--audio-quality"} if audio else {"-f", "--format", "-S", "--format-sort"}
    drop_eq = ("--audio-quality=",) if audio else ("--format=", "--format-sort=")
    out, i = [], 0
    while i < len(tokens):
        t = tokens[i]
        if t in drop:
            i += 2
            continue
        if t.startswith(drop_eq):
            i += 1
            continue
        out.append(t)
        i += 1
    if audio:
        out += ["--audio-quality", "0" if not q.get("abr") else f"{int(q['abr'])}K"]
    else:
        res = q.get("res")
        sort = "res" + (f":{int(res)}" if res else "") + ",fps"
        if any("mp4" in t.lower() for t in tokens):
            sort += ",vcodec:h264,acodec:m4a"      # same tie-breakers as the built-in MP4 codes
        out += ["-f", "bv*+ba/b", "-S", sort]
    return out


def _fsize(f, dur):
    n = f.get("filesize") or f.get("filesize_approx")
    if n:
        return int(n)
    tbr = f.get("tbr") or ((f.get("vbr") or 0) + (f.get("abr") or 0))
    return int(tbr * 1000 / 8 * dur) if (tbr and dur) else 0


def estimate_bytes(data, opt):
    """About how many bytes the chosen quality will download (0 = cannot tell). Used to show a size before the
    download starts; the real size replaces it as soon as yt-dlp reports it."""
    try:
        fmts = [f for f in (data.get("formats") or []) if isinstance(f, dict)]
        dur = data.get("duration") or 0
        vids = [f for f in fmts if f.get("vcodec") not in (None, "none") and (f.get("height") or f.get("width"))]
        auds = [f for f in fmts if f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")]
        best_a = max(auds, key=lambda f: (f.get("abr") or f.get("tbr") or 0), default=None)
        if opt.get("kind") == "audio":
            return _fsize(best_a, dur) if best_a else 0

        def res(f):
            w, h = f.get("width") or 0, f.get("height") or 0
            return min(w, h) if (w and h) else (w or h)
        want = opt.get("res")
        pool = [f for f in vids if not want or res(f) <= want] or vids
        if not pool:
            return 0
        v = max(pool, key=lambda f: (res(f), f.get("fps") or 0, f.get("tbr") or 0))
        size = _fsize(v, dur)
        if v.get("acodec") in (None, "none") and best_a:      # video-only stream: the sound is a second download
            size += _fsize(best_a, dur)
        return size
    except Exception:
        return 0


def parse_info(url, data, kind):
    """Turn yt-dlp's -J answer into preview rows (one per video)."""
    rows = []
    if not isinstance(data, dict):
        return rows
    if data.get("_type") == "playlist" or "entries" in data:
        src = data.get("title") or "playlist"
        for e in (data.get("entries") or []):
            if not isinstance(e, dict):
                continue
            eu = e.get("webpage_url") or e.get("url") or ""
            if not re.match(r"https?://", str(eu), re.I):
                continue
            rows.append({"url": eu, "title": e.get("title") or eu, "duration": e.get("duration"),
                         "source": src, "error": "", "note": "",
                         "opts": video_options() if kind == "video" else audio_options()})
        return rows
    best, heights, abr = (0, 0), set(), 0
    for f in data.get("formats") or []:
        vc, ac = f.get("vcodec"), f.get("acodec")
        w, h = f.get("width") or 0, f.get("height") or 0
        if vc != "none" and (w or h):
            res = min(w, h) if (w and h) else (w or h)
            heights.add(int(res))
            fps = f.get("fps") or 0
            if (res, fps) > best:
                best = (int(res), fps)
        elif vc == "none" and ac not in (None, "none"):
            abr = max(abr, f.get("abr") or 0)
    if kind == "video":
        top = ""
        if best[0]:
            top = f"{best[0]}p" + (str(int(best[1])) if best[1] and best[1] > 30 else "")
        opts = video_options(heights or None, top)
    else:
        opts = audio_options(f"source ~{int(abr)} kbps" if abr else "")
    note = "Live stream - it may not finish" if data.get("is_live") else ""
    for o in opts:
        o["est"] = estimate_bytes(data, o) or None          # expected download size, shown before it starts
    rows.append({"url": url, "title": data.get("title") or url, "duration": data.get("duration"),
                 "source": data.get("uploader") or data.get("extractor_key") or "",
                 "error": "", "note": note, "opts": opts})
    return rows
