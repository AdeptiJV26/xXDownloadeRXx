"""Fetching video info and verifying finished files with ffprobe/ffmpeg."""
import json
import os
import subprocess
import time

from dlp.constants import ANSI, APP_DIR, BIN_DIR, FFMPEG, FFPROBE, LOWPRI, NOWIN, YTDLP
from dlp.process import kill_tree, make_env
from dlp.sites import site_args
from dlp.util import fmt_dur, fmt_size, short_text


def fetch_info(url, playlist, cookies, procs, timeout=150):
    """Ask yt-dlp about a link WITHOUT downloading. Returns (data, error_text)."""
    cmd = [YTDLP, "--ffmpeg-location", BIN_DIR, "--encoding", "utf-8", "-J", "--no-warnings", "--flat-playlist",
           "--yes-playlist" if playlist else "--no-playlist"]
    if cookies and cookies != "none":
        cmd += ["--cookies-from-browser", cookies]
    cmd += site_args(url)
    cmd.append(url)
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                             text=True, encoding="utf-8", errors="replace", env=make_env(),
                             cwd=APP_DIR, creationflags=NOWIN)
    except OSError as e:
        return None, f"Could not start the download: {e}"
    procs.append(p)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(p)
        try:
            p.communicate(timeout=10)
        except Exception:
            pass
        return None, f"yt-dlp did not answer within {timeout} seconds."
    if p.returncode != 0 or not out.strip():
        lines = [ANSI.sub("", ln).strip() for ln in (err or "").splitlines() if ln.strip()]
        errs = [ln for ln in lines if ln.upper().startswith("ERROR")] or lines
        return None, "\n".join(errs) or f"yt-dlp exited with code {p.returncode}"
    try:
        return json.loads(out), ""
    except ValueError as e:
        return None, f"Could not read yt-dlp's answer: {e}"


# --------------------------------------------------------------------------
# checking finished files (ffprobe, optional full decode with ffmpeg)
# --------------------------------------------------------------------------
def _run_capture(cmd, job=None, timeout=120):
    """Run a helper program and return (returncode, stdout, stderr).
    Stops early when the job is cancelled or the time limit passes (returncode None)."""
    polite = LOWPRI if (job is None or getattr(job, "polite", True)) else 0
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                         text=True, encoding="utf-8", errors="replace", env=make_env(),
                         cwd=APP_DIR, creationflags=NOWIN | polite)
    if job is not None:
        job.proc = p
    deadline = time.time() + timeout
    while True:
        try:
            out, err = p.communicate(timeout=1)
            return p.returncode, out or "", err or ""
        except subprocess.TimeoutExpired:
            if (job is not None and job.cancel_flag) or time.time() > deadline:
                kill_tree(p)
                try:
                    out, err = p.communicate(timeout=10)
                except Exception:
                    out = err = ""
                return None, out or "", err or ""


def verify_media(path, audio_only, expect_dur=None, want_res=None, deep=False, job=None):
    """Check one finished file. Returns (level, summary, issues);
    level is ok / warn / bad and issues is a list of (level, text) with level ok/info/warn/bad."""
    name = os.path.basename(path)
    if not os.path.isfile(path):
        return "bad", "missing", [("bad", f"File not found: {path}")]
    size = os.path.getsize(path)
    if size <= 0:
        return "bad", "empty", [("bad", f"{name} is empty (0 bytes)")]
    if not os.path.exists(FFPROBE):
        return "ok", f"{fmt_size(size)} (not checked - ffprobe is missing)", []
    try:
        rc, out, err = _run_capture([FFPROBE, "-v", "error", "-print_format", "json",
                                     "-show_format", "-show_streams", path], job, 90)
    except OSError as e:
        return "ok", f"{fmt_size(size)} (not checked: {e})", []
    if rc is None:
        return "ok", f"{fmt_size(size)} (check interrupted)", []
    if rc != 0:
        why = short_text(err or out, 300) or f"ffprobe exit code {rc}"
        return "bad", "unreadable", [("bad", f"{name} cannot be read: {why}")]
    try:
        info = json.loads(out)
    except ValueError:
        return "bad", "unreadable", [("bad", f"{name}: ffprobe gave no usable answer")]

    streams = info.get("streams") or []
    vids = [s for s in streams if s.get("codec_type") == "video"
            and not (s.get("disposition") or {}).get("attached_pic")]      # ignore cover art
    auds = [s for s in streams if s.get("codec_type") == "audio"]

    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0

    dur = num((info.get("format") or {}).get("duration"))
    bits = []
    if vids:
        v = vids[0]
        bits.append(f"{v.get('width', '?')}x{v.get('height', '?')} {v.get('codec_name', '?')}")
    if auds:
        bits.append(auds[0].get("codec_name", "?"))
    if dur:
        bits.append(fmt_dur(dur))
    bits.append(fmt_size(size))
    summary = " \u00b7 ".join(bits)

    issues = []
    if err.strip():
        issues.append(("warn", "ffprobe reported: " + short_text(err, 200)))
    if audio_only:
        if not auds:
            issues.append(("bad", "No audio track in the file"))
    else:
        if not vids and not auds:
            issues.append(("bad", "The file has no video or audio"))
        elif not vids:
            issues.append(("warn", "Only an audio track - no video"))
        elif not auds:
            issues.append(("warn", "No audio track - the video is silent"))
    if (vids or auds) and dur < 1:
        issues.append(("bad", "Zero length"))
    if expect_dur and dur and dur < float(expect_dur) * 0.9 - 2:
        issues.append(("bad", f"Shorter than expected ({fmt_dur(dur)} instead of {fmt_dur(expect_dur)})"))
    vd, ad = num(vids[0].get("duration")) if vids else 0, num(auds[0].get("duration")) if auds else 0
    if vd and ad and abs(vd - ad) > max(5.0, 0.03 * max(vd, ad)):
        issues.append(("warn", f"Video ({fmt_dur(vd)}) and audio ({fmt_dur(ad)}) lengths differ"))
    if want_res and vids:
        w, h = vids[0].get("width") or 0, vids[0].get("height") or 0
        got = min(w, h) if (w and h) else (w or h)
        if got and got < want_res:
            issues.append(("info", f"Got {got}p - {want_res}p is not available for this video"))
    if deep and not any(lv == "bad" for lv, _ in issues) and os.path.exists(FFMPEG):
        rc2, _o, err2 = _run_capture([FFMPEG, "-v", "error", "-xerror", "-nostdin", "-i", path,
                                      "-f", "null", "-"], job, 3600)
        if rc2 is not None and (rc2 != 0 or err2.strip()):
            issues.append(("bad", "Decoding error: " + (short_text(err2, 250) or f"ffmpeg exit code {rc2}")))
    worst = "bad" if any(lv == "bad" for lv, _ in issues) else (
        "warn" if any(lv == "warn" for lv, _ in issues) else "ok")
    return worst, summary, issues
