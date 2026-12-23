"""'Skip videos I already downloaded': the switch, the counter and 'Forget all'."""
import os

from tkinter import messagebox

from dlp import archive
from dlp.constants import ARCHIVE_FILE
from dlp.log import get_logger

log = get_logger(__name__)


class ArchiveMixin:
    """The list itself is kept by yt-dlp (--download-archive); this only shows and clears it."""

    def _archive_changed(self):
        self.settings["use_archive"] = bool(self.archive_var.get())
        log.info("download archive %s", "on" if self.archive_var.get() else "off")
        self._archive_refresh(force=True)

    def _archive_refresh(self, force=False):
        try:
            st = os.stat(ARCHIVE_FILE)
            sig = (st.st_mtime_ns, st.st_size)
        except OSError:
            sig = None
        if not force and sig == getattr(self, "_archive_sig", 0):
            return
        self._archive_sig = sig
        n = archive.count(ARCHIVE_FILE) if sig else 0
        text = f"{n:,} remembered" if n else "list is empty"
        if self.archive_var.get():
            text += "  -  Restart downloads a video again anyway"
        self.archive_lbl.config(text=text)

    def _archive_tick(self):
        try:
            self._archive_refresh()
            self.after(4000, self._archive_tick)
        except Exception:                               # noqa: BLE001 - the window is closing
            pass

    def _archive_forget(self):
        n = archive.count(ARCHIVE_FILE)
        if not n:
            messagebox.showinfo("Download archive", "The list is already empty.", parent=self)
            return
        if not messagebox.askyesno(
                "Forget all downloads?",
                f"The app remembers {n:,} downloaded videos.\n\nForgetting them means pasting an old link "
                "downloads it again. Your files are not touched.\n\nA backup of the list is kept "
                "(download-archive.txt.bak).\n\nForget them all?", icon="warning", parent=self):
            return
        try:
            archive.forget_all(ARCHIVE_FILE)
        except OSError as e:
            messagebox.showerror("Download archive", f"Could not clear the list:\n{e}", parent=self)
            return
        self._archive_refresh(force=True)
        self.events.put(("flash", f"Forgot {n:,} downloaded videos"))
