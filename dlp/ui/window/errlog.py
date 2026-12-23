"""The Error Logs compartment: its own focus area next to Setup, with readable and raw reports."""
import os
import time

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from dlp import errorreport as ER
from dlp.constants import APP_DIR
from dlp.ui import theme as T
from dlp.ui.widgets import NeonButton, section, style_listbox

APP_ENTRY = "app"                       # list entry for the app's own crash log


class ErrorLogMixin:
    """Setup / Error Logs focus switch. Setup is the default."""

    def _build_focusbar(self):
        self.compartment = "setup"
        self.err_sel, self.err_view = None, "simple"
        self._err_sig, self._err_ids = None, []
        bar = self.focusbar = tk.Frame(self.tab_bar, bg=T.BG)
        bar.pack(side="right", pady=(0, 3))
        self.btn_comp_setup = NeonButton(bar, "\u2699 Setup", self._focus_setup, color=T.CYAN)
        self.btn_comp_setup.selected = True
        self.btn_comp_setup._wake()
        self.btn_comp_setup.pack(side="left")
        self.btn_comp_errors = NeonButton(bar, "\u26A0 Error Logs", lambda: self.show_compartment("errors"),
                                          color=T.MUTED)
        self.btn_comp_errors.pack(side="left", padx=(6, 0))

    def _build_errlog(self):
        self.errpage = section(self.page_dl, "ERROR LOGS", "What failed, why, and what to do")
        top = tk.Frame(self.errpage, bg=T.BG)
        top.pack(fill="x", padx=10, pady=(8, 4))
        self.btn_err_simple = NeonButton(top, "Understandable report", lambda: self._err_set_view("simple"))
        self.btn_err_simple.pack(side="left")
        self.btn_err_simple.selected = True
        self.btn_err_simple._wake()
        self.btn_err_raw = NeonButton(top, "Raw report", lambda: self._err_set_view("raw"), color=T.MUTED)
        self.btn_err_raw.pack(side="left", padx=(6, 0))
        NeonButton(top, "Save all", lambda: self._err_save(True), color=T.GREEN).pack(side="right")
        NeonButton(top, "Save report", lambda: self._err_save(False), color=T.GREEN).pack(side="right", padx=6)
        NeonButton(top, "Copy", self._err_copy, color=T.YELLOW).pack(side="right")
        NeonButton(top, "Restart this", self._err_restart_one, color=T.YELLOW).pack(side="right", padx=6)
        NeonButton(top, "\u21BB Restart all failed", self.restart_all_failed, color=T.RED).pack(side="right")
        body = tk.Frame(self.errpage, bg=T.BG)
        body.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.err_list = tk.Listbox(body, exportselection=False, width=30, height=6)
        style_listbox(self.err_list)
        self.err_list.pack(side="left", fill="y", padx=(0, 8))
        self.err_list.bind("<<ListboxSelect>>", self._err_pick)
        self.err_txt = tk.Text(body, height=6, width=20, wrap="word", font=T.FONT_LOG, bg=T.DEEP, fg=T.TEXT,
                               relief="flat", padx=10, pady=8, highlightthickness=1,
                               highlightbackground=T.EDGE, state="disabled", cursor="arrow")
        sb = ttk.Scrollbar(body, orient="vertical", command=self.err_txt.yview)
        self.err_txt.configure(yscrollcommand=sb.set)
        self.err_txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for tag, color, bold in (("head", T.CYAN, True), ("err", T.RED, False), ("hint", T.GREEN, False),
                                 ("dim", T.MUTED, False), ("text", T.TEXT, False)):
            self.err_txt.tag_configure(tag, foreground=color, font=T.FONT_LOG_B if bold else T.FONT_LOG)

    # ---------------- switching focus ----------------
    def show_compartment(self, name):
        """Expand the chosen compartment and fold the other one."""
        if name == self.compartment:
            return
        self.compartment = name
        for key, btn, color in (("setup", self.btn_comp_setup, T.CYAN), ("errors", self.btn_comp_errors, T.RED)):
            btn.color = color if key == name else T.MUTED
            btn.selected = key == name            # the chosen compartment is drawn filled
            btn._wake()
        self._stop_slide()
        if name == "errors":
            self.setup_wrap.pack_forget()
            self._hide_detail()
            self.tree.configure(height=3)                 # the queue shrinks to give the logs the room
            self.f4.pack_configure(expand=False)
            self.errpage.pack(fill="both", expand=True, padx=16, pady=(8, 0), before=self.f4)
            self._err_sig = None
            self._update_errlog()
        else:
            self.errpage.pack_forget()
            self.tree.configure(height=4)
            self.f4.pack_configure(expand=True)
            if self.setup_open:
                self.setup_wrap.pack(fill="x", before=self.f4)
            self.after(60, self._fit_layout)
        self.after_idle(self._place_bars)

    # ---------------- contents ----------------
    def _err_app_log(self):
        path = os.path.join(APP_DIR, "crash.log")
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()[-20000:]
        except OSError:
            return ""

    def _update_errlog(self):
        """Keep the badge, the list and the report current. Cheap when nothing changed."""
        jobs = self.failed_jobs()
        for j in jobs:
            if not getattr(j, "failed_at", None) and not j.notified:
                j.failed_at = time.time()
        n = len(jobs)
        self.btn_comp_errors.set_text(f"\u26A0 Error Logs ({n})" if n else "\u26A0 Error Logs")
        if self.compartment != "errors":
            if n:                                         # red badge while something needs attention
                self.btn_comp_errors.color = T.RED
                self.btn_comp_errors._wake()
            elif self.btn_comp_errors.color != T.MUTED:
                self.btn_comp_errors.color = T.MUTED
                self.btn_comp_errors._wake()
            return
        ids = [str(j.id) for j in jobs]
        if self._err_app_log():
            ids.append(APP_ENTRY)
        if self.err_sel not in ids:
            self.err_sel = ids[0] if ids else None
        sig = (tuple(ids), self.err_sel, self.err_view,
               tuple((j.title, len(j.errors), len(j.warnings), j.rc) for j in jobs))
        if sig == self._err_sig:
            return
        self._err_sig, self._err_ids = sig, ids
        self.err_list.delete(0, "end")
        for i in ids:
            self.err_list.insert("end", "Application errors" if i == APP_ENTRY else
                                 f"#{i}  {self.jobs[i].title[:60]}")
        if self.err_sel in ids:
            self.err_list.selection_set(ids.index(self.err_sel))
        self._err_show()

    def _err_segments(self):
        if self.err_sel == APP_ENTRY:
            text = self._err_app_log()
            if self.err_view == "raw":
                return [("text", text)]
            last = text.strip().splitlines()[-1] if text.strip() else ""
            return [("head", "WHAT HAPPENED\n"), ("err", "Windows-DLP itself hit an unexpected error.\n"),
                    ("head", "\nWHY IT HAPPENED\n"),
                    ("text", "This is a fault inside the app, not in your link. Last line recorded:\n" + last + "\n"),
                    ("head", "\nWHAT TO DO\n"),
                    ("hint", "\u2022 If the app works now, nothing is needed. If it repeats, save this report and "
                             "send it to whoever maintains your copy.\n")]
        j = self.jobs.get(self.err_sel)
        if j is None:
            return [("dim", "No errors. Failed downloads will appear here.\n")]
        return ER.simple_report(j) if self.err_view == "simple" else ER.raw_report(j)

    def _err_show(self):
        t = self.err_txt
        t.config(state="normal")
        t.delete("1.0", "end")
        for tag, text in self._err_segments():
            t.insert("end", text, tag)
        t.config(state="disabled")

    def _err_set_view(self, view):
        self.err_view = view
        for key, btn in (("simple", self.btn_err_simple), ("raw", self.btn_err_raw)):
            btn.color = T.CYAN if key == view else T.MUTED
            btn.selected = key == view
            btn._wake()
        self._update_errlog()

    def _err_pick(self, _e=None):
        sel = self.err_list.curselection()
        if sel and sel[0] < len(self._err_ids):
            self.err_sel = self._err_ids[sel[0]]
            self._update_errlog()

    def _err_restart_one(self):
        j = self.jobs.get(self.err_sel)
        if j is None or j.state != "failed":
            self.flash("Select a failed download first")
            return
        j.auto_tries, j.not_before = 0, 0.0
        j.reset(fresh=True)
        j.status = "Queued - restarting from 0%"
        self._refresh_row(j)
        self._update_actions()

    def _err_copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.err_txt.get("1.0", "end-1c"))
        self.flash("Report copied")

    def _err_save(self, everything):
        jobs = self.failed_jobs()
        if everything:
            app = self._err_app_log()
            text = ER.full_report(jobs) + ("\nAPPLICATION ERRORS\n" + app if app else "")
            name = "windows-dlp-all-errors"
            if not jobs and not app:
                self.flash("There are no errors to save")
                return
        else:
            if self.err_sel is None:
                self.flash("There is no report to save")
                return
            text = ER.plain(self._err_segments())
            name = f"windows-dlp-error-{self.err_view}"
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".txt",
                                            initialfile=f"{name}-{time.strftime('%Y%m%d-%H%M')}.txt",
                                            filetypes=[("Text file", "*.txt")])
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                self.flash("Report saved")
            except OSError as e:
                messagebox.showerror("Save failed", str(e), parent=self)
