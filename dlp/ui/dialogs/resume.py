"""Dialog window: resume."""
import tkinter as tk

from dlp.ui import theme as T
from dlp.ui.theme import dark_titlebar
from dlp.ui.widgets import NeonButton, style_listbox
from dlp.util import short_text


class ResumeDialog(tk.Toplevel):
    def __init__(self, app, jobs):
        super().__init__(app)
        self.result = "keep"
        self.configure(bg=T.BG)
        self.title("Unfinished downloads")
        self.transient(app)
        self.resizable(False, False)
        tk.Label(self, text=f"{len(jobs)} download(s) were not finished last time", bg=T.BG, fg=T.MAGENTA,
                 font=T.FONT_B).pack(anchor="w", padx=16, pady=(14, 4))
        lb = tk.Listbox(self, width=80, height=min(8, len(jobs)), exportselection=False)
        style_listbox(lb)
        for j in jobs[:60]:
            lb.insert("end", f"{short_text(j.title, 52):<54} {j.format_label()}")
        lb.pack(padx=16, pady=4)
        tk.Label(self, bg=T.BG, fg=T.MUTED, font=T.FONT_S, justify="left",
                 text="Resume continues from the data already saved, so nothing is downloaded twice.\n"
                      "Keep in list: they appear paused and you tick them later.   "
                      "Discard: forget them (partial files stay in the folder).").pack(
            anchor="w", padx=16, pady=(4, 0))
        row = tk.Frame(self, bg=T.BG)
        row.pack(fill="x", padx=16, pady=14)
        NeonButton(row, "Resume all", lambda: self._set("resume"), color=T.GREEN, big=True).pack(side="left")
        NeonButton(row, "Keep in list", lambda: self._set("keep"), color=T.YELLOW).pack(side="left", padx=10)
        NeonButton(row, "Discard", lambda: self._set("discard"), color=T.RED).pack(side="right")
        self.protocol("WM_DELETE_WINDOW", lambda: self._set("keep"))
        self.after(50, lambda: dark_titlebar(self))
        try:
            self.grab_set()
        except tk.TclError:
            pass
        app.wait_window(self)

    def _set(self, result):
        self.result = result
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
