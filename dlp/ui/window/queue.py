"""Adding to, saving and restoring the download queue; starting jobs."""
import itertools
import json
import os
import time

import tkinter as tk
from tkinter import messagebox

from dlp.constants import ARCHIVE_FILE, QUEUE_FILE, RATE_SLOW_SECS, RATE_WAIT_MAX, RATE_WAIT_START, YTDLP
from dlp.job import Job
from dlp.sites import detect_site
from dlp.ui.dialogs.preview import PreviewDialog
from dlp.ui.dialogs.resume import ResumeDialog
from dlp.util import fmt_size, norm_url, save_json

from dlp.log import get_logger

log = get_logger(__name__)


class QueueMixin:
    """Adding to, saving and restoring the download queue; starting jobs."""

    def start_downloads(self):
        code, urls, skipped = self._read_links()
        if code:
            log.info("Download pressed: %d link(s), code %s", len(urls), code.get("name") if isinstance(code, dict) else "?")
            self.queue_items([{"url": u} for u in urls], code, skipped)

    def open_preview(self):
        """Look the links up first, then tick videos and pick a quality (Highest possible is first)."""
        code, urls, _skipped = self._read_links()
        if not code:
            return
        if not os.path.exists(YTDLP):
            messagebox.showerror("yt-dlp missing", "yt-dlp.exe was not found. Use Diagnostics > Repair.")
            return
        PreviewDialog(self, list(dict.fromkeys(urls)), code)

    def queue_items(self, items, code, skipped=0, category=None, quiet=False, clear=True):
        """Add downloads to the queue. items = [{url, quality?, duration?, title?, single?}].
        Returns True when they were queued."""
        existing = {}
        for j in self.jobs.values():                           # newest entry for a link wins
            existing[norm_url(j.url)] = j
        fresh, seen, dupes, found = [], set(), 0, []
        for it in items:
            key = norm_url(it["url"])
            if key in seen:
                dupes += 1
            elif key in existing:
                found.append(existing[key])                   # already on the list: do NOT add it a second time
            else:
                fresh.append(it)
                seen.add(key)
        if found:
            self._announce_existing(found, quiet)
        if not fresh:
            return False
        outdir = self._resolve_outdir()
        if not outdir:
            return False
        for it in fresh:
            if it.get("single"):
                want_playlist = False
            elif "playlist" in it:
                want_playlist = bool(it["playlist"])
            else:
                want_playlist = self.playlist_var.get()
            job = Job(it["url"], category or self.cat_var.get(), code["name"], code["args"], outdir,
                      want_playlist, self.cookie_var.get(),
                      quality=it.get("quality"), expect_duration=it.get("duration"), title=it.get("title"),
                      referer=it.get("referer", ""), extras=self._chosen_extras())
            job.browser = bool(it.get("browser"))
            if job.browser:                                   # let the network / a freshly opened app settle first
                job.not_before = time.monotonic() + 2.5
            self.jobs[str(job.id)] = job
            self.tree.insert("", "end", iid=str(job.id), values=self._row(job), tags=("queued",))
        if clear:
            self.url_text.delete("1.0", "end")
            self._update_sites()
        notes = []
        if skipped:
            notes.append(f"{skipped} item(s) did not look like links and were skipped.")
        if dupes:
            notes.append(f"{dupes} duplicate link(s) were already queued and were skipped.")
        for site in {detect_site(it["url"]).get("id"): detect_site(it["url"]) for it in fresh
                     if detect_site(it["url"]) and detect_site(it["url"]).get("notice")}.values():
            notes.append(site["notice"])
        self._update_actions()
        self._maybe_save_queue()
        if notes and not quiet:
            messagebox.showinfo("Heads up", "\n".join(notes))
        return True

    def _announce_existing(self, found, quiet):
        """The link is already on the list. Tell the person, abandon the new request and give the EXISTING download
        priority: a failed or paused one is continued, a running / waiting one is left alone, a finished one is
        pointed out. Nothing is downloaded twice."""
        lines, resumed = [], []
        for j in dict.fromkeys(found):
            name = (j.title if j.title and j.title != j.url else j.url)
            name = name if len(name) <= 60 else name[:57] + "..."
            if j.state == "running":
                lines.append(f"Already downloading ({j.pct or '0%'}): {name}")
            elif j.state == "queued":
                lines.append(f"Already waiting in the queue: {name}")
            elif j.state == "done":
                lines.append(f"Already downloaded: {name}")
            else:                                              # failed / cancelled: pick it up again, from where it stopped
                lines.append(f"Already on the list ({j.state}) - continuing that one: {name}")
                j.auto_tries, j.not_before, j.auto_pending = 0, 0.0, False
                j.reset(fresh=False)
                j.status = "Queued - will resume"
                resumed.append(j)
            self._refresh_row(j)
        shown = found[0]
        try:                                                   # point at the existing row so it is easy to find
            self.tree.selection_set(str(shown.id))
            self.tree.see(str(shown.id))
        except tk.TclError:
            pass
        if resumed:
            self._update_actions()
            self._maybe_save_queue()
        log.info("duplicate link(s) not added again: %d", len(lines))
        head = lines[0] if len(lines) == 1 else f"{len(lines)} links are already on the list"
        self.flash(head, 12.0)
        try:
            self.bell()
        except tk.TclError:
            pass
        if not quiet:
            more = "\n".join(lines[:8]) + (f"\n...and {len(lines) - 8} more" if len(lines) > 8 else "")
            messagebox.showinfo("Already in your list", more + "\n\nThe new request was cancelled; the existing "
                                "download has priority.")

    # ---------------- remember the queue between sessions ----------------
    @staticmethod
    def _load_saved_queue():
        if not os.path.exists(QUEUE_FILE):
            return []
        try:
            with open(QUEUE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            jobs = data.get("jobs", []) if isinstance(data, dict) else []
            return jobs if isinstance(jobs, list) else []
        except (OSError, ValueError):
            try:                                   # keep the damaged file for diagnosis
                os.replace(QUEUE_FILE, QUEUE_FILE + ".bad")
            except OSError:
                pass
            return []

    def _queue_signature(self):
        return tuple((j.id, j.state) for j in self.jobs.values())

    def _save_queue(self):
        data = [j.to_dict() for j in self.jobs.values() if j.state != "done"]
        try:
            save_json(QUEUE_FILE, {"version": 1, "jobs": data})
        except OSError:
            pass
        self._queue_sig = self._queue_signature()

    def _maybe_save_queue(self):
        if self._queue_signature() != self._queue_sig:
            self._save_queue()

    def _restore_queue(self):
        """Offer to continue downloads that were left unfinished last time."""
        saved, self._pending_restore = self._pending_restore, []
        log.info("saved queue found: %d item(s)", len(saved))
        jobs = []
        for d in saved:
            try:
                jobs.append(Job.from_dict(d))
            except Exception:
                continue
        if not jobs:
            return
        Job._counter = itertools.count(max(j.id for j in jobs) + 1)
        unfinished = [j for j in jobs if j.state in ("queued", "running", "cancelled")]
        choice = ResumeDialog(self, unfinished).result if unfinished else "keep"
        if choice == "discard":
            jobs = [j for j in jobs if j not in unfinished]
        for j in jobs:
            if j in unfinished:
                if choice == "resume":
                    j.reset(fresh=False)
                    j.status = "Queued - will resume"
                elif j.state in ("queued", "running"):
                    j.state, j.status = "cancelled", "Paused - from last session"
            self.jobs[str(j.id)] = j
            self.tree.insert("", "end", iid=str(j.id), values=self._row(j),
                             tags=(self._tag(j),))
        self._update_actions()
        self._save_queue()

    def _rate_limited(self):
        """A site answered 429. Hold back new downloads (60 s, then 2, 4, 8... up to 10 min while it keeps
        happening) and run only one at a time for a quarter of an hour, so the limit can clear."""
        now = time.monotonic()
        if now - self.rl_last > RATE_SLOW_SECS:
            self.rl_wait = 0                                   # quiet for a long time: start again at the shortest wait
        if now < self.rl_until:                                # several running jobs report the same 429 together
            return
        self.rl_wait = RATE_WAIT_START if not self.rl_wait else min(RATE_WAIT_MAX, self.rl_wait * 2)
        self.rl_until = now + self.rl_wait
        self.rl_slow_until = now + RATE_SLOW_SECS
        self.rl_last = now
        self.flash_msg, self.flash_until = f"Site says 'too many requests' - waiting {self.rl_wait}s", now + 8

    def _start_job(self, j):
        j.name_with_id = bool(self.settings.get("video_id_in_name", True))
        j.verify, j.deep = bool(self.verify_var.get()), bool(self.deep_var.get())
        j.polite = bool(self.polite_var.get())
        j.archive = ARCHIVE_FILE if self.archive_var.get() else ""
        j.fallback = bool(self.fallback_var.get())
        j.boost = bool(self.boost_var.get()) and self.focus_id == str(j.id)
        j.start(self.events)
        self._refresh_row(j)

    def _queue_summary(self):
        """'DATA 54.2 MB of 310 MB+ (17%)' - how much of everything on the list has arrived."""
        got = total = unknown = 0
        for j in self.jobs.values():
            if j.state not in ("queued", "running", "done"):
                continue
            d, t, est, complete = j.sizes()
            if j.state == "done":
                d = t = j.out_bytes or t or d
                if not t:
                    continue
            elif not t or not complete:
                unknown += 1
            got += min(d, t) if t else d
            total += t
        if not (got or total):
            return ""
        text = f"DATA {fmt_size(got)}" + (f" of {fmt_size(total)}{'+' if unknown else ''}" if total else "")
        if total:
            text += f"  ({min(100, got * 100 / total):.0f}%)"
        return text

    def _max_parallel(self):
        try:
            return max(1, min(10, int(self.par_var.get())))
        except (tk.TclError, ValueError):
            return 3
