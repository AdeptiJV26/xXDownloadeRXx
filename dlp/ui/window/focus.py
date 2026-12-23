"""Focus mode and the disk-space guard."""
import time

from dlp.constants import DISK_FLOOR, DISK_RESUME, FOCUS_STALL_SECS
from dlp.disk import free_bytes
from dlp.util import fmt_size

from dlp.log import get_logger

log = get_logger(__name__)


class FocusMixin:
    """Focus mode and the disk-space guard.

    Focus mode gives all the bandwidth to ONE download. Everything here lives inside this app: nothing in Windows
    (QoS, firewall, network settings) is touched, so there is nothing to undo when the download is over - and
    every way a download can end (finished, failed, cancelled, removed, stalled, app closed) is covered by
    _focus_guard(), which runs 5x a second."""

    @staticmethod
    def _can_focus(j):
        return j.state == "queued" or j.uses_network()

    def toggle_focus(self):
        if self.focus_id or self.focus_armed:
            self._release_focus("Focus turned off - other downloads are resuming")
            return
        pool = [j for j in self._target_jobs() if self._can_focus(j)]          # what the person picked
        if not pool:
            pool = sorted((j for j in self.jobs.values() if j.uses_network()), key=lambda j: -j.shown)
        if not pool:
            pool = [j for j in self.jobs.values() if j.state == "queued"]
        if not pool:
            self.focus_armed = True
            self.flash("Focus armed - the next download that starts gets ALL the bandwidth")
            return
        running = [j for j in pool if j.uses_network()]
        self._engage_focus((running or pool)[0])

    def _engage_focus(self, job):
        self.focus_id, self.focus_armed = str(job.id), False
        log.info("focus on job %s (%s)", job.id, job.site)
        for j in self.jobs.values():
            if j is not job:
                j.park("focus", f"Waiting - focus on #{job.id}")
        others = sum(1 for j in self.jobs.values() if j is not job and j.state in ("queued", "running"))
        self._refresh_all_rows()
        self.flash(f"FOCUS #{job.id} - all bandwidth on this download"
                   + (f"; {others} other(s) on hold, they resume by themselves" if others else ""))
        try:                                            # optional: Plus Ultra starts together with Focus
            if self.ultra is not None and self.ultra.supported and self.ultra.cfg()["auto"]:
                self.after(500, self._ultra_auto)
        except Exception:                               # noqa: BLE001
            pass

    def _release_focus(self, reason):
        """Hand everything back. Safe to call any time, any number of times."""
        if not (self.focus_id or self.focus_armed):
            return
        self.focus_id, self.focus_armed = None, False
        log.info("focus released: %s", reason)
        self._ultra_release()                           # Plus Ultra can never outlive the focus
        for j in self.jobs.values():
            if j.state != "queued":
                continue
            if j.parked and j.park_reason == "focus":
                j.status = "Queued - resuming"
            elif j.status.startswith("Queued - focus"):
                j.status = "Queued"
        self._refresh_all_rows()
        self.flash(reason)

    def _focus_guard(self):
        """Focus can never outlive the download that earned it."""
        if self.focus_armed and not self.focus_id:
            first = next((j for j in self.jobs.values() if j.state in ("queued", "running")), None)
            if first is not None:
                self._engage_focus(first)
            return
        if not self.focus_id:
            for j in self.jobs.values():               # one that was still pausing when focus ended
                if j.state == "queued" and j.parked and j.park_reason == "focus" and j.status.startswith("Waiting"):
                    j.status = "Queued - resuming"
                    self._refresh_row(j)
            return
        j = self.jobs.get(self.focus_id)
        if j is None:
            self._release_focus("Focus released - that download was removed; others are resuming")
        elif j.state in ("done", "failed", "cancelled"):
            word = {"done": "finished", "failed": "failed", "cancelled": "was cancelled"}[j.state]
            self._release_focus(f"Focus released - #{j.id} {word}; other downloads are resuming")
        elif j.state == "running" and not j.uses_network() and not j.playlist:
            self._release_focus(f"Focus released - #{j.id} has downloaded; others resume while it finishes")
        elif j.state == "running" and j.status == "Downloading" and \
                time.monotonic() - j.last_out > FOCUS_STALL_SECS:
            self._release_focus(f"Focus released - #{j.id} sent no data for {FOCUS_STALL_SECS}s; others are resuming")
        else:
            for o in self.jobs.values():               # tell the waiting ones why they wait
                if o is not j and o.state == "queued" and not o.parked and o.status in ("Queued", "Queued - will resume"):
                    o.status = f"Queued - focus on #{j.id}"
                    self._refresh_row(o)

    def _disk_guard(self):
        """A full system drive hurts EVERY app on the PC. Pause before that happens; resume by itself."""
        now = time.monotonic()
        if now - self._disk_t < 4.0:
            return
        self._disk_t = now
        if not self.disk_var.get():
            self.disk_paused = False
            return
        dirs = {j.outdir for j in self.jobs.values() if j.state in ("queued", "running") and j.outdir}
        frees = [f for f in (free_bytes(d) for d in dirs) if f is not None]
        if not frees:
            self.disk_paused = False
            return
        low = min(frees)
        if not self.disk_paused and low < DISK_FLOOR:
            self.disk_paused = True
            log.warning("low disk space (%s left): downloads paused", fmt_size(low))
            for j in self.jobs.values():
                j.park("disk", "Waiting - low disk space")
            self.flash(f"LOW DISK SPACE ({fmt_size(low)} left) - paused; free some space and they resume", 40)
        elif self.disk_paused and low >= DISK_RESUME:
            self.disk_paused = False
            log.info("disk space is back: downloads resume")
            for j in self.jobs.values():
                if j.state == "queued" and j.parked and j.park_reason == "disk":
                    j.status = "Queued - resuming"
                    self._refresh_row(j)
            self.flash("Disk space is back - downloads are resuming")

    def _update_focus_button(self):
        if self.focus_id:
            label, active = f"\u26A1 Focus ON  #{self.focus_id}", True
        elif self.focus_armed:
            label, active = "\u26A1 Focus armed", True
        else:
            label, active = "\u26A1 Focus", False
        if (label, active) != self._focus_sig:
            self._focus_sig = (label, active)
            self.btn_focus.set_text(label)
            self.btn_focus.set_active(active)
