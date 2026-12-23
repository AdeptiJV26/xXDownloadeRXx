"""Dialog window: diagnostics."""
import os
import queue
import threading

import tkinter as tk
from tkinter import filedialog
from tkinter import messagebox
from tkinter import ttk

from dlp.ui import theme as T
from dlp.constants import APP_DIR
from dlp.diagnostics import build_support_zip, collect_diagnostics, format_report
from dlp.ui.theme import dark_titlebar, sized
from dlp.ui.widgets import Heading, NeonButton


# --------------------------------------------------------------------------
# dialog: diagnostics, repair, support bundle
# --------------------------------------------------------------------------
class DiagnosticsDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app, self.res, self.closed = app, [], False
        self.results = queue.Queue()
        self.configure(bg=T.BG)
        self.title("Diagnostics and repair")
        self.geometry(sized(self, 940, 600))
        self.minsize(760, 440)
        self.transient(app)

        Heading(self, "DIAGNOSTICS").pack(anchor="w", padx=12, pady=(12, 2))
        self.summary = tk.Label(self, text="", bg=T.BG, fg=T.CYAN, font=T.FONT)
        self.summary.pack(anchor="w", padx=12)
        mid = tk.Frame(self, bg=T.BG)
        mid.pack(fill="both", expand=True, padx=12, pady=8)
        self.txt = tk.Text(mid, wrap="word", font=T.FONT_LOG, bg=T.DEEP, fg=T.TEXT, relief="flat", padx=10, pady=8,
                           highlightthickness=1, highlightbackground=T.EDGE, state="disabled", cursor="arrow")
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        self.txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for tag, color in (("ok", T.GREEN), ("warn", T.YELLOW), ("bad", T.RED), ("info", T.MUTED), ("head", T.CYAN)):
            self.txt.tag_configure(tag, foreground=color)

        r1 = tk.Frame(self, bg=T.BG)
        r1.pack(fill="x", padx=12, pady=(0, 4))
        NeonButton(r1, "Re-check", self.run_checks, color=T.CYAN).pack(side="left")
        NeonButton(r1, "Repair (run installer)", self._repair, color=T.YELLOW).pack(side="left", padx=6)
        NeonButton(r1, "Update yt-dlp", self._update, color=T.GREEN).pack(side="left")
        NeonButton(r1, "Open app folder", self._open_folder, color=T.MUTED).pack(side="left", padx=6)
        self.autoupd_var = tk.BooleanVar(value=bool(app.settings.get("check_app_updates", True)))
        ttk.Checkbutton(r1, text="Check for app updates once a day", variable=self.autoupd_var,
                        command=lambda: app.settings.update(check_app_updates=bool(self.autoupd_var.get()))
                        ).pack(side="left", padx=12)
        r2 = tk.Frame(self, bg=T.BG)
        r2.pack(fill="x", padx=12, pady=(0, 12))
        NeonButton(r2, "Check for app update", lambda: self.app.check_app_update(False), color=T.GREEN).pack(side="left")
        NeonButton(r2, "Undo last update", self.app.undo_app_update, color=T.YELLOW).pack(side="left", padx=6)
        NeonButton(r2, "Copy report", self._copy, color=T.MUTED).pack(side="left")
        NeonButton(r2, "Save support bundle (.zip)...", self._bundle, color=T.MAGENTA).pack(side="left", padx=6)
        NeonButton(r2, "Close", self.close, color=T.MAGENTA).pack(side="right")

        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(50, lambda: dark_titlebar(self))
        self.run_checks()
        self.after(200, self._poll)

    def _write(self, parts):
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        for tag, text in parts:
            self.txt.insert("end", text, tag)
        self.txt.config(state="disabled")

    def run_checks(self):
        self.summary.config(text="checking... (starting the tools takes a few seconds)")
        self._write([("head", "Checking components...\n")])
        out_dir = self.app.out_var.get()

        def work():
            try:
                self.results.put(collect_diagnostics(out_dir))
            except Exception as e:  # never let the dialog hang
                self.results.put([("bad", "Diagnostics", f"the check itself crashed: {e}")])

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        if self.closed:
            return
        try:
            self.res = self.results.get_nowait()
            self._show()
        except queue.Empty:
            pass
        self.after(200, self._poll)

    def _show(self):
        icon = {"ok": "\u2714", "warn": "\u26A0", "bad": "\u2716", "info": "\u2022"}
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        for lv, name, detail in self.res:
            self.txt.insert("end", f"{icon.get(lv, '?')}  {name}: ", lv)
            self.txt.insert("end", detail + "\n", "info" if lv == "info" else "")
        self.txt.config(state="disabled")
        bad = sum(1 for lv, _, _ in self.res if lv == "bad")
        warn = sum(1 for lv, _, _ in self.res if lv == "warn")
        if bad:
            self.summary.config(text=f"{bad} problem(s) found - press Repair", fg=T.RED)
        elif warn:
            self.summary.config(text=f"{warn} warning(s) - see below", fg=T.YELLOW)
        else:
            self.summary.config(text="everything looks healthy", fg=T.GREEN)

    def _repair(self):
        self.app.repair(parent=self)

    def _update(self):
        self.app.update_ytdlp(False)
        messagebox.showinfo("Update started", "yt-dlp is being updated. Watch the status bar at the bottom of the "
                            "main window, then press Re-check.", parent=self)

    def _open_folder(self):
        try:
            os.startfile(APP_DIR)  # Windows only
        except Exception as e:
            messagebox.showerror("Cannot open folder", str(e), parent=self)

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append(format_report(self.res))
        messagebox.showinfo("Copied", "The report is on your clipboard.", parent=self)

    def _bundle(self):
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".zip",
                                            initialfile="windows-dlp-support.zip",
                                            filetypes=[("Zip file", "*.zip")])
        if not path:
            return
        include = messagebox.askyesno("Include your download list?",
                                      "queue.json contains the links of your unfinished downloads.\n\n"
                                      "Include it? (Choose No if the links are private.)", parent=self)
        try:
            build_support_zip(path, format_report(self.res), include)
        except OSError as e:
            messagebox.showerror("Could not save", str(e), parent=self)
            return
        messagebox.showinfo("Saved", f"Support bundle saved to:\n{path}", parent=self)

    def close(self):
        self.closed = True
        self.destroy()
