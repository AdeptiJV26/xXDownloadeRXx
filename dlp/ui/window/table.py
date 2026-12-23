"""The download table: rows, selection, progress bars and animation."""
import math
import time

import tkinter as tk

from dlp.ui import theme as T
from dlp.ui.theme import lerp
from dlp.util import parse_speed


class TableMixin:
    """The download table: rows, selection, progress bars and animation."""

    def _toggle(self, iid):
        if iid not in self.jobs:
            return
        self.checked.symmetric_difference_update({iid})
        self._refresh_row(self.jobs[iid])
        self._update_actions()

    def _toggle_all(self):
        if self.jobs and all(i in self.checked for i in self.jobs):
            self.checked.clear()
        else:
            self.checked = set(self.jobs)
        self._refresh_all_rows()
        self._update_actions()

    def _select_mode(self, mode):
        pick = {"all": lambda j: True, "none": lambda j: False,
                "failed": lambda j: j.state == "failed",
                "done": lambda j: j.state == "done",
                "active": lambda j: j.state in ("queued", "running")}[mode]
        self.checked = {i for i, j in self.jobs.items() if pick(j)}
        self._refresh_all_rows()
        self._update_actions()

    def _refresh_all_rows(self):
        for j in self.jobs.values():
            self._refresh_row(j)

    def _on_tree_click(self, e):
        region = self.tree.identify_region(e.x, e.y)
        col = self.tree.identify_column(e.x)
        if col != "#1":
            return None
        if region == "heading":
            self._toggle_all()
            return "break"
        if region == "cell":
            iid = self.tree.identify_row(e.y)
            if iid:
                self._toggle(iid)
            return "break"
        return None

    def _on_space(self, _e=None):
        for iid in self.tree.selection():
            self._toggle(iid)
        return "break"

    def _on_select(self, _e=None):
        sel = [i for i in self.tree.selection() if i in self.jobs]
        if sel:
            self.detail_job = self.jobs[sel[0]]
            self.detail_expanded = False
            self._render_detail(force=True)
        self._update_actions()

    def _on_dbl(self, e):
        if self.tree.identify_column(e.x) == "#1" or self.tree.identify_region(e.x, e.y) != "cell":
            return "break"
        iid = self.tree.identify_row(e.y)
        if iid in self.jobs:
            self._open_log(self.jobs[iid])
        return None

    def flash(self, text, secs=9.0):
        """Show a short message in the status bar for a few seconds."""
        self.flash_msg, self.flash_until = text, time.monotonic() + secs

    # ---------------- row / scheduler ----------------
    def _row(self, j):
        box = "\u2611" if str(j.id) in self.checked else "\u2610"
        return (box, j.id, j.title, j.format_short(), j.status, j.size_text(), "", j.speed, j.eta)

    def _tag(self, j):
        if j.state == "done" and j.check_level == "warn":
            return "warnfile"
        if j.state == "running" and str(j.id) == self.focus_id:
            return "focus"
        if j.state == "queued" and j.parked:
            return "parked"
        return {"running": "run"}.get(j.state, j.state)

    def _refresh_row(self, j):
        try:
            self.tree.item(str(j.id), values=self._row(j), tags=(self._tag(j),))
        except tk.TclError:
            pass  # row was cleared

    def _anim(self):
        """Smooth progress bars: glide the drawn value toward the real one, ~50 times a second."""
        now = time.perf_counter()
        dt = max(0.001, min(0.1, now - getattr(self, "_anim_t", now)))
        self._anim_t = now
        k = 1 - math.exp(-dt / 0.28)
        moving = False
        for j in self.jobs.values():
            t = j.target()
            if j.shown != t:
                d = t - j.shown
                j.shown = t if abs(d) < 0.05 else j.shown + d * k
                moving = moving or j.shown != t
            for q in j.parts:
                goal = 100.0 if j.state == "done" else q["pct"]
                d = goal - q["shown"]
                if abs(d) < 0.05 or d < -5:             # tiny gap, or a new file started: just jump
                    q["shown"] = goal
                else:
                    q["shown"] += d * k
                    moving = True
            if j.state == "running" and j.status == "Downloading":
                moving = True                           # the shine on the bar keeps moving
        self._place_bars()
        self.after(15 if moving else 80, self._anim)    # nothing moving = a handful of checks per second

    # ---- progress bars drawn on top of the PROGRESS column ----
    def _bar_canvas(self, iid):
        cv = self.bars.get(iid)
        if cv is None:
            cv = tk.Canvas(self.tree, highlightthickness=0, bd=0, bg=T.PANEL, cursor="arrow")
            cv.placed, cv.sig = False, None
            cv.bind("<Button-1>", lambda e, i=iid: self._bar_click(i, e))
            cv.bind("<Double-1>", lambda e, i=iid: self._open_log(self.jobs[i]) if i in self.jobs else None)
            cv.bind("<MouseWheel>", lambda e: (self._tip_hide(), self.tree.yview_scroll(-1 if e.delta > 0 else 1, "units")))
            cv.bind("<Motion>", lambda e, i=iid: self._bar_motion(i, e))
            cv.bind("<Leave>", self._tip_hide)
            self.bars[iid] = cv
        return cv

    def _bar_click(self, iid, e):
        if iid not in self.jobs:
            return
        if e.state & 0x4:                                   # Ctrl = add / remove from the highlight
            self.tree.selection_toggle(iid)
        else:
            self.tree.selection_set(iid)
        self.tree.focus(iid)

    def _place_bars(self):
        tree = self.tree
        try:
            kids = tree.get_children()
            n = len(kids)
            lo, hi = tree.yview()
            first, last = int(lo * n), min(n, int(hi * n) + 2)
            visible = set(kids[first:last])
            height = tree.winfo_height()
            selected = set(tree.selection())
            for iid in [i for i in self.bars if i not in self.jobs]:      # row was deleted
                self.bars.pop(iid).destroy()
            now = time.perf_counter()
            for iid, cv in self.bars.items():
                if iid not in visible and cv.placed:
                    cv.place_forget()
                    cv.placed = False
            for iid in visible:
                j = self.jobs.get(iid)
                if j is None:
                    continue
                bb = tree.bbox(iid, "pct") if (j.parts or j.state != "queued") else ""
                cv = self.bars.get(iid)
                if not bb or bb[1] + bb[3] > height or bb[2] < 60:
                    if cv is not None and cv.placed:
                        cv.place_forget()
                        cv.placed = False
                    continue
                cv = cv or self._bar_canvas(iid)
                x, y, w, h = bb
                cv.place(x=x + 4, y=y + 3, width=w - 8, height=h - 6)
                cv.placed = True
                running = j.state == "running" and j.status == "Downloading"
                sig = (w, h, j.state, iid in selected, tuple(round(q["shown"], 1) for q in j.parts),
                       tuple(int(q.get("done", 0)) >> 16 for q in j.parts),
                       round(j.shown, 1) if not j.parts else 0, int(now * 45) if running else 0,
                       j.parked, iid == self.focus_id)
                if sig != cv.sig:
                    cv.sig = sig
                    self._draw_bars(cv, j, w - 8, h - 6, iid in selected, now, running)
        except tk.TclError:
            pass

    def _draw_bars(self, cv, j, w, h, selected, now, running):
        """One or two soft-gradient bars: a glossy top line, a moving shine and a glow ahead of the leading edge.
        The focused download is gold with a pulsing frame; a paused one is dimmed."""
        cv.delete("all")
        cv.configure(bg=T.SEL if selected else T.PANEL)
        focus = str(j.id) == self.focus_id and j.state in ("queued", "running")
        parked = j.state == "queued" and j.parked
        parts = j.parts or [{"label": "", "shown": j.shown}]
        n = len(parts)
        slot = h / n
        solid = {"done": T.GREEN, "failed": T.RED, "cancelled": T.MUTED}.get(j.state)
        track = T.TRACK
        for k, q in enumerate(parts):
            pct = max(0.0, min(100.0, q["shown"]))
            cy = slot * k + slot / 2
            x0 = 14 if n > 1 else 0
            x1 = w - 40
            bh = 5 if n > 1 else 8
            top, bot = cy - bh / 2, cy + bh / 2
            if n > 1:
                cv.create_text(1, cy, text=(q.get("label") or "?")[:1], anchor="w",
                               font=T.FONT_XSB, fill=T.MUTED)
            col = solid or (T.YELLOW if focus else (T.MAGENTA if (n > 1 and k == 1) else T.CYAN))
            if parked:
                col = lerp(col, T.PANEL, 0.6)
            frame = lerp(T.EDGE, T.YELLOW, 0.3 + 0.3 * math.sin(now * 4.0)) if (focus and not solid) else T.EDGE
            cv.create_rectangle(x0, top, x1, bot, fill=track, outline=frame)
            fw = (x1 - x0) * pct / 100.0
            if fw >= 1:
                steps = max(1, min(12, int(fw // 5)))      # gradient: soft at the tail, bright at the head
                seg = fw / steps
                for s in range(steps):
                    c = lerp(lerp(col, track, 0.55), col, (s + 1) / steps)
                    cv.create_rectangle(x0 + s * seg, top, x0 + (s + 1) * seg + 0.6, bot, fill=c, outline="")
                cv.create_line(x0, top + 1, x0 + fw, top + 1, fill=lerp(col, "#ffffff", 0.35))
                if running and 0 < pct < 100:
                    band = 34.0                               # shine: a smooth bump of light sweeping along
                    sx = x0 + ((now * 110.0) % (fw + band * 2)) - band
                    for s in range(6):
                        a = max(x0, sx + s * band / 6)
                        b = min(x0 + fw, sx + (s + 1) * band / 6)
                        if b > a:
                            cv.create_rectangle(a, top, b, bot, outline="",
                                                fill=lerp(col, "#ffffff", 0.5 * math.sin(math.pi * (s + 0.5) / 6)))
                    for g in range(4):                        # glow just ahead of the leading edge
                        gx = x0 + fw + g * 3
                        if gx + 3 > x1:
                            break
                        cv.create_rectangle(gx, top, gx + 3, bot, outline="",
                                            fill=lerp(col, track, 0.55 + 0.14 * g))
                if 0 < pct < 100 and not parked:
                    cv.create_rectangle(max(x0, x0 + fw - 2), top, x0 + fw, bot,
                                        fill=lerp(col, "#ffffff", 0.7), outline="")
            label = f"{pct:3.0f}%"          # per-file sizes are in the hover tip, not squeezed in here
            cv.create_text(w - 1, cy, text=label, anchor="e", font=T.FONT_XS,
                           fill=T.MUTED if parked else T.TEXT)

    def live_speed(self):
        """(combined speed in bytes/s, number of downloads that are receiving data right now)."""
        total, n = 0.0, 0
        for j in self.jobs.values():
            if j.state == "running" and j.status == "Downloading":
                total += parse_speed(j.speed)
                n += 1
        return total, n
