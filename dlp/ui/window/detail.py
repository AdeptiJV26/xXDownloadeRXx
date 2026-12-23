"""The detail / log pane under the download table."""
import tkinter as tk
from tkinter import filedialog
from tkinter import messagebox

from dlp.ui import theme as T
from dlp.ui.theme import dark_titlebar, sized
from dlp.ui.widgets import NeonButton


class DetailMixin:
    """The detail / log pane under the download table."""

    # ---------------- details panel (full error text) ----------------
    def _render_detail(self, force=False):
        j = self.detail_job
        if getattr(self, "compartment", "setup") != "setup" or (j is not None and j.state == "failed"):
            if j is not None and j.state == "failed":
                self.err_sel = str(j.id)          # failures are explained in the Error Logs compartment
            self._hide_detail()
            return
        if j is None or str(j.id) not in self.jobs or j.state not in ("cancelled", "done"):
            self._hide_detail()
            return
        sig = (j.id, j.state, len(j.errors), len(j.warnings), j.rc, j.status, j.check_level)
        if not force and sig == self._detail_sig and self.detail_open:
            return
        self._detail_sig = sig
        if not self.detail_open:
            self.detail.pack(side="bottom", fill="x", padx=12, pady=(0, 4), before=self.f4)
            self.detail_open = True
        color, label = {"failed": (T.RED, "\u2716 FAILED"), "cancelled": (T.YELLOW, "\u25A0 CANCELLED"),
                        "done": (T.GREEN, "\u2714 DONE")}[j.state]
        self.detail_title.config(text=f"{label}   {j.title[:90]}", fg=color)
        t = self.detail_txt
        t.config(state="normal")
        t.delete("1.0", "end")
        for tag, text in j.detail_segments():
            t.insert("end", text, tag)
        t.config(state="disabled")
        t.yview_moveto(0)
        self._apply_detail_size()

    def _apply_detail_size(self):
        """Collapsed = 4 lines. 'Show more' appears only when the text is longer and expands the box downward."""
        t = self.detail_txt
        small = self.winfo_height() < 600
        base = 3 if small else 4
        room = max(base, (self.winfo_height() - 420) // 15)       # never let it swallow the whole window
        t.config(height=min(16, room) if self.detail_expanded else base)
        self.update_idletasks()
        longer = True
        for opt in ("displaylines", "-displaylines"):
            try:
                n = t.count("1.0", "end-1c", opt)
                longer = bool(n) and n[0] > base
                break
            except tk.TclError:
                continue
        self.more_btn.pack_forget()
        if longer or self.detail_expanded:
            self.more_btn.set_text("Show less" if self.detail_expanded else "Show more")
            self.more_btn.pack(side="right", padx=6)

    def _toggle_detail(self):
        self.detail_expanded = not self.detail_expanded
        self._apply_detail_size()

    def _hide_detail(self, forget=False):
        if self.detail_open:
            self.detail.pack_forget()
            self.detail_open = False
        if forget:
            self.detail_job = None

    def _copy_detail(self):
        self.clipboard_clear()
        self.clipboard_append(self.detail_txt.get("1.0", "end-1c"))
        self.copy_btn.set_text("Copied!")
        self.after(1200, lambda: self.copy_btn.set_text("Copy"))

    def _show_log(self, _e=None):
        j = self.detail_job
        if j is None:
            jobs = self._target_jobs()
            j = jobs[0] if jobs else None
        if j is not None:
            self._open_log(j)

    def _open_log(self, j):
        win = tk.Toplevel(self)
        win.configure(bg=T.BG)
        win.title(f"Log - {j.title[:70]}")
        win.geometry(sized(win, 900, 480))
        bar = tk.Frame(win, bg=T.BG)
        bar.pack(side="bottom", fill="x", padx=8, pady=6)
        t = tk.Text(win, wrap="word", font=T.FONT_LOG, bg=T.DEEP, fg=T.GREEN,
                    insertbackground=T.GREEN, relief="flat", padx=10, pady=8, highlightthickness=0)
        t.pack(fill="both", expand=True)
        t.insert("1.0", "\n".join(j.log[-800:]) or "(nothing logged yet)")
        t.configure(state="disabled")

        def copy_all():
            self.clipboard_clear()
            self.clipboard_append(t.get("1.0", "end-1c"))

        def save_as():
            f = filedialog.asksaveasfilename(parent=win, defaultextension=".txt",
                                             initialfile="windows-dlp-log.txt",
                                             filetypes=[("Text file", "*.txt")])
            if f:
                try:
                    with open(f, "w", encoding="utf-8") as fh:
                        fh.write(t.get("1.0", "end-1c"))
                except OSError as e:
                    messagebox.showerror("Save failed", str(e), parent=win)

        NeonButton(bar, "Copy all", copy_all, color=T.YELLOW).pack(side="left")
        NeonButton(bar, "Save as...", save_as).pack(side="left", padx=6)
        NeonButton(bar, "Close", win.destroy, color=T.MAGENTA).pack(side="right")
        win.after(50, lambda: dark_titlebar(win))
