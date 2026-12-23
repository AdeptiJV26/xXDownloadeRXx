"""The Job class: one download, its yt-dlp process, progress parsing, retries and verification."""
import itertools
import os
import re
import subprocess
import threading
import time
from urllib.parse import urlparse

from dlp.optional import urlpolicy
from dlp.args import (
    active_extras, blocked_flags, BLOCKED_WHY, clean_args, expected_ext, extra_args, EXTRA_LABEL,
    is_audio_args, split_args, standard_args,
)
from dlp.constants import (
    ALLOW_LOCAL_LINKS, ALREADY, ANSI, APP_DIR, ARCHIVED_RE, AUDIO_EXT, BAR_W, BIN_DIR, BOOST_CONNECTIONS, DEST, ETA_RE,
    FORMATS_RE, LOWPRI, NOWIN, OUTPUT_TEMPLATE, OUTPUT_TEMPLATE_ID, PROG, RATE_LIMIT_RX,
    RESILIENCE_ARGS, RESUME_RE, SIZE_RE, SPEED_RE, UNK_RE, YTDLP,
)
from dlp.formats import apply_quality, quality_short
from dlp.log import get_logger
from dlp.probe import verify_media
from dlp.process import kill_tree, make_env, NO_AUTORETRY_RX, NO_FALLBACK_RX, resolve_path
from dlp.settings import from_portable, to_portable
from dlp.sites import error_hints, site_args, site_hints, site_label
from dlp.usage import USAGE
from dlp.util import fmt_dur, fmt_rate, fmt_size, parse_size, parse_speed, short_text, strip_id_suffix

log = get_logger(__name__)


class Job:
    _counter = itertools.count(1)

    def __init__(self, url, category, code, args, outdir, playlist, cookies,
                 quality=None, expect_duration=None, title=None, jid=None, referer="", extras=None):
        self.referer = referer or ""            # sent as --referer (browser extension passes the page address)
        self.id = jid if jid is not None else next(Job._counter)
        self.url, self.category, self.code, self.args = url, category, code, args
        self.outdir, self.playlist, self.cookies = outdir, playlist, cookies
        self.quality = quality                  # None = whatever the code says
        self.expect_duration = expect_duration  # seconds, known when the link was previewed
        self.expect = expected_ext(args)
        self.title = title or url
        self.site = site_label(url)             # for the per-site bandwidth breakdown
        self.name_with_id = True                # file names end in [video id] (setting; set by the app before each start)
        self.browser = False                    # the link came from a web page / the extension (stricter link rules)
        self.rate_hit = False                   # the site answered 429 (too many requests) during this run
        self.verify, self.deep = True, False    # set by the app before each start
        self.polite, self.boost = True, False   # ditto: low priority / extra connections (focus)
        self.extras = list(extras or [])        # optional extras ticked when the link was added (see EXTRAS)
        self.fallback = True                    # retry once with the Standard code when the first try fails (setting)
        self.archive = ""                       # path of the download archive when "skip videos I already have" is on
        self.on_standard, self.first_error = False, ""   # True = running with the Standard code instead of the chosen one
        self.auto_tries = 0                     # automatic restarts used so far (links sent from the browser; see auto_retry_ok)
        self.not_before = 0.0                   # monotonic time before which the app must not start this job
        self.auto_pending = False               # an automatic restart is waiting for not_before
        self.reset()

    def format_label(self):
        """The full description (used where there is room: the resume dialog, tooltips)."""
        label = f"{self.category} | {self.code}"
        if self.quality:
            label += " | " + quality_short(self.quality)
        if self.on_standard:
            label += " | Standard"
        else:
            ex = active_extras(self.extras, is_audio_args(self.args))
            if ex:
                label += " + " + ", ".join(EXTRA_LABEL[k] for k in ex)
        return label

    def format_short(self):
        """What fits in the FORMAT column: 'MP4 1080p', plus '+2' when extras are on and 'Std' after a fallback.
        The code name and the extras are in format_tip() on hover."""
        label = self.category
        q = quality_short(self.quality) if self.quality else ""
        if q:
            label += " " + q
        if self.on_standard:
            label += " (Std)"
        else:
            n = len(active_extras(self.extras, is_audio_args(self.args)))
            if n:
                label += f" +{n}"
        return label

    def to_dict(self):
        return {"id": self.id, "url": self.url, "category": self.category, "code": self.code,
                "args": self.args, "outdir": to_portable(self.outdir), "playlist": self.playlist,
                "cookies": self.cookies, "quality": self.quality, "expect_duration": self.expect_duration,
                "title": self.title, "state": self.state, "status": self.status, "pct": self.pct,
                "shown": round(self.shown, 1), "files": [to_portable(f) for f in self.files[-50:]], "error": self.error,
                "errors": self.errors[-50:], "warnings": self.warnings[-30:], "rc": self.rc,
                "check_level": self.check_level, "check_notes": [list(n) for n in self.check_notes[-40:]],
                "fresh": self.fresh, "log": self.log[-60:],
                "parts": [[p["label"], p["pct"], round(p["shown"], 1), p.get("total", 0), p.get("done", 0),
                           bool(p.get("est"))] for p in self.parts],
                "net_bytes": self.net_bytes, "net_secs": round(self.net_secs, 1), "peak": int(self.peak),
                "out_bytes": self.out_bytes, "referer": self.referer, "browser": self.browser,
                "extras": self.extras, "on_standard": self.on_standard, "first_error": self.first_error}

    @classmethod
    def from_dict(cls, d):
        j = cls(d["url"], d.get("category", ""), d.get("code", ""), d.get("args", ""), from_portable(d.get("outdir", "")),
                bool(d.get("playlist")), d.get("cookies", "none"), quality=d.get("quality"),
                expect_duration=d.get("expect_duration"), title=d.get("title"), jid=int(d["id"]),
                referer=d.get("referer", ""),
                extras=[k for k in (d.get("extras") or []) if k in EXTRA_LABEL])
        j.on_standard, j.first_error = bool(d.get("on_standard")), str(d.get("first_error") or "")
        j.browser = bool(d.get("browser"))
        j.state = d.get("state", "queued")
        j.status = d.get("status", "Queued")
        j.pct = d.get("pct", "")
        j.shown = float(d.get("shown") or 0.0)
        j.files, j.error = [from_portable(f) for f in (d.get("files") or [])], d.get("error", "")
        j.errors, j.warnings = list(d.get("errors") or []), list(d.get("warnings") or [])
        j.rc, j.fresh = d.get("rc"), bool(d.get("fresh"))
        j.check_level = d.get("check_level", "")
        j.check_notes = [tuple(n) for n in (d.get("check_notes") or []) if len(n) == 2]
        j.log = list(d.get("log") or [])
        j.parts = []
        try:
            for p in (d.get("parts") or []):          # older queue files hold 3 values per part, newer ones 6
                part = Job._new_part(str(p[0]))
                part["pct"], part["shown"] = float(p[1]), float(p[2])
                if len(p) >= 6:
                    part["total"], part["done"], part["est"] = int(p[3]), int(p[4]), bool(p[5])
                j.parts.append(part)
        except (TypeError, ValueError, IndexError):
            j.parts = []
        try:
            j.net_bytes, j.net_secs = int(d.get("net_bytes") or 0), float(d.get("net_secs") or 0)
            j.peak, j.out_bytes = float(d.get("peak") or 0), int(d.get("out_bytes") or 0)
        except (TypeError, ValueError):
            pass
        j.notified = True          # do not pop the details panel open for old failures
        j.auto_tries = 99 if j.state == "failed" else 0      # failures from an earlier session are never restarted by themselves
        return j

    def reset(self, fresh=False):
        self.fresh = fresh             # True = throw away partial data and start from 0%
        if fresh:                      # Restart tries the chosen code (and extras) again; Continue keeps going as it was
            self.on_standard, self.first_error = False, ""
        self.state = "queued"          # queued / running / done / failed / cancelled
        self.status = "Queued"
        self.pct = self.speed = self.eta = ""
        self.proc = None
        self.cancel_flag = False
        self.shown = 0.0               # eased value used by the animated progress bar
        self.files, self.log, self.error = [], [], ""
        self.errors, self.warnings = [], []
        self.rc = None
        self.notified = False
        self.check_level, self.check_notes = "", []   # result of the file check
        self.cur_dl = self.cur_final = ""
        self.parts, self.part_idx = [], -1   # one entry per file being downloaded (video / audio)
        self.park_flag, self.parked = False, False   # parked = paused on purpose; it resumes by itself
        self.park_reason = self.park_text = ""
        self.last_out = time.monotonic()     # last time yt-dlp printed anything (stall watchdog)
        if fresh or not hasattr(self, "net_bytes"):      # 'Continue' keeps the running total of data pulled
            self.net_bytes, self.net_secs, self.peak = 0, 0.0, 0.0
        self.out_bytes = 0                   # size of the saved file(s) once finished
        self.skipped = 0                     # videos yt-dlp passed over because they are in the download archive
        self._last_prog, self.resume_run = 0.0, False

    # ---- sizes: how big is it and how much has arrived ----
    @staticmethod
    def _new_part(label=""):
        # total/done = bytes of this file (video or audio); counted = part of 'done' already added to the history
        return {"label": label, "pct": 0.0, "shown": 0.0, "total": 0, "done": 0, "est": False,
                "counted": 0, "seen": False}

    def expected_bytes(self):
        """Size guessed from the Quality... preview (0 = no idea)."""
        try:
            return int((self.quality or {}).get("est") or 0)
        except (TypeError, ValueError):
            return 0

    def sizes(self):
        """(downloaded, total, estimated, complete) in bytes. complete=False means more files (e.g. the audio
        after the video) are still to come, so the total can only grow."""
        done = sum(p.get("done", 0) for p in self.parts)
        if self.state == "running" and self.files and self.playlist:      # a later playlist item: totals are per item
            return self.net_bytes, 0, False, False
        tots = [p.get("total", 0) for p in self.parts]
        total = sum(tots)
        est = any(p.get("est") for p in self.parts)
        complete = bool(self.parts) and all(tots)
        pre = self.expected_bytes()
        if pre and (not total or (not complete and pre > total)):
            total, est, complete = pre, True, True                         # fall back on the preview's estimate
        return done, total, est, complete

    def size_text(self):
        """Short text for the SIZE column: ONE number, no slashes. While running it is the expected total
        (the bar already shows how far it is); the full breakdown is in size_tip() on hover."""
        if self.state == "done" and self.out_bytes:
            return fmt_size(self.out_bytes)
        done, total, est, complete = self.sizes()
        if self.state == "running" and self.files and self.playlist:
            return fmt_size(self.net_bytes)
        if not total:
            return fmt_size(done) if done else ""
        return ("~" if est else "") + fmt_size(total) + ("" if complete else "+")

    def transfer_lines(self):
        """Plain-language summary of the data this download pulled (shown in the DETAILS panel)."""
        lines = []
        if self.net_bytes:
            lines.append(f"Downloaded   {fmt_size(self.net_bytes)}  (data received from {self.site})")
        if self.out_bytes:
            lines.append(f"Saved size   {fmt_size(self.out_bytes)}" + (f"  in {len(self.files)} files" if len(self.files) > 1 else ""))
        for p in self.parts:
            if p.get("total"):
                lines.append(f"{(p.get('label') or 'File'):<12} {fmt_size(p.get('done', 0))} of "
                             f"{'~' if p.get('est') else ''}{fmt_size(p['total'])}")
        if self.net_bytes and self.net_secs >= 1:
            lines.append(f"Avg speed    {fmt_rate(self.net_bytes / self.net_secs)}  over {fmt_dur(self.net_secs) or '0:01'} "
                         f"of transfer" + (f", peak {fmt_rate(self.peak)}" if self.peak else ""))
        return lines

    # ---- separate progress for the video part and the audio part ----
    def _begin_item(self, fmt_ids=None):
        n = max(1, len([x for x in (fmt_ids or "").split("+") if x]))
        labels = ["VIDEO", "AUDIO"] + [f"PART {i}" for i in range(3, n + 1)] if n > 1 else [""]
        self.part_idx = -1
        self.parts = [self._new_part(labels[i]) for i in range(n)]

    def _meter(self, part):
        """Add the data that arrived since the previous progress line to the bandwidth history."""
        now = time.monotonic()
        done = part.get("done", 0)
        if not part.get("seen"):
            part["seen"] = True
            if self.resume_run and not part.get("counted") and done and part.get("pct", 0) >= 1.0:
                part["counted"] = done        # carried over from an earlier run (resumed fragments): not new traffic
        if done > part.get("counted", 0):
            delta = done - part["counted"]
            part["counted"] = done
            self.net_bytes += delta
            USAGE.add(delta, self.site)
        if self._last_prog and 0 < now - self._last_prog <= 5.0:
            self.net_secs += now - self._last_prog
        self._last_prog = now
        self.peak = max(self.peak, parse_speed(self.speed))

    def _part(self):
        if not self.parts:
            self._begin_item()
        return self.parts[min(max(self.part_idx, 0), len(self.parts) - 1)]

    def _next_part(self, path):
        if not self.parts:
            self._begin_item()
        self.part_idx += 1
        if self.part_idx >= len(self.parts):
            self.parts.append(self._new_part())
        for q in self.parts[:self.part_idx]:           # an earlier part is finished once the next starts
            q["pct"] = 100.0
            if q.get("total"):
                q["done"] = q["total"]
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        if len(self.parts) > 1 and ext in AUDIO_EXT:
            for i, q in enumerate(self.parts):
                q["label"] = "AUDIO" if i == self.part_idx else "VIDEO"

    def _parts_done(self):
        for q in self.parts:
            q["pct"] = 100.0
            if q.get("total"):
                q["done"] = q["total"]

    def _overall(self):
        return sum(q["pct"] for q in self.parts) / len(self.parts) if self.parts else 0.0

    def target(self):
        if self.state == "done":
            return 100.0
        if self.state == "queued":
            return self.shown if self.parked else 0.0     # a paused download keeps its bar where it was
        if self.state in ("failed", "cancelled"):
            return self.shown
        try:
            return float(self.pct.rstrip("%"))
        except ValueError:
            return self.shown

    def bar(self):
        if self.state == "queued":
            return ""
        n = int(round(self.shown / 100 * BAR_W))
        return "\u2588" * n + "\u2591" * (BAR_W - n) + f" {self.shown:3.0f}%"

    # ---- command line ----
    def build_cmd(self):
        bad = blocked_flags(self.args)
        if bad:
            raise RuntimeError("This code uses blocked yt-dlp option(s): " + ", ".join(bad) + ". " + BLOCKED_WHY +
                               " Remove them in Customize code, then press Restart.")
        # --ignore-config: a stray yt-dlp.conf (next to yt-dlp.exe, in %APPDATA% or the home folder) cannot sneak
        # options such as --exec into a download; the app's own arguments are the only ones used.
        cmd = [YTDLP, "--ignore-config", "--ffmpeg-location", BIN_DIR, "--encoding", "utf-8", "--newline",
               "--yes-playlist" if self.playlist else "--no-playlist",
               "-P", self.outdir, "-o", OUTPUT_TEMPLATE_ID if self.name_with_id else OUTPUT_TEMPLATE,
               "--windows-filenames"]
        cmd += RESILIENCE_ARGS
        if self.cookies and self.cookies != "none":
            cmd += ["--cookies-from-browser", self.cookies]
        cmd += site_args(self.url)
        if self.referer:
            cmd += ["--referer", self.referer]
        if self.fresh:
            cmd += ["--no-continue", "--force-overwrites"]
        if self.archive and not self.fresh:             # Restart means "get it again": the archive is not consulted
            cmd += ["--download-archive", self.archive]
        tail = self._tail(self.on_standard)
        own = any(t in ("-N", "--concurrent-fragments") or t.startswith("--concurrent-fragments=") for t in tail)
        if self.boost and not own:                      # focus: more connections for this one download
            cmd += ["-N", BOOST_CONNECTIONS]
        cmd += tail
        cmd.append(self.url)
        return cmd

    def _tail(self, standard):
        """The code's own part of the command line: the chosen code + the ticked extras, or the Standard code."""
        base = standard_args(self.args) if standard else self.args
        tail = apply_quality(split_args(clean_args(base)), self.quality)
        if not standard:
            tail += extra_args(self.extras, tail, is_audio_args(base))
        return tail

    def auto_retry_ok(self, limit=2):
        """A download that failed for a reason that usually goes away on its own (first connection after the app
        opened, a dropped link, a busy server, a locked browser cookie file) is worth restarting by itself - this is
        what the person used to do by hand with Restart. Never for: cancelled/parked jobs, protected (DRM) or
        refused content, bad links, a full disk, or a missing tool."""
        if self.state != "failed" or self.auto_tries >= limit or self.cancel_flag or self.park_flag:
            return False
        text = "\n".join(self.errors + self.warnings + ([self.error] if self.error else []))
        if NO_AUTORETRY_RX.search(text):
            return False
        return True

    def _can_fall_back(self):
        """Worth one more try with the Standard code? Only when the first try used something the Standard code leaves
        out, and the error is not one that a different code cannot fix (site, network, disk, FFmpeg ...)."""
        if not self.fallback or self.on_standard or self.rate_hit or self.cancel_flag or self.park_flag:
            return False
        if self._tail(True) == self._tail(False):
            return False
        return not NO_FALLBACK_RX.search("\n".join(self.errors + self.warnings))

    def _fall_back(self, events):
        self.on_standard = True
        self.first_error = self.error or (self.errors[-1] if self.errors else "")
        self._note("! The chosen code failed: " + short_text(self.first_error or "yt-dlp exit code " + str(self.rc), 160))
        self._note("! Trying again with the Standard code (best quality, same file type, no extras)")
        log.info("job %s (%s): retrying with the Standard code after: %s", self.id, self.site,
                 short_text(self.first_error or "exit code " + str(self.rc), 120))
        self.error, self.errors, self.warnings, self.rc = "", [], [], None
        self.skipped = 0
        self.files, self.cur_dl, self.cur_final = [], "", ""
        self.parts, self.part_idx = [], -1
        self.pct, self.speed, self.eta = "", "", ""
        self.status = "Retrying with Standard..."
        self.last_out = time.monotonic()
        events.put(("job", self))
        self._run(events)

    # ---- control ----
    def start(self, events):
        self.state, self.status = "running", "Starting..."
        self.park_flag = self.parked = False
        self.park_reason = self.park_text = ""
        self.error, self.errors, self.warnings, self.files, self.rc = "", [], [], [], None
        self.speed = self.eta = ""
        self.last_out = time.monotonic()
        self.resume_run, self._last_prog = self.net_bytes > 0, 0.0       # data already pulled earlier is not counted twice
        self.skipped = 0
        log.info("job %s (%s): started%s%s", self.id, self.site, " [archive]" if self.archive and not self.fresh else "",
                 " [restart]" if self.fresh else "")
        threading.Thread(target=self._run, args=(events,), daemon=True).start()

    def uses_network(self):
        """True while this job is still pulling data (not while converting or checking the finished file)."""
        return self.state == "running" and self.status in ("Starting...", "Downloading", "Pausing...")

    def park(self, reason, text):
        """Pause ON PURPOSE (focus mode, low disk): stop the program but keep every partial byte; the job goes
        back to the queue and later resumes where it stopped. Returns False when it is in a stage that must
        not be interrupted (converting, checking) - those are left alone."""
        if not self.uses_network() or self.park_flag or self.cancel_flag:
            return False
        self.park_flag, self.park_reason, self.park_text = True, reason, text
        self.status = "Pausing..."
        if self.proc is not None and self.proc.poll() is None:
            kill_tree(self.proc)
        return True

    def _park_finish(self):
        self.parked, self.park_flag = True, False
        self.state, self.status = "queued", self.park_text or "Waiting"
        self.speed = self.eta = ""
        self.files, self.cur_dl, self.cur_final = [], "", ""
        self.error, self.errors, self.warnings, self.rc = "", [], [], None

    def _reap(self):
        """Never leave a download program running in the background."""
        try:
            if self.proc is not None and self.proc.poll() is None:
                kill_tree(self.proc)
        except Exception:
            pass

    def cancel(self):
        self.cancel_flag = True
        if self.proc and self.proc.poll() is None:
            kill_tree(self.proc)

    def _close_item(self):
        f = resolve_path(self.cur_final or self.cur_dl)
        if f:
            self.files.append(f)
        self.cur_dl = self.cur_final = ""

    def _note(self, line):
        self.log.append(line)
        if len(self.log) > 2000:
            del self.log[:500]

    def detail_segments(self):
        """Complete, untruncated explanation of how this job ended: [(tag, text)]."""
        seg = []
        if self.state == "failed":
            seg.append(("head", f"WHAT WENT WRONG   (exit code {self.rc if self.rc is not None else 'n/a'})\n"))
            if self.on_standard and self.first_error:
                seg.append(("dim", "Your chosen code failed first:\n  " + short_text(self.first_error, 300) +
                                   "\nThe Standard code was tried next and failed too:\n"))
            for e in (self.errors or ["(yt-dlp gave no error text - see the full log)"]):
                seg.append(("err", e + "\n"))
            seg.append(("head", "\nWHAT TO TRY\n"))
            evidence = self.errors + self.warnings + [l for l in self.log[-8:] if not l.startswith("> ")]
            tips = site_hints(self.url, "\n".join(evidence)) + error_hints("\n".join(evidence))
            for t in tips[:5]:
                seg.append(("hint", "\u2022 " + t + "\n"))
        elif self.state == "cancelled":
            seg.append(("head", "CANCELLED\n"))
            seg.append(("dim", "Partly downloaded data is kept. 'Continue' resumes where it stopped, "
                               "'Restart' starts over from 0%.\n"))
        elif self.state == "done":
            if self.on_standard:
                seg.append(("warn", "The chosen code failed, so the Standard code was used (best quality, same file "
                                    "type, no extras). Reason: " + short_text(self.first_error or "unknown", 200) + "\n"))
            if "WARNING" in self.status:
                seg.append(("warn", self.status + "\n"))
            seg.append(("ok", f"SAVED {len(self.files)} FILE(S)\n" if self.files else "FINISHED\n"))
            for f in self.files:
                seg.append(("text", f + "\n"))
        tl = self.transfer_lines()
        if tl:
            seg.append(("head", "\nTRANSFER\n"))
            seg.append(("text", "\n".join(tl) + "\n"))
        if self.check_notes:
            seg.append(("head", "\nFILE CHECK\n"))
            for lv, text in self.check_notes:
                seg.append(({"ok": "ok", "warn": "warn", "bad": "err"}.get(lv, "dim"), text + "\n"))
        if self.warnings:
            seg.append(("head", f"\nWARNINGS ({len(self.warnings)})\n"))
            for w in self.warnings[-20:]:
                seg.append(("warn", w + "\n"))
        seg.append(("head", "\nJOB\n"))
        seg.append(("dim", f"Link:    {self.url}\nFormat:  {self.category} | {self.code}\n"
                           f"Save to: {self.outdir}\n"))
        if self.state in ("failed", "cancelled") and self.log:
            seg.append(("head", "\nLAST OUTPUT\n"))
            seg.append(("dim", "\n".join(self.log[-15:]) + "\n"))
        return seg

    def _check_files(self, ping):
        """ffprobe every output file. Fills check_notes and returns 'ok' / 'warn' / 'bad' (or '' if nothing to check)."""
        files = [f for f in dict.fromkeys(self.files) if f]
        self.check_notes, self.check_level = [], ""
        if not files:
            return ""
        audio_only = is_audio_args(self.args)
        want = self.quality.get("res") if (self.quality and self.quality.get("kind") == "video") else None
        expect = self.expect_duration if len(files) == 1 else None
        order, worst = {"ok": 0, "warn": 1, "bad": 2}, "ok"
        for n, f in enumerate(files, 1):
            self.status = "Checking file..." + (f" ({n} of {len(files)})" if len(files) > 1 else "")
            ping()
            level, summary, issues = verify_media(f, audio_only, expect, want, self.deep, self)
            if self.cancel_flag:
                return ""
            self.check_notes.append((level, f"{os.path.basename(f)}: {summary}"))
            self.check_notes += [(lv, "   " + text) for lv, text in issues]
            if order[level] > order[worst]:
                worst = level
        self.check_level = worst
        return worst

    def _run(self, events):
        ping = lambda: events.put(("job", self))
        try:
            if self.browser and not ALLOW_LOCAL_LINKS[0] and urlpolicy is not None:
                host = urlparse(self.url).hostname or ""
                if urlpolicy.resolves_only_locally(host, timeout=5):      # e.g. 127.0.0.1.nip.io
                    raise RuntimeError(f"The address {host} points to this PC or the local network, so a link "
                                       "from the browser may not use it. Turn on 'Allow local-network links "
                                       "from the browser' in the Save location panel if you really want this.")
            cmd = self.build_cmd()
            self._note("> " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                env=make_env(), cwd=APP_DIR, creationflags=NOWIN | (LOWPRI if self.polite else 0))
            if self.cancel_flag or self.park_flag:
                kill_tree(self.proc)
            for raw in self.proc.stdout:
                self.last_out = time.monotonic()
                line = ANSI.sub("", raw).strip()
                if not line:
                    continue
                self._note(line)
                m = PROG.match(line)
                mu = None if m else UNK_RE.match(line)
                if m or mu:
                    self.status = "Downloading"
                    part = self._part()
                    if m:
                        part["pct"] = max(0.0, min(100.0, float(m.group(1))))
                        self.pct = f"{self._overall():.1f}%"
                        msz = SIZE_RE.search(line)
                        if msz:
                            total = parse_size(msz.group(2), msz.group(3))
                            if total:
                                part["total"], part["est"] = total, bool(msz.group(1))
                        if part.get("total"):
                            part["done"] = int(part["total"] * part["pct"] / 100.0)
                    else:                                       # live stream: only the size so far is known
                        part["done"] = parse_size(mu.group(1), mu.group(2))
                    ms, me = SPEED_RE.search(line), ETA_RE.search(line)
                    self.speed = ms.group(1).replace(" ", "") if ms else ""
                    self.eta = me.group(1) if me else ""
                    self._meter(part)
                elif "Extracting URL:" in line:
                    self._close_item()
                    self.parts, self.part_idx = [], -1
                else:
                    mr = RESUME_RE.search(line)
                    if mr:                                      # continuing a half-finished file: that part is not new traffic
                        p = self._part()
                        p["counted"] = max(p.get("counted", 0), int(mr.group(1)))
                        p["done"] = max(p.get("done", 0), p["counted"])
                        p["seen"] = True
                    mf = FORMATS_RE.search(line)
                    if mf:
                        self._begin_item(mf.group(1))
                    d = DEST.search(line)
                    if d:
                        path = d.group(1).strip().strip('"')
                        if line.startswith("[download]"):
                            self._next_part(path)
                            self.cur_dl = path
                            base = os.path.basename(path)
                            base = os.path.splitext(base)[0]
                            base = re.sub(r"\.f\d+$", "", base)
                            self.title = (strip_id_suffix(base) if self.name_with_id else base) or self.title
                        else:
                            self.cur_final = path
                    if ARCHIVED_RE.search(line):
                        self.skipped += 1                       # only counted here; the final status is set at the end
                    m2 = ALREADY.match(line)
                    if m2:
                        self.cur_dl = m2.group(1).strip()
                        self.pct, self.status = "100%", "Already downloaded"
                        self._part()
                        self._parts_done()
                    if re.match(r"\[(ExtractAudio|Merger|VideoRemuxer|VideoConvertor|EmbedThumbnail|Metadata|FFmpeg\w*|Fixup\w*)\]", line):
                        self.status, self.speed, self.eta = "Converting...", "", ""
                        self._parts_done()
                    if not self.rate_hit and RATE_LIMIT_RX.search(line):
                        self.rate_hit = True
                        events.put(("ratelimit", self))     # the app pauses new downloads for a while
                    up = line.upper()
                    if up.startswith("ERROR"):
                        self.error = line
                        self.errors.append(line)
                    elif up.startswith("WARNING"):
                        self.warnings.append(line)
                ping()
            self._close_item()
            if self.files and os.path.isfile(self.files[-1]):
                real = re.sub(r"\.f\d+$", "", os.path.splitext(os.path.basename(self.files[-1]))[0])
                self.title = (strip_id_suffix(real) if self.name_with_id else real) or self.title
            rc = self.proc.wait()
            self.rc = rc
        except Exception as e:  # could not even start (or the reader broke): make sure nothing keeps running
            self._reap()
            self.state, self.status, self.error = "failed", "Failed", str(e)
            self._note(f"Could not start the download: {e}")
            log.error("job %s (%s): could not start: %s", self.id, self.site, e)
            self.errors.append(f"Could not start the download: {e}")
            ping()
            return

        self._reap()
        if self.cancel_flag:
            self.state, self.status = "cancelled", "Cancelled"
        elif self.park_flag and rc != 0:
            self._park_finish()
        elif rc == 0 and self.skipped and not self.files:
            # everything was already in the archive: nothing was downloaded, so nothing is counted or checked
            self.pct, self.speed, self.eta = "100%", "", ""
            self.state = "done"
            self.status = "Skipped - already in your archive" + (f" ({self.skipped} videos)" if self.skipped > 1 else "")
            USAGE.note_skipped(self.site, self.skipped)
            log.info("job %s (%s): skipped %d (already in the archive)", self.id, self.site, self.skipped)
        elif rc == 0:
            self.pct, self.speed, self.eta = "100%", "", ""
            self._parts_done()
            try:
                self.out_bytes = sum(os.path.getsize(f) for f in self.files if os.path.isfile(f))
            except OSError:
                self.out_bytes = 0
            USAGE.note_done(self.site)
            if self.skipped:
                USAGE.note_skipped(self.site, self.skipped)
            note = ""
            if self.expect and self.files:
                bad = [f for f in self.files if not f.lower().endswith("." + self.expect)]
                if bad:
                    got = os.path.splitext(bad[0])[1] or "?"
                    note = f" - WARNING: got {got}, expected .{self.expect}"
            level = ""
            if self.verify:
                self.state, self.status = "running", "Checking file..."   # keeps its slot while checking
                ping()
                try:
                    level = self._check_files(ping)
                except Exception as e:        # a broken check must never lose a good download
                    self.check_notes, level = [("info", f"File check skipped: {e}")], ""
            if self.cancel_flag:
                self.state, self.status = "cancelled", "Cancelled"
            elif level == "bad":
                self.state = "failed"
                problems = [t.strip() for lv, t in self.check_notes if lv == "bad" and t.startswith("   ")] or \
                           [t for lv, t in self.check_notes if lv == "bad"]
                self.errors += ["File check failed: " + t for t in problems]
                self.status = "Failed: file check - " + short_text(problems[0], 70)
                log.warning("job %s (%s): file check failed: %s", self.id, self.site, short_text(problems[0], 160))
            else:
                self.state = "done"
                if self.on_standard:
                    note += " - used Standard (extras skipped)"
                self.status = "Done" + note
                if level == "ok":
                    self.status += " - verified"
                elif level == "warn":
                    first = next((t.strip() for lv, t in self.check_notes if lv == "warn" and t.startswith("   ")),
                                 "see details")
                    self.status += " - check: " + short_text(first, 60)
                if len(self.files) > 1:
                    self.status += f" ({len(self.files)} files)"
                if self.skipped:
                    self.status += f" - {self.skipped} skipped (in archive)"
                log.info("job %s (%s): done, %s, %d file(s), %s", self.id, self.site, fmt_size(self.out_bytes),
                         len(self.files), self.status)
        elif self._can_fall_back():
            self._fall_back(events)
            return
        else:
            self.state = "failed"
            msg = self.error or (self.log[-1] if self.log else f"exit code {rc}")
            if not self.error:
                self.errors.append(msg)
            one = " ".join(msg.replace("ERROR:", "").split())
            self.status = "Failed: " + (one if len(one) <= 90 else one[:89] + "\u2026")
            self.speed = self.eta = ""
            log.warning("job %s (%s): failed (exit code %s): %s", self.id, self.site, rc, short_text(one, 160))
        ping()
