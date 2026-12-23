"""Actions on the selected downloads: cancel, continue, restart, remove, clear."""
import tkinter as tk
from tkinter import messagebox

from dlp.ui import theme as T


class JobActionsMixin:
    """Actions on the selected downloads: cancel, continue, restart, remove, clear."""

    # ---------------- ticking rows + contextual buttons ----------------
    def _target_jobs(self):
        """Ticked rows; if nothing is ticked, the highlighted rows."""
        ids = [i for i in self.jobs if i in self.checked]
        if not ids:
            ids = [i for i in self.tree.selection() if i in self.jobs]
        return [self.jobs[i] for i in ids]

    def cancel_selected(self):
        for j in self._target_jobs():
            if j.state == "queued":
                j.state, j.status = "cancelled", "Cancelled"
                self._refresh_row(j)
            elif j.state == "running":
                j.status = "Cancelling..."
                j.cancel()
        self._update_actions()

    def continue_selected(self):
        """Resume failed / cancelled downloads from the data already on disk."""
        for j in self._target_jobs():
            if j.state in ("failed", "cancelled"):
                j.reset(fresh=False)
                j.status = "Queued - will resume"
                self._refresh_row(j)
        self._update_actions()
        self._render_detail(force=True)

    def restart_selected(self):
        """Throw away partial data and download again from 0%."""
        jobs = [j for j in self._target_jobs() if j.state in ("failed", "cancelled", "done")]
        if not jobs:
            return
        done = [j for j in jobs if j.state == "done"]
        if done and not messagebox.askyesno(
                "Restart finished downloads?",
                f"{len(done)} finished download(s) will be downloaded again and their files overwritten.\n\n"
                "Continue?"):
            return
        for j in jobs:
            j.reset(fresh=True)
            j.status = "Queued - restarting from 0%"
            self._refresh_row(j)
        self._update_actions()
        self._render_detail(force=True)

    def failed_jobs(self):
        return [j for j in self.jobs.values() if j.state == "failed"]

    def restart_all_failed(self):
        """One click: restart EVERY download whose state is Failed (no need to tick them one by one)."""
        jobs = self.failed_jobs()
        if not jobs:
            self.flash("No failed downloads to restart")
            return
        for j in jobs:
            j.auto_tries = 0
            j.not_before = 0.0
            j.reset(fresh=True)
            j.status = "Queued - restarting from 0%"
            self._refresh_row(j)
        self.flash(f"Restarting {len(jobs)} failed download(s)")
        self._update_actions()
        self._render_detail(force=True)

    def _update_restart_failed(self):
        """Keep the one-click button's count and colour current (red only while something has failed)."""
        n = len(self.failed_jobs())
        if n == self._restart_failed_n:
            return
        self._restart_failed_n = n
        self.btn_restart_failed.color = T.RED if n else T.MUTED
        self.btn_restart_failed.set_text(f"\u21BB Restart all failed ({n})" if n else "\u21BB Restart all failed")
        self.btn_restart_failed._wake()

    def _drop(self, jobs):
        for j in jobs:
            iid = str(j.id)
            if iid in self.jobs:
                try:
                    self.tree.delete(iid)
                except tk.TclError:
                    pass
                del self.jobs[iid]
            self.checked.discard(iid)
            if self.detail_job is j:
                self.detail_job = None
        self._render_detail(force=True)
        self._update_actions()

    def remove_selected(self):
        """Delete the ticked rows from the list, whatever their state (downloaded files are NOT deleted).
        Running / queued rows are stopped first."""
        jobs = self._target_jobs()
        if not jobs:
            return
        live = [j for j in jobs if j.state in ("queued", "running")]
        if live and not messagebox.askyesno(
                "Delete active downloads?",
                f"{len(live)} download(s) are still queued or running. They will be stopped and "
                "taken off the list.\n\nFiles already on disk are not deleted. Continue?"):
            return
        for j in live:
            j.cancel_flag = True
            if j.state == "running":
                try:
                    j.cancel()
                except Exception:
                    pass
            j.state, j.status = "cancelled", "Deleted"
        self._drop(jobs)

    def clear_finished(self):
        self._drop([j for j in self.jobs.values() if j.state in ("done", "failed", "cancelled")])
