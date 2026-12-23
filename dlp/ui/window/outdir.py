"""The output-folder picker and its health checks."""
import os

from tkinter import filedialog
from tkinter import messagebox

from dlp.ui import theme as T
from dlp.disk import check_folder
from dlp.folders import clean_dir, known_folder


class OutputDirMixin:
    """The output-folder picker and its health checks."""

    # ---------------- save folder ----------------
    def _browse(self):
        start = clean_dir(self.out_var.get())
        while start and not os.path.isdir(start):
            parent = os.path.dirname(start)
            if parent == start:
                start = ""
                break
            start = parent
        d = filedialog.askdirectory(initialdir=start or known_folder("Downloads"),
                                    title="Choose where to save downloads (use 'Make New Folder' if needed)",
                                    parent=self)
        if d:
            self._set_dir(d)

    def _set_dir(self, path):
        self.out_var.set(os.path.normpath(path))
        self._dir_check()

    def _normalize_dir(self):
        p = clean_dir(self.out_var.get())
        if p and p != self.out_var.get():
            self.out_var.set(p)
        self._dir_check()

    def _schedule_dir_check(self):
        if self._dir_job:
            self.after_cancel(self._dir_job)
        self._dir_job = self.after(400, self._dir_check)

    def _dir_check(self):
        self._dir_job = None
        level, msg = check_folder(self.out_var.get())
        color = {"ok": T.GREEN, "low": T.YELLOW, "bad": T.RED}[level]
        icon = {"ok": "\u2714", "low": "\u26A0", "bad": "\u2716"}[level]
        self.dir_info.config(text=f"{icon} {msg}", fg=color)
        return level, msg

    def _remember_dir(self, d):
        rec = [x for x in self.settings.get("recent_dirs", []) if os.path.normcase(x) != os.path.normcase(d)]
        rec.insert(0, d)
        self.settings["recent_dirs"] = rec[:8]
        self.out_cb["values"] = self.settings["recent_dirs"]

    def _open_folder(self):
        d = clean_dir(self.out_var.get())
        if not d:
            return
        if not os.path.isdir(d) and not messagebox.askyesno("Folder does not exist",
                                                            f"{d}\n\nCreate this folder now?"):
            return
        try:
            os.makedirs(d, exist_ok=True)
            os.startfile(d)  # Windows only
        except Exception as e:
            messagebox.showerror("Cannot open folder", str(e))

    def _resolve_outdir(self):
        """Pick, check and (if needed) create the save folder. Returns a path, or None to stop."""
        if self.ask_var.get():
            d = filedialog.askdirectory(initialdir=clean_dir(self.out_var.get()) or known_folder("Downloads"),
                                        title="Where should this batch be saved?", parent=self)
            if not d:
                return None
            self._set_dir(d)
        level, msg = self._dir_check()
        outdir = clean_dir(self.out_var.get())
        if level == "bad":
            messagebox.showerror("Cannot use that folder",
                                 msg + "\n\nPick another folder with Browse or a Quick pick button.")
            return None
        if level == "low" and not messagebox.askyesno("Low disk space", msg + "\n\nDownload anyway?"):
            return None
        try:
            os.makedirs(outdir, exist_ok=True)
        except OSError as e:
            messagebox.showerror("Bad folder", f"Cannot use that save folder:\n{e}")
            return None
        self._remember_dir(outdir)
        return outdir
