"""The main window (App): start-up, the periodic tick, saving state and closing."""
import os
import queue
import sys
import threading
import time
from copy import deepcopy

import tkinter as tk
from tkinter import messagebox

from dlp.optional import PU, appupdate
from dlp.args import blocked_flags, BLOCKED_WHY, clean_args
from dlp.constants import (
    ALLOW_LOCAL_LINKS, APP_DIR, APP_VERSION, AUTO_RETRIES, DEFAULT_PRESETS, DEFAULT_SETTINGS, MAX_PER_SITE,
    PRESETS_FILE, START_GAP,
)
from dlp.folders import clean_dir
from dlp.settings import load_settings, refresh_integration_paths, save_settings
from dlp.ui.icon import apply_icon
from dlp.ui.theme import apply_theme, dark_titlebar, sized, sized_min, validate_fonts
from dlp.log import get_logger, set_debug
from dlp.ui.window.actions import JobActionsMixin
from dlp.ui.window.archive import ArchiveMixin
from dlp.ui.window.bridge import BridgeMixin
from dlp.ui.window.codes import CodesMixin
from dlp.ui.window.detail import DetailMixin
from dlp.ui.window.errlog import ErrorLogMixin
from dlp.ui.window.focus import FocusMixin
from dlp.ui.window.layout import LayoutMixin
from dlp.ui.window.outdir import OutputDirMixin
from dlp.ui.window.queue import QueueMixin
from dlp.ui.window.table import TableMixin
from dlp.ui.window.tabs import TabsMixin
from dlp.ui.window.tips import TipsMixin
from dlp.ui.window.tools import ToolsMixin
from dlp.ui.window.ultra import UltraMixin
from dlp.ui.window.updates import UpdateMixin
from dlp.usage import USAGE
from dlp.util import fmt_rate, fmt_size, load_json, parse_speed, save_json


log = get_logger(__name__)


class App(ErrorLogMixin, LayoutMixin, TabsMixin, ArchiveMixin, DetailMixin, CodesMixin, OutputDirMixin, QueueMixin, JobActionsMixin, TableMixin, TipsMixin, FocusMixin, UltraMixin, UpdateMixin, BridgeMixin, ToolsMixin, tk.Tk):
    """The main window. The behaviour lives in the mixins (one per area); this class wires them together."""

    def __init__(self):
        super().__init__()
        validate_fonts(self)            # a saved font that is not installed here is swapped for a safe one
        self.title(f"Windows-DLP  v{APP_VERSION}  //  video & audio downloader")
        self.geometry(sized(self, 1180, max(640, min(900, self.winfo_screenheight() - 90))))
        self.minsize(*sized_min(self, 900, 480))
        try:
            self.attributes("-alpha", 0.0)
        except tk.TclError:
            pass

        self.presets = load_json(PRESETS_FILE, DEFAULT_PRESETS)
        if not isinstance(self.presets, dict) or not self.presets:
            self.presets = deepcopy(DEFAULT_PRESETS)
        fixed = False
        for codes in self.presets.values():
            for c in codes:
                new = clean_args(c.get("args", ""))
                if new != c.get("args", ""):
                    c["args"], fixed = new, True
        if fixed or not os.path.exists(PRESETS_FILE):
            save_json(PRESETS_FILE, self.presets)
        self.blocked_codes = [(cat, c.get("name", "?"), blocked_flags(c.get("args", "")))
                              for cat, codes in self.presets.items() if isinstance(codes, list)
                              for c in codes if isinstance(c, dict) and blocked_flags(c.get("args", ""))]
        self.settings = load_settings()      # paths are expanded for wherever the app folder is NOW
        set_debug(bool(self.settings.get("debug_log")))
        log.info("Windows-DLP %s started (Python %s)", APP_VERSION, sys.version.split()[0])
        ALLOW_LOCAL_LINKS[0] = bool(self.settings.get("allow_local_links"))
        self.bridge_prompt_open, self.bridge_denied, self.bridge_quiet_until = False, 0, 0.0

        self.jobs = {}                  # iid -> Job (insertion order = queue order)
        self.events = queue.Queue()
        self.updating = False
        self.update_msg = ""
        self.blink = 0
        self.alpha = 0.0
        self.checked = set()            # iids of rows whose box is ticked
        self.detail_job = None          # job shown in the details panel
        self.detail_open = False
        self.detail_expanded = False
        self._detail_sig = None
        self._act_sig = None
        self._dir_job = None
        self._queue_sig = ()
        self._pending_restore = self._load_saved_queue()
        self.bars = {}                  # iid -> canvas that draws that row's progress bar(s)
        self.act_open, self._had_sel = False, False
        self.setup_open, self.setup_auto, self._auto_hidden = True, True, False
        self._size, self._resize_job = None, None
        self.focus_id, self.focus_armed = None, False   # focus mode: iid of the download that owns the bandwidth
        self.flash_msg, self.flash_until = "", 0.0       # short message shown in the status bar
        self.disk_paused, self._disk_t = False, 0.0
        self._last_start = 0.0                            # monotonic time the last download was started (spacing)
        self.rl_until, self.rl_slow_until, self.rl_wait, self.rl_last = 0.0, 0.0, 0, 0.0   # 429 back-off (monotonic times)
        self._app_upd_busy = False
        self._focus_sig = None
        self._slide_job, self._slide_h = None, None      # setup panel slide animation
        self._fade_t0 = None
        self.usage = USAGE                                # hour-by-hour bandwidth history
        self._bw_dialog = None
        self.ultra = PU.PlusUltra(lambda: self.settings.get("plus_ultra")) if PU else None   # Plus Ultra
        self.ultra_busy, self._ultra_sig, self._ultra_shown = False, None, False

        apply_theme(self)
        apply_icon(self)
        self._build()
        self.presets_changed(initial=True)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(60, lambda: dark_titlebar(self))
        self.after(80, self._fade_in)
        self.after(200, self._tick)
        self.after(300, self._anim)
        self.after(500, self._check_tools)
        self.after(750, self._restore_queue)
        self.after(1200, self._ultra_startup)
        self.after(1600, self._warn_blocked_codes)
        self.after(2500, self._start_integration_refresh)
        self.after(3500, self._post_start_notices)
        self._bridge_init()

    def _start_integration_refresh(self):
        """Quietly re-point the desktop shortcut / browser helper if the app folder was renamed or moved."""
        def work():
            try:
                done = refresh_integration_paths()
            except Exception:                              # noqa: BLE001 - housekeeping must never disturb the app
                return
            if done:
                self.events.put(("flash", f"Folder moved - repaired the {done}"))
        threading.Thread(target=work, daemon=True).start()

    def _warn_blocked_codes(self):
        """presets.json can be edited by hand or copied from someone else: say so when a code uses a blocked option."""
        if not self.blocked_codes:
            return
        lines = [f"  {cat} | {name}:  {' '.join(flags)}" for cat, name, flags in self.blocked_codes[:8]]
        more = len(self.blocked_codes) - 8
        messagebox.showwarning(
            "Some codes use blocked options",
            "These codes contain yt-dlp options that are not allowed:\n\n" + "\n".join(lines) +
            (f"\n  ... and {more} more" if more > 0 else "") + "\n\n" + BLOCKED_WHY +
            "\n\nThey will not run until you remove those options in Customize code.", parent=self)

    def _fade_in(self):
        """Window fades in with an ease-out curve, timed by the clock (not by frame count)."""
        if self._fade_t0 is None:
            self._fade_t0 = time.perf_counter()
        p = min(1.0, (time.perf_counter() - self._fade_t0) / 0.30)
        self.alpha = 1.0 - (1.0 - p) ** 3
        try:
            self.attributes("-alpha", self.alpha)
        except tk.TclError:
            return
        if p < 1.0:
            self.after(15, self._fade_in)

    def report_callback_exception(self, exc, val, tb):
        """Never fail silently: keep the app alive, log the problem, tell the person."""
        import traceback
        text = "".join(traceback.format_exception(exc, val, tb))
        log.error("Unhandled error in the window", exc_info=(exc, val, tb))
        try:
            with open(os.path.join(APP_DIR, "crash.log"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + text + "\n")
        except OSError:
            pass
        messagebox.showerror("Something went wrong",
                             f"{val}\n\nThe app is still running. Technical details were saved to crash.log.")

    def _tick(self):
        dirty = set()
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "job":
                    dirty.add(payload)
                elif kind == "update":
                    self.updating = False
                    self.update_msg = payload
                elif kind == "ratelimit":
                    log.warning("a site asked us to slow down (HTTP 429)")
                    self._rate_limited()
                elif kind == "appupd":
                    self._on_app_update_result(*payload)
                elif kind == "appstage":
                    self._on_app_stage(*payload)
                elif kind == "flash":
                    self.flash_msg, self.flash_until = payload, time.monotonic() + 10
                elif kind == "ultra":
                    self.ultra_busy = False
                    self._ultra_report(*payload)
                elif kind == "ultra_scan":
                    self.ultra_busy = False
                    self._ultra_show_confirm(payload)
        except queue.Empty:
            pass
        for j in dirty:
            if str(j.id) not in self.jobs:       # deleted while it was running
                continue
            self._refresh_row(j)
            if j.state == "failed" and not j.notified:
                j.notified = True
                j.failed_at = time.time()
                if self.compartment != "errors":
                    self.flash_msg = "A download failed - open Error Logs to see why"
                    self.flash_until = time.monotonic() + 10
            if j is self.detail_job:
                self._render_detail()
        self._auto_retry_failed()
        self._update_restart_failed()
        self._update_errlog()
        self._actions_changed()
        self._maybe_save_queue()

        self._disk_guard()
        self._focus_guard()
        self._ultra_guard()
        running = sum(1 for j in self.jobs.values() if j.state == "running")
        if not self.updating and not self.disk_paused:
            focus = self.jobs.get(self.focus_id) if self.focus_id else None
            if focus is not None:
                # focus: the focused download is the only one allowed to use the network
                if focus.state == "queued" and not any(o is not focus and o.uses_network()
                                                       for o in self.jobs.values()):
                    self._start_job(focus)
            elif time.monotonic() >= self.rl_until:
                limit = self._max_parallel()
                if time.monotonic() < self.rl_slow_until:        # after a 429: one download at a time
                    limit = 1
                now = time.monotonic()
                per_site = {}
                for o in self.jobs.values():
                    if o.state == "running":
                        per_site[o.site] = per_site.get(o.site, 0) + 1
                for j in self.jobs.values():
                    if running >= limit:
                        break
                    if j.state != "queued" or now < j.not_before:
                        continue
                    # Many connections to ONE site at once is what gets this PC refused ("can't reach the server"):
                    # at most MAX_PER_SITE at a time per site, and starts are spaced out a little.
                    if per_site.get(j.site, 0) >= MAX_PER_SITE or now - self._last_start < START_GAP:
                        continue
                    self._start_job(j)
                    self._last_start = now
                    per_site[j.site] = per_site.get(j.site, 0) + 1
                    running += 1

        total, busy = 0.0, False
        for j in self.jobs.values():
            if j.state == "running" and j.status == "Downloading":
                busy = True
                total += parse_speed(j.speed)
        self.banner.mbps = (total * 8 / 1e6) if busy else None
        self.usage.note_speed(total)                       # fastest combined speed of this hour
        self.usage.save_if_due()
        self.data_var.set(("NOW " + fmt_rate(total) if busy else "NOW idle") +
                          f"  |  SESSION {fmt_size(self.usage.session)}  |  TODAY {fmt_size(self.usage.today_bytes())}  ")
        self.queue_lbl.config(text=self._queue_summary())
        self.banner.focus_mode = bool(self.focus_id or self.focus_armed)
        self._update_focus_button()
        self._update_ultra_button()

        counts = {s: sum(1 for j in self.jobs.values() if j.state == s)
                  for s in ("running", "queued", "done", "failed")}
        self.blink = (self.blink + 1) % 6
        cursor = "\u2588" if self.blink < 3 else " "
        txt = (f">_ RUNNING {counts['running']}  |  QUEUED {counts['queued']}  |  "
               f"DONE {counts['done']}  |  FAILED {counts['failed']}")
        if self.focus_id:
            txt += f"  |  \u26A1 FOCUS #{self.focus_id}"
        if self.disk_paused:
            txt += "  |  DISK LOW - PAUSED"
        if time.monotonic() < self.rl_until:
            txt += f"  |  RATE LIMITED - NEXT START IN {int(self.rl_until - time.monotonic()) + 1}s"
        if self.flash_msg and time.monotonic() < self.flash_until:
            txt += "   ::   " + self.flash_msg
        elif self.update_msg:
            txt += "   ::   " + self.update_msg
        self.status_var.set(txt + "  " + cursor)
        self.after(200, self._tick)

    def _auto_retry_failed(self):
        """A failed download that is likely to work on a second go is restarted by the app itself (links sent from the
        browser fail on the first try more often than others: the app has just opened, or the network is not ready).
        Waits 4 s, then 8 s; gives up after AUTO_RETRIES tries and leaves the row Failed for 'Restart all failed'."""
        now = time.monotonic()
        for j in self.jobs.values():
            if j.state != "failed" or not self.settings.get("auto_retry", True):
                continue
            if not (j.browser or self.settings.get("auto_retry_all", False)):
                continue
            if not j.auto_tries or j.not_before == 0.0:
                if not j.auto_retry_ok(AUTO_RETRIES):
                    continue
                j.auto_tries += 1
                j.not_before = now + 4.0 * j.auto_tries
                j.auto_pending = True
                j.status = f"Failed - retrying automatically ({j.auto_tries}/{AUTO_RETRIES})"
                self._refresh_row(j)
            elif getattr(j, "auto_pending", False) and now >= j.not_before:
                tries = j.auto_tries
                j.auto_pending = False
                j.reset(fresh=True)
                j.auto_tries = tries                   # reset() must not clear the count: it is what stops the loop
                j.not_before = 0.0
                j.status = f"Queued - automatic retry {tries}/{AUTO_RETRIES}"
                self._refresh_row(j)

    def _persist(self, stop_running=False):
        """Save settings and the queue. With stop_running the running downloads are stopped first."""
        if stop_running:
            for j in self.jobs.values():
                if j.state == "running":
                    j.cancel()
                    j.state, j.status = "cancelled", "Stopped when the app closed"
        self.settings.update({
            "out_dir": clean_dir(self.out_var.get()) or DEFAULT_SETTINGS["out_dir"],
            "ask_each_time": bool(self.ask_var.get()),
            "verify_files": bool(self.verify_var.get()),
            "deep_check": bool(self.deep_var.get()),
            "polite": bool(self.polite_var.get()),
            "disk_guard": bool(self.disk_var.get()),
            "focus_boost": bool(self.boost_var.get()),
            "video_id_in_name": bool(self.idname_var.get()),
            "allow_local_links": bool(self.local_var.get()),
            "max_parallel": self._max_parallel(),
            "cookies": self.cookie_var.get(),
            "playlist": bool(self.playlist_var.get()),
            "extras": self._chosen_extras(),
            "fallback_standard": bool(self.fallback_var.get()),
            "category": self.cat_var.get(),
            "code": self.code_var.get(),
            "use_archive": bool(self.archive_var.get()),
        })
        if getattr(self, "dashboard", None) is not None:      # the Dashboard tab was opened: keep how it was left
            self.settings.update(self.dashboard.get_state())
        try:
            save_settings(self.settings)
        except OSError:
            pass
        self._save_queue()
        self.usage.save(force=True)

    def _on_close(self):
        if any(j.state == "running" for j in self.jobs.values()):
            if not messagebox.askyesno("Quit", "Downloads are still running. Stop them and quit?\n\n"
                                       "They are saved, and you will be offered to resume them next time."):
                return
        if self.ultra is not None:
            try:
                self.ultra.release()                    # frozen programs resume before the window closes
            except Exception:                           # noqa: BLE001
                pass
        self._persist(stop_running=True)
        if appupdate is not None:
            appupdate.clear_probation(APP_DIR)           # a clean quit proves the new version works
        self.destroy()
