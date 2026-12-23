"""The Dashboard tab: statistics about what was downloaded, drawn from the usage history.

    controls   time range (with back / forward through time), custom dates, bar size, data-or-count, top sites
    cards      data, downloads, top website, peak speed, active days (each with a change versus the period before)
    charts     data over time (stacked by website) | share by website | ranking | when you download (heat map)

All numbers come from dlp.dashdata, all drawing from dlp.ui.charts; this file only holds the widgets and wires
the two together. It refreshes itself while visible, so a running download shows up live.

Motion (switch off with "Animations"): when the tab opens or the range / metric changes the bars grow in one after
another, the ring sweeps round, the ranking slides out, the heat map lights up and the cards count up; when only the
numbers change (a download is running) everything glides from the old value to the new one. Frames are paced by the
clock, not by a frame count, so a slow PC skips frames instead of getting slower; only the bars are redrawn per
frame (the grid and labels are drawn once), which keeps it cheap.
"""
import time
from datetime import datetime

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from dlp import dashdata as D
from dlp.log import get_logger
from dlp.ui import charts as C
from dlp.ui import theme as T
from dlp.ui.widgets import NeonButton, ThemedCombobox
from dlp.util import fmt_rate, fmt_size

log = get_logger(__name__)

ENTER_SECS = 0.65         # a picture growing in (tab opened, range / metric changed)
UPDATE_SECS = 0.35        # a picture moving to new numbers (live update)
FRAME_MS = 16             # target time between frames (about 60 per second)
HOVER_EASE = 0.35         # share of the remaining distance the hover highlight covers each frame

TIP_DEFAULT = {"timeline": "Hover a bar for the details", "heat": "Hover a square: darker = quieter, hot = busiest"}


class _Card(tk.Frame):
    """One number: a coloured stripe, a small title, the big value and a line of context. Numbers count up."""

    def __init__(self, master, title, accent):
        super().__init__(master, bg=T.PANEL, highlightthickness=1, highlightbackground=T.EDGE)
        self.accent = accent
        self.num = None                    # the number shown right now (None for a text-only value)
        self._from = self._to = self._fmt = None
        tk.Frame(self, bg=accent, width=4).pack(side="left", fill="y")
        body = tk.Frame(self, bg=T.PANEL)
        body.pack(side="left", fill="both", expand=True, padx=(10, 8), pady=6)
        tk.Label(body, text=title.upper(), bg=T.PANEL, fg=T.MUTED, font=T.FONT_XSB, anchor="w").pack(fill="x")
        big = (T.FONT_B[0], T.FONT_B[1] + 7, "bold")
        self.value = tk.Label(body, text="-", bg=T.PANEL, fg=accent, font=big, anchor="w")
        self.value.pack(fill="x")
        self.sub = tk.Label(body, text="", bg=T.PANEL, fg=T.MUTED, font=T.FONT_XS, anchor="w")
        self.sub.pack(fill="x")
        self.delta = tk.Label(body, text="", bg=T.PANEL, fg=T.MUTED, font=T.FONT_XS, anchor="w")
        self.delta.pack(fill="x")

    def _context(self, sub, delta):
        self.sub.config(text=sub)
        if delta is None:
            self.delta.config(text="")
        else:
            arrow = "\u25B2" if delta > 0.05 else ("\u25BC" if delta < -0.05 else "=")
            self.delta.config(text=f"{arrow} {abs(delta):.0f}% vs previous" if arrow != "=" else "= same as previous")

    def set(self, value, sub="", delta=None):
        """A value that is text (a website name)."""
        self._to = None
        self.num = None
        self.value.config(text=value)
        self._context(sub, delta)

    def set_number(self, to, fmt, sub="", delta=None, animate=False, start=None):
        """A value that is a number. With animate it counts from `start` (default: what is shown now) to `to` as
        step() is called with a rising progress."""
        self._fmt = fmt
        self._context(sub, delta)
        if animate:
            self._from = (self.num if self.num is not None else 0.0) if start is None else start
            self._to = to
            self.num = self._from
            self.value.config(text=fmt(self.num))
        else:
            self._to = None
            self.num = to
            self.value.config(text=fmt(to))

    def step(self, prog):
        if self._to is None:
            return
        self.num = self._to if prog >= 1.0 else C.lerp(self._from, self._to, C.ease_out(prog))
        self.value.config(text=self._fmt(self.num))
        if prog >= 1.0:
            self._to = None


class DashboardPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        self._visible = False
        self._poll_job = self._redraw_job = None
        self._sig = None
        self._dash = None
        self._colors = {}
        self._layouts = {"timeline": None, "heat": None}
        self._fonts = {}
        self._hover_idx = None
        self._hover_box = self._hover_goal = None
        self._hover_job = None
        self._anim = self._anim_job = None
        self._clock = time.perf_counter           # tests replace this to step time by hand
        self._ctx_obj = None
        self._last_size = None
        self.offset = 0
        s = app.settings
        self.range_var = tk.StringVar(value=s.get("dash_range") if s.get("dash_range") in D.RANGE_MODES else "Last 30 days")
        self.grain_var = tk.StringVar(value=s.get("dash_grain") if s.get("dash_grain") in D.GRAINS else "Auto")
        self.metric_var = tk.StringVar(value=s.get("dash_metric") if s.get("dash_metric") in D.METRICS else "Data size")
        try:
            top = int(s.get("dash_top") or 6)
        except (TypeError, ValueError):
            top = 6
        self.top_var = tk.IntVar(value=max(1, min(12, top)))
        self.compare_var = tk.BooleanVar(value=bool(s.get("dash_compare", True)))
        self.anim_var = tk.BooleanVar(value=bool(s.get("dash_anim", True)))
        today = datetime.now().strftime("%Y-%m-%d")
        self.from_var = tk.StringVar(value=s.get("dash_from") or today)
        self.to_var = tk.StringVar(value=s.get("dash_to") or today)
        self.window_var = tk.StringVar(value="")
        self.note_var = tk.StringVar(value="")
        self._build()

    # ------------------------------------------------------------ building
    def _build(self):
        # ---- row 1: the time range
        c1 = tk.Frame(self, bg=T.BG)
        c1.pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(c1, text="TIME RANGE", bg=T.BG, fg=T.MAGENTA, font=T.FONT_XSB).pack(side="left", padx=(0, 8))
        self.range_cb = ThemedCombobox(c1, textvariable=self.range_var, values=D.RANGE_MODES, state="readonly",
                                       width=14, font=T.FONT)
        self.range_cb.pack(side="left")
        self.range_cb.bind("<<ComboboxSelected>>", lambda e: self._range_changed())
        self.btn_back = NeonButton(c1, "\u25C0", lambda: self._shift(+1), color=T.CYAN)
        self.btn_back.pack(side="left", padx=(8, 4))
        self.btn_fwd = NeonButton(c1, "\u25B6", lambda: self._shift(-1), color=T.CYAN)
        self.btn_fwd.pack(side="left")
        tk.Label(c1, textvariable=self.window_var, bg=T.BG, fg=T.TEXT, font=T.FONT_B).pack(side="left", padx=12)
        self.custom_box = tk.Frame(c1, bg=T.BG)
        for text, var in (("From", self.from_var), ("to", self.to_var)):
            tk.Label(self.custom_box, text=text, bg=T.BG, fg=T.MUTED, font=T.FONT_S).pack(side="left", padx=(8, 4))
            e = tk.Entry(self.custom_box, textvariable=var, width=11, font=T.FONT_MONO, bg=T.FIELD, fg=T.CYAN,
                         insertbackground=T.MAGENTA, relief="flat", highlightthickness=1,
                         highlightbackground=T.EDGE, highlightcolor=T.CYAN)
            e.pack(side="left")
            e.bind("<Return>", lambda ev: self._apply_custom())
        NeonButton(self.custom_box, "Apply", self._apply_custom, color=T.GREEN).pack(side="left", padx=8)
        NeonButton(c1, "Bandwidth details", self.app.open_bandwidth, color=T.MUTED).pack(side="right")
        NeonButton(c1, "Export CSV", self._export, color=T.YELLOW).pack(side="right", padx=6)

        # ---- row 2: how to show it
        c2 = tk.Frame(self, bg=T.BG)
        c2.pack(fill="x", padx=12, pady=(4, 6))
        tk.Label(c2, text="BARS", bg=T.BG, fg=T.MAGENTA, font=T.FONT_XSB).pack(side="left", padx=(0, 8))
        g = ThemedCombobox(c2, textvariable=self.grain_var, values=D.GRAINS, state="readonly", width=7, font=T.FONT)
        g.pack(side="left")
        g.bind("<<ComboboxSelected>>", lambda e: self.refresh(force=True))
        tk.Label(c2, text="SHOW", bg=T.BG, fg=T.MAGENTA, font=T.FONT_XSB).pack(side="left", padx=(16, 8))
        m = ThemedCombobox(c2, textvariable=self.metric_var, values=D.METRICS, state="readonly", width=10,
                           font=T.FONT)
        m.pack(side="left")
        m.bind("<<ComboboxSelected>>", lambda e: self.refresh(force=True))
        tk.Label(c2, text="TOP SITES", bg=T.BG, fg=T.MAGENTA, font=T.FONT_XSB).pack(side="left", padx=(16, 8))
        sp = ttk.Spinbox(c2, from_=1, to=12, width=3, textvariable=self.top_var, font=T.FONT,
                         command=lambda: self.refresh(force=True))
        sp.pack(side="left")
        sp.bind("<Return>", lambda e: self.refresh(force=True))
        sp.bind("<FocusOut>", lambda e: self.refresh(force=True))
        ttk.Checkbutton(c2, text="Compare with the period before", variable=self.compare_var,
                        command=lambda: self.refresh(force=True)).pack(side="left", padx=(18, 8))
        ttk.Checkbutton(c2, text="Animations", variable=self.anim_var, command=self._anim_toggled).pack(side="left")
        tk.Label(c2, textvariable=self.note_var, bg=T.BG, fg=T.YELLOW, font=T.FONT_XS, anchor="e").pack(
            side="right", fill="x", expand=True)

        # ---- cards
        cards = tk.Frame(self, bg=T.BG)
        cards.pack(fill="x", padx=12, pady=(0, 8))
        series = C.SERIES_DARK if T.DARK_UI else C.SERIES_LIGHT
        specs = (("data", "Data downloaded", T.CYAN), ("downloads", "Downloads", T.GREEN),
                 ("top", "Top website", T.MAGENTA), ("speed", "Peak speed", T.YELLOW),
                 ("days", "Active days", series[4]))
        self.cards = {}
        for i, (key, title, color) in enumerate(specs):
            card = _Card(cards, title, color)
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0))
            cards.grid_columnconfigure(i, weight=1, uniform="card")
            self.cards[key] = card

        # ---- charts
        grid = tk.Frame(self, bg=T.BG)
        grid.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        grid.grid_columnconfigure(0, weight=3, uniform="col")
        grid.grid_columnconfigure(1, weight=2, uniform="col")
        grid.grid_rowconfigure(0, weight=3, uniform="row")
        grid.grid_rowconfigure(1, weight=2, uniform="row")
        self.cv, self.tips = {}, {}
        for key, title, r, c in (("timeline", "DATA OVER TIME", 0, 0), ("donut", "SHARE BY WEBSITE", 0, 1),
                                 ("rank", "TOP WEBSITES", 1, 0), ("heat", "WHEN YOU DOWNLOAD", 1, 1)):
            panel = tk.Frame(grid, bg=T.PANEL, highlightthickness=1, highlightbackground=T.EDGE)
            panel.grid(row=r, column=c, sticky="nsew", padx=(0 if c == 0 else 4, 0 if c == 1 else 4),
                       pady=(0 if r == 0 else 4, 4 if r == 0 else 0))
            head = tk.Frame(panel, bg=T.PANEL)
            head.pack(fill="x", padx=10, pady=(6, 0))
            tk.Label(head, text=title, bg=T.PANEL, fg=T.MAGENTA, font=T.FONT_XSB).pack(side="left")
            tip = tk.Label(head, text="", bg=T.PANEL, fg=T.MUTED, font=T.FONT_XS, anchor="e")
            tip.pack(side="right", fill="x", expand=True, padx=(10, 0))
            cv = tk.Canvas(panel, bg=T.PANEL, highlightthickness=0, bd=0, width=120, height=60)
            cv.pack(fill="both", expand=True, padx=2, pady=(0, 2))
            cv.bind("<Configure>", lambda e: self._schedule_redraw())
            self.cv[key], self.tips[key] = cv, tip
        self.cv["timeline"].bind("<Motion>", self._on_timeline_motion)
        self.cv["timeline"].bind("<Leave>", lambda e: self._set_hover(None))
        self.cv["heat"].bind("<Motion>", self._on_heat_motion)
        self.cv["heat"].bind("<Leave>", lambda e: self.tips["heat"].config(text=TIP_DEFAULT["heat"]))
        self._sync_custom_box()

    # ------------------------------------------------------------ drawing context
    def _font(self, spec):
        f = self._fonts.get(spec)
        if f is None:
            f = self._fonts[spec] = tkfont.Font(font=spec)
        return f

    def _ctx(self):
        if self._ctx_obj is None:                              # the theme cannot change while the app runs
            self._ctx_obj = self._make_ctx()
        return self._ctx_obj

    def _make_ctx(self):
        base = C.default_pal(not T.DARK_UI)
        pal = dict(base, bg=T.BG, panel=T.PANEL, field=T.FIELD, edge=T.EDGE, text=T.TEXT, muted=T.MUTED,
                   cyan=T.CYAN, magenta=T.MAGENTA, yellow=T.YELLOW, green=T.GREEN, red=T.RED)
        pal["grid"] = C.mix(T.PANEL, T.MUTED, 0.22)
        pal["track"] = C.mix(T.PANEL, T.MUTED, 0.16)
        pal["hover"] = C.mix(T.PANEL, T.CYAN, 0.14)
        pal["other"] = C.mix(T.MUTED, T.PANEL, 0.25)
        pal["series"] = C.SERIES_DARK if T.DARK_UI else C.SERIES_LIGHT
        fonts = {"s": T.FONT_S, "xs": T.FONT_XS, "b": T.FONT_B, "big": (T.FONT_B[0], T.FONT_B[1] + 6, "bold")}
        return C.Ctx(pal, fonts, lambda text, font: self._font(font).measure(text),
                     self._font(T.FONT_S).metrics("linespace"))

    # ------------------------------------------------------------ choices
    def get_state(self):
        """What the app saves in settings.json so the tab opens the way it was left."""
        return {"dash_range": self.range_var.get(), "dash_grain": self.grain_var.get(),
                "dash_metric": self.metric_var.get(), "dash_top": self._top_n(),
                "dash_compare": bool(self.compare_var.get()), "dash_from": self.from_var.get(),
                "dash_to": self.to_var.get(), "dash_anim": bool(self.anim_var.get())}

    def _top_n(self):
        try:
            return max(1, min(12, int(self.top_var.get())))
        except (tk.TclError, ValueError):
            return 6

    def _sync_custom_box(self):
        custom = self.range_var.get() == "Custom"
        if custom:
            self.custom_box.pack(side="left", padx=(4, 0))
        else:
            self.custom_box.pack_forget()
        can = self.range_var.get() not in ("All time", "Custom")
        self._paint_arrow(self.btn_back, can)
        self._paint_arrow(self.btn_fwd, can and self.offset > 0)

    @staticmethod
    def _paint_arrow(btn, on):
        """Greyed out when there is nowhere to go. NeonButton redraws from its .color on every hover, so the
        colour is set there (and on the border), not just on the text."""
        col = T.CYAN if on else T.MUTED
        btn.color = col
        btn.config(fg=col, highlightbackground=col, highlightcolor=col, cursor="hand2" if on else "arrow")

    def _range_changed(self):
        self.offset = 0
        self._sync_custom_box()
        self.refresh(force=True)

    def _apply_custom(self):
        self.refresh(force=True)

    def _shift(self, step):
        if self.range_var.get() in ("All time", "Custom"):
            return
        new = max(0, self.offset + step)
        if new == self.offset:
            return
        self.offset = new
        self._sync_custom_box()
        self.refresh(force=True)

    def _custom(self):
        if self.range_var.get() != "Custom":
            return None
        return D.parse_date(self.from_var.get()), D.parse_date(self.to_var.get())

    # ------------------------------------------------------------ data
    def on_show(self):
        self._visible = True
        self._dash = None                                    # nothing is on screen yet: the pictures grow in
        self.refresh(force=True)
        self._poll()

    def on_hide(self):
        self._visible = False
        self._anim = None
        self._dash = None
        for name in ("_poll_job", "_redraw_job", "_anim_job", "_hover_job"):
            job = getattr(self, name)
            if job:
                try:
                    self.after_cancel(job)
                except (tk.TclError, ValueError):
                    pass
                setattr(self, name, None)
        self._hover_box = self._hover_goal = None

    def _poll(self):
        """While the tab is open: redraw when the history changed (a download is running) or the hour turned."""
        self._poll_job = None
        if not self._visible:
            return
        try:
            self.refresh()
            self._poll_job = self.after(1500, self._poll)
        except tk.TclError:
            pass

    def refresh(self, force=False):
        usage = self.app.usage
        sig = (usage.rev, datetime.now().strftime("%Y%m%d%H"), self.offset)
        if not force and sig == self._sig:
            return
        t0 = time.perf_counter()
        try:
            dash = D.build_dashboard(usage.snapshot(), self.range_var.get(), self.grain_var.get(),
                                     self.metric_var.get(), self._top_n(), datetime.now(), self.offset,
                                     self._custom(), bool(self.compare_var.get()))
        except ValueError as e:                              # an unusable custom date: say so, keep the old picture
            self.note_var.set(str(e))
            return
        self._sig = sig
        self._update(dash)                                   # it compares with what is on screen, then replaces it
        log.debug("dashboard refreshed in %.0f ms (%d bars)", (time.perf_counter() - t0) * 1000, len(dash["periods"]))

    def _update(self, dash):
        k = dash["kpi"]
        prev = self._dash                                    # what is on screen now (None when the tab was just opened)
        same = prev is not None and C.same_structure(prev, dash)
        unchanged = same and C.same_numbers(prev, dash)
        animate = bool(self.anim_var.get()) and self._visible and not unchanged
        self._dash = dash
        self._colors = C.assign_colors(self._ctx(), dash["sites"])
        self.window_var.set(dash["window"])
        notes = []
        if dash["grain_changed"]:
            notes.append(f"Showing {dash['grain']} bars - more would be too many to read")
        if not dash["by_bytes"] and dash["counts_missing"]:
            notes.append("Per-website download counts are collected from this version on")
        if not dash["has_data"]:
            notes.append("Nothing downloaded in this period")
        self.note_var.set("   |   ".join(notes))
        cards = self.cards
        start = None if same else 0.0                        # a new picture counts up from zero, a live one from now
        kw = {"animate": animate, "start": start}
        cards["data"].set_number(k["bytes"], fmt_size, (f"avg {fmt_size(k['avg_per_active_day'])} per active day"
                                                         if k["active_days"] else "no data in this period"),
                                 k["bytes_delta"], **kw)
        cards["downloads"].set_number(k["downloads"], lambda n: f"{int(round(n)):,}",
                                      (f"{k['skipped']:,} duplicates skipped" if k["skipped"] else "finished downloads"),
                                      k["downloads_delta"], **kw)
        what = "of the data" if dash["by_bytes"] else "of the downloads"
        cards["top"].set(k["top_site"] or "-", (f"{k['top_share'] * 100:.0f}% {what}" if k["top_site"] else
                                                 "no downloads yet"))
        cards["speed"].set_number(k["peak_speed"], lambda n: fmt_rate(n) if n >= 1 else "-",
                                  (f"on {k['peak_speed_at']:%a %d %b, %H:00}" if k["peak_speed_at"] else "nothing measured"),
                                  **kw)
        best = k["best_day"]
        elapsed = k["elapsed_days"]
        cards["days"].set_number(k["active_days"], lambda n: f"{int(round(n))} of {elapsed}",
                                 (f"busiest {best[0]:%a %d %b} ({fmt_size(best[1])})" if best else "no active days"),
                                 k["active_delta"], **kw)
        for key in ("timeline", "heat"):
            self.tips[key].config(text=TIP_DEFAULT[key])
        self.tips["donut"].config(text="")
        self.tips["rank"].config(text=f"{len(dash['sites'])} shown" if dash["sites"] else "")
        self._sync_custom_box()
        if animate and dash["has_data"]:
            self._start_anim(ENTER_SECS if not same else UPDATE_SECS, prev if same else None)
        else:
            self._finish_anim()
            self._redraw()

    # ------------------------------------------------------------ animation
    def _start_anim(self, seconds, prev):
        self._anim = {"t0": self._clock(), "dur": seconds, "prev": prev, "first": True}
        if self._anim_job is None:
            self._anim_job = self.after(0, self._anim_step)

    def _anim_step(self):
        """One frame. Progress comes from the clock, so a slow frame makes the next one skip ahead rather than the
        whole animation take longer."""
        self._anim_job = None
        a = self._anim
        if a is None or not self._visible:
            return
        t0 = self._clock()
        prog = min(1.0, (t0 - a["t0"]) / a["dur"])
        if self._render(prog, a["prev"], a["first"]):
            a["first"] = False
        for card in self.cards.values():
            card.step(prog)
        if prog >= 1.0:
            self._anim = None
            return
        spent = int((self._clock() - t0) * 1000)
        self._anim_job = self.after(max(1, FRAME_MS - spent), self._anim_step)

    def _finish_anim(self):
        """Stop moving and show the final numbers (animations switched off, or nothing to animate)."""
        if self._anim_job:
            try:
                self.after_cancel(self._anim_job)
            except (tk.TclError, ValueError):
                pass
            self._anim_job = None
        self._anim = None
        for card in self.cards.values():
            card.step(1.0)

    def _anim_toggled(self):
        if not self.anim_var.get():
            self._finish_anim()
            self._redraw()

    # ------------------------------------------------------------ drawing
    def _schedule_redraw(self):
        if self._redraw_job is None and self._dash is not None:
            self._redraw_job = self.after(60, self._redraw)

    def _redraw(self):
        self._redraw_job = None
        self._render(1.0, None, True)

    def _render(self, prog, prev, first):
        """Draw all four charts at animation progress `prog`. Returns False when there was nothing to draw on yet."""
        dash = self._dash
        if dash is None:
            return False
        sizes = {k: (cv.winfo_width(), cv.winfo_height()) for k, cv in self.cv.items()}
        if any(w < 40 or h < 30 for w, h in sizes.values()):      # not laid out yet; <Configure> calls again
            return False
        ctx, colors = self._ctx(), self._colors
        full = first or prog >= 1.0 or sizes != self._last_size   # between frames only the bars of the timeline change
        self._last_size = sizes
        empty = {"timeline": ("No downloads in this period", "Pick another range - this page updates live"),
                 "donut": ("Nothing to share out", ""), "rank": ("No websites yet", ""),
                 "heat": ("No pattern yet", "")}
        draw = {
            "timeline": lambda cv, w, h: C.draw_timeline(cv, w, h, ctx, dash, colors, prog, prev,
                                                          "all" if full else "dyn"),
            "donut": lambda cv, w, h: C.draw_donut(cv, w, h, ctx, dash, colors, prog, prev),
            "rank": lambda cv, w, h: C.draw_ranking(cv, w, h, ctx, dash, colors, prog, prev),
            "heat": lambda cv, w, h: C.draw_heatmap(cv, w, h, ctx, dash, prog, prev),
        }
        for key, cv in self.cv.items():
            w, h = sizes[key]
            try:
                if dash["has_data"]:
                    res = draw[key](cv, w, h)
                    if key in ("timeline", "heat"):
                        self._layouts[key] = res
                else:
                    C.draw_empty(cv, w, h, ctx, *empty[key])
                    self._layouts[key] = None
            except Exception:                                  # noqa: BLE001 - one broken chart must not stop the rest
                log.exception("dashboard chart '%s' failed to draw", key)
                C.draw_empty(cv, w, h, ctx, "This chart could not be drawn", "Details are in app.log")
                self._layouts[key] = None
        if full:                                               # a full redraw cleared the highlight: put it back
            self._hover_box = None
            self._set_hover(self._hover_idx, redraw_only=True)
        return True

    # ------------------------------------------------------------ hover
    def _on_timeline_motion(self, e):
        lay, dash = self._layouts.get("timeline"), self._dash
        if not lay or not dash:
            return
        l, t, r, b = lay["plot"]
        idx = int((e.x - l) // lay["slot"]) if l <= e.x < r and t <= e.y <= b + 30 else None
        if idx is not None and not (0 <= idx < lay["n"]):
            idx = None
        self._set_hover(idx)

    def _set_hover(self, idx, redraw_only=False):
        dash, lay = self._dash, self._layouts.get("timeline")
        if not redraw_only and idx == self._hover_idx:
            return
        self._hover_idx = idx
        cv = self.cv["timeline"]
        box = C.hover_box(lay, idx) if (dash and lay) else None
        if box is None:
            cv.delete("hover")
            self._hover_box = self._hover_goal = None
            self.tips["timeline"].config(text=TIP_DEFAULT["timeline"])
            return
        if redraw_only or self._hover_box is None or not self.anim_var.get():
            cv.delete("hover")                                   # place the highlight right there
            cv.create_rectangle(*box, fill=self._ctx().pal["hover"], outline="", tags=("hover",))
            cv.tag_lower("hover")
            self._hover_box, self._hover_goal = list(box), None
        else:                                                    # glide from the old column to the new one
            self._hover_goal = box
            if self._hover_job is None:
                self._hover_job = self.after(0, self._hover_step)
        self.tips["timeline"].config(text=C.timeline_tip(dash, idx))

    def _hover_step(self):
        self._hover_job = None
        cur, goal = self._hover_box, self._hover_goal
        if cur is None or goal is None:
            return
        settled = True
        for i in range(4):
            d = goal[i] - cur[i]
            if abs(d) > 0.5:
                cur[i] += d * HOVER_EASE
                settled = False
            else:
                cur[i] = goal[i]
        self.cv["timeline"].coords("hover", *cur)
        if settled:
            self._hover_goal = None
        else:
            self._hover_job = self.after(FRAME_MS, self._hover_step)

    def _on_heat_motion(self, e):
        dash = self._dash
        cell = C.heat_cell(self._layouts.get("heat"), e.x, e.y)
        if dash and cell:
            self.tips["heat"].config(text=C.heat_tip(dash, cell))
        else:
            self.tips["heat"].config(text=TIP_DEFAULT["heat"])

    # ------------------------------------------------------------ export
    def _export(self):
        if not self._dash:
            return
        name = f"dashboard-{datetime.now():%Y-%m-%d}.csv"
        path = filedialog.asksaveasfilename(parent=self.app, title="Export the dashboard as CSV", initialfile=name,
                                            defaultextension=".csv", filetypes=[("CSV (Excel)", "*.csv")])
        if not path:
            return
        try:
            rows = D.export_csv(self._dash, path)
        except OSError as e:
            messagebox.showerror("Export failed", str(e), parent=self.app)
            return
        log.info("dashboard exported: %d rows", rows)
        messagebox.showinfo("Exported", f"{rows} rows saved to\n{path}", parent=self.app)
