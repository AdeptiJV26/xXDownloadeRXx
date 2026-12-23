"""Hover tips for the download table: the cells stay short, the full story appears after a short pause."""
import tkinter as tk

from dlp.tiptext import format_tip, size_tip
from dlp.ui import theme as T

TIP_DELAY_MS = 450
TIP_WRAP = 460


class HoverTip:
    """One small borderless window, reused for every tip."""

    def __init__(self, master):
        self.master = master
        self.win = None
        self.label = None

    def show(self, text, x, y):
        try:
            if self.win is None:
                self.win = tk.Toplevel(self.master)
                self.win.withdraw()
                self.win.overrideredirect(True)
                try:
                    self.win.attributes("-topmost", True)
                except tk.TclError:
                    pass
                frame = tk.Frame(self.win, bg=T.EDGE, padx=1, pady=1)
                frame.pack()
                self.label = tk.Label(frame, text="", justify="left", anchor="w", bg=T.DEEP, fg=T.TEXT,
                                      font=T.FONT_S, padx=10, pady=6, wraplength=TIP_WRAP)
                self.label.pack()
            self.label.config(text=text)
            self.win.update_idletasks()
            w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
            sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
            x = max(0, min(x, sw - w - 8))
            y = y if y + h + 8 <= sh else max(0, y - h - 36)          # no room below: show above the pointer
            self.win.geometry(f"+{int(x)}+{int(y)}")
            self.win.deiconify()
        except tk.TclError:
            self.win = None

    def hide(self):
        try:
            if self.win is not None:
                self.win.withdraw()
        except tk.TclError:
            self.win = None


class TipsMixin:
    """Tips for the queue table. A cell shows one short value; the tip adds what used to be squeezed into it."""

    def _init_row_tips(self):
        self._tip = HoverTip(self)
        self._tip_key = None
        self._tip_job = None
        tree = self.tree
        tree.bind("<Motion>", self._tree_motion, add="+")
        for ev in ("<Leave>", "<ButtonPress>", "<MouseWheel>", "<KeyPress>"):
            tree.bind(ev, self._tip_hide, add="+")

    # ---- plumbing ----
    def _tip_hide(self, _e=None):
        job = getattr(self, "_tip_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except (tk.TclError, ValueError):
                pass
            self._tip_job = None
        self._tip_key = None
        tip = getattr(self, "_tip", None)
        if tip is not None:
            tip.hide()

    def _tip_request(self, key, iid, col, x_root, y_root):
        """Called on every pointer move over a cell. Restarts the wait only when the pointer enters a new cell."""
        if key == self._tip_key:
            return
        self._tip_hide()
        self._tip_key = key
        self._tip_job = self.after(TIP_DELAY_MS, lambda: self._tip_show(key, iid, col, x_root, y_root))

    def _tip_show(self, key, iid, col, x_root, y_root):
        self._tip_job = None
        if key != self._tip_key:
            return
        text = self._tip_text(iid, col)
        if text:
            self._tip.show(text, x_root + 14, y_root + 20)

    def _tree_motion(self, e):
        try:
            if self.tree.identify_region(e.x, e.y) == "heading":
                col = self.tree.column(self.tree.identify_column(e.x), "id")
                text = HEADING_TIPS.get(col)
                key = ("head", col)
                if text:
                    self._tip_request(key, None, col, e.x_root, e.y_root)
                else:
                    self._tip_hide()
                return
            iid = self.tree.identify_row(e.y)
            col = self.tree.column(self.tree.identify_column(e.x), "id")
        except (tk.TclError, ValueError):
            self._tip_hide()
            return
        if not iid or iid not in self.jobs or col in ("sel", "id"):
            self._tip_hide()
            return
        self._tip_request((iid, col), iid, col, e.x_root, e.y_root)

    def _bar_motion(self, iid, e):
        """Pointer moved over a progress-bar canvas (it sits on top of the PROGRESS cell)."""
        if iid in self.jobs:
            self._tip_request((iid, "pct"), iid, "pct", e.x_root, e.y_root)

    # ---- the text ----
    def _tip_text(self, iid, col):
        if iid is None:
            return HEADING_TIPS.get(col, "")
        j = self.jobs.get(iid)
        if j is None:
            return ""
        if col == "title":
            lines = [j.title] if j.title and j.title != j.url else []
            lines.append(j.url)
            if j.site:
                lines.append(f"Site: {j.site}")
            return "\n".join(lines)
        if col == "format":
            return format_tip(j)
        if col == "status":
            return self._status_tip(j)
        if col == "size":
            return size_tip(j)
        if col == "pct":
            return self._progress_tip(j)
        if col == "speed":
            return self._speed_tip(j)
        if col == "eta":
            return "Estimated time left for the current file." if j.eta else ""
        return ""

    @staticmethod
    def _status_tip(j):
        lines = [j.status]
        if j.state == "failed" and j.errors:
            lines.append("")
            lines.append(j.errors[0][:300])
            lines.append("")
            lines.append("Select the row to see the full explanation and what to try.")
        elif j.state == "done" and j.check_notes:
            lines.append("")
            lines += [str(n[-1]) if isinstance(n, (list, tuple)) and n else str(n) for n in j.check_notes[:3]]
        elif j.state == "queued" and j.parked:
            lines.append("Paused - it carries on automatically.")
        return "\n".join(x for x in lines if x is not None).strip()

    @staticmethod
    def _progress_tip(j):
        if not j.parts:
            return f"{j.pct}" if j.pct else ""
        lines = []
        for q in j.parts:
            name = (q.get("label") or "File").title()
            row = f"{name}: {q.get('pct', 0):.0f}%"
            if q.get("total"):
                row += f"   ({_short(q.get('done', 0))} of {'about ' if q.get('est') else ''}{_short(q['total'])})"
            lines.append(row)
        return "\n".join(lines)

    @staticmethod
    def _speed_tip(j):
        lines = []
        if j.speed:
            lines.append(f"Now: {j.speed}")
        if j.peak:
            from dlp.util import fmt_rate
            lines.append(f"Peak: {fmt_rate(j.peak)}")
            if j.net_bytes and j.net_secs >= 1:
                lines.append(f"Average: {fmt_rate(j.net_bytes / j.net_secs)}")
        return "\n".join(lines)


def _short(n):
    from dlp.util import fmt_size
    return fmt_size(n)


HEADING_TIPS = {
    "title": "The video title (the link until the title is known). Hover a row for the full link.",
    "format": "File type and quality. Hover a row for the code and extras.",
    "status": "What the download is doing. Hover a row for the full message.",
    "size": "Expected size. Hover a row for what has arrived so far.",
    "pct": "Progress. Video and audio have their own bar when they are fetched separately.",
}
