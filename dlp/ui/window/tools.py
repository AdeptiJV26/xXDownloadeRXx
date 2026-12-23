"""Dialog openers and appearance changes (diagnostics, bandwidth, appearance)."""
import os
import subprocess
import sys

import tkinter as tk
from tkinter import messagebox

from dlp.constants import APP_DIR, LAUNCHER, NOWIN
from dlp.ui.dialogs.appearance import AppearanceDialog
from dlp.ui.dialogs.bandwidth import BandwidthDialog
from dlp.ui.dialogs.diagnostics import DiagnosticsDialog


class ToolsMixin:
    """Dialog openers and appearance changes (diagnostics, bandwidth, appearance)."""

    # ---------------- diagnostics / repair ----------------
    def open_diagnostics(self):
        DiagnosticsDialog(self)

    def repair(self, parent=None):
        if not messagebox.askyesno(
                "Repair",
                "The app will close and the installer will run. It tests every component and fixes only what "
                "is missing or damaged.\n\nUnfinished downloads are saved and can be resumed afterwards.\n\n"
                "Continue?", parent=parent or self):
            return
        self._persist(stop_running=True)
        try:
            os.startfile(os.path.join(APP_DIR, "INSTALL.bat"))  # Windows only
        except Exception as e:
            messagebox.showerror("Cannot start the installer", str(e))
            return
        self.destroy()

    def open_bandwidth(self):
        dlg = self._bw_dialog
        try:
            if dlg is not None and dlg.winfo_exists():
                dlg.deiconify()
                dlg.lift()
                dlg.focus_force()
                return
        except tk.TclError:
            pass
        self._bw_dialog = BandwidthDialog(self)

    def open_appearance(self):
        dlg = getattr(self, "_appear_dialog", None)
        try:
            if dlg is not None and dlg.winfo_exists():
                dlg.deiconify()
                dlg.lift()
                dlg.focus_force()
                return
        except tk.TclError:
            pass
        self._appear_dialog = AppearanceDialog(self)

    def apply_appearance(self, vals):
        """Save the chosen theme and fonts, then start the app again so every window uses them.
        Returns False when the person decides to wait (nothing is changed then)."""
        running = [j for j in self.jobs.values() if j.state == "running"]
        if running and not messagebox.askyesno(
                "Restart to apply",
                f"{len(running)} download(s) are running. The app has to restart to change its look.\n\n"
                "They are saved, and you will be offered to resume them. Restart now?",
                parent=getattr(self, "_appear_dialog", None) or self):
            return False
        self.settings.update(vals)
        self._persist(stop_running=True)
        try:
            subprocess.Popen([sys.executable, LAUNCHER], cwd=APP_DIR, creationflags=NOWIN)
        except OSError as e:
            messagebox.showerror("Could not restart",
                                 f"The new look is saved, but the app could not start itself again:\n{e}\n\n"
                                 "Close this window and open the app with START.bat.",
                                 parent=getattr(self, "_appear_dialog", None) or self)
            return False
        self.destroy()
        return True
