"""Dialog window: bandwidth."""
import sys
from datetime import datetime
from datetime import timedelta

import tkinter as tk
from tkinter import filedialog
from tkinter import messagebox
from tkinter import ttk

from dlp.ui import theme as T
from dlp.constants import HISTORY_DAYS
from dlp.ui.theme import dark_titlebar, row_height, sized
from dlp.ui.widgets import Heading, NeonButton, ThemedCombobox
from dlp.usage import build_report, BW_MODES, chart_layout, hour_floor, USAGE
from dlp.util import fmt_dur, fmt_rate, fmt_size


class BandwidthDialog(tk.Toplevel):
    """Hour-by-hour review of how much data the app has downloaded."""

    def __init__(self, app):
        super().__init__(app)
        self.app, self.log, self.closed = app, USAGE, False
        self.report, self._lay, self._sig, self.hover, self._first = None, None, None, None, True
        self.configure(bg=T.BG)
        self.title("Bandwidth review")
        self.geometry(sized(self, 1060, max(620, min(780, self.winfo_screenheight() - 90))))
        self.minsize(860, 600)
        self.transient(app)

        Heading(self, "BANDWIDTH REVIEW").pack(anchor="w", padx=12, pady=(12, 0))
        tk.Label(self, text="How much data the downloads used, hour by hour. Counts the video / audio data yt-dlp "
                            "receives; page look-ups, thumbnails, tool updates and other programs are not included.",
                 bg=T.BG, fg=T.MUTED, font=T.FONT_S, wraplength=1000, justify="left", anchor="w").pack(anchor="w", padx=12)

        cards = tk.Frame(self, bg=T.BG)
        cards.pack(fill="x", padx=12, pady=(8, 4))
        self.card = {}
        for key, title in (("now", "NOW"), ("session", "THIS SESSION"), ("today", "TODAY"),
                           ("h24", "LAST 24 HOURS"), ("d7", "LAST 7 DAYS"), ("all", "ALL TIME")):
            box = tk.Frame(cards, bg=T.PANEL, highlightthickness=1, highlightbackground=T.EDGE)
            box.pack(side="left", fill="x", expand=True, padx=(0, 6))
            tk.Label(box, text=title, bg=T.PANEL, fg=T.MUTED, font=T.FONT_S).pack(anchor="w", padx=8, pady=(6, 0))
            big, sub = tk.StringVar(), tk.StringVar()
            tk.Label(box, textvariable=big, bg=T.PANEL, fg=T.CYAN if key != "now" else T.MAGENTA,
                     font=T.FONT_CARD).pack(anchor="w", padx=8)
            tk.Label(box, textvariable=sub, bg=T.PANEL, fg=T.MUTED, font=T.FONT_S).pack(anchor="w", padx=8, pady=(0, 6))
            self.card[key] = (big, sub)

        ctl = tk.Frame(self, bg=T.BG)
        ctl.pack(fill="x", padx=12, pady=(6, 2))
        tk.Label(ctl, text="Timeline", bg=T.BG, fg=T.TEXT, font=T.FONT).pack(side="left")
        self.mode_var = tk.StringVar(value=BW_MODES[0])
        cb = ThemedCombobox(ctl, textvariable=self.mode_var, values=BW_MODES, state="readonly", width=16, font=T.FONT)
        cb.pack(side="left", padx=8)
        cb.bind("<<ComboboxSelected>>", lambda e: self._changed())
        self.range_var = tk.StringVar()
        tk.Label(ctl, textvariable=self.range_var, bg=T.BG, fg=T.MUTED, font=T.FONT_S).pack(side="left", padx=8)

        self.cv = tk.Canvas(self, height=235, bg=T.PANEL, highlightthickness=1, highlightbackground=T.EDGE, bd=0)
        self.cv.pack(fill="x", padx=12, pady=(4, 0))
        self.cv.bind("<Configure>", lambda e: self.after_idle(self._draw))
        self.cv.bind("<Motion>", self._on_move)
        self.cv.bind("<Leave>", lambda e: self._set_hover(None))
        self.tip_var = tk.StringVar()
        tk.Label(self, textvariable=self.tip_var, bg=T.BG, fg=T.YELLOW, font=T.FONT_S, anchor="w").pack(fill="x", padx=14, pady=(2, 4))

        # buttons are packed before the table so a small window never pushes them out of view
        r2 = tk.Frame(self, bg=T.BG)
        r2.pack(side="bottom", fill="x", padx=12, pady=(0, 12))
        NeonButton(r2, "Export hourly CSV...", self._export, color=T.GREEN).pack(side="left")
        NeonButton(r2, "Reset history...", self._reset, color=T.RED).pack(side="left", padx=6)
        NeonButton(r2, "Close", self.close, color=T.MAGENTA).pack(side="right")
        self.note_var = tk.StringVar()
        tk.Label(self, textvariable=self.note_var, bg=T.BG, fg=T.MUTED, font=T.FONT_S, anchor="w", justify="left",
                 wraplength=1000).pack(side="bottom", fill="x", padx=14, pady=(2, 6))

        lower = tk.Frame(self, bg=T.BG)
        lower.pack(fill="both", expand=True, padx=12, pady=(0, 4))
        side = tk.Frame(lower, bg=T.BG)
        side.pack(side="right", fill="y", padx=(10, 0))
        self.summary = tk.Text(side, width=40, wrap="word", font=T.FONT_LOG, bg=T.DEEP, fg=T.TEXT, relief="flat",
                               padx=10, pady=8, highlightthickness=1, highlightbackground=T.EDGE,
                               state="disabled", cursor="arrow")
        self.summary.pack(fill="y", expand=True)
        for tag, color, bold in (("head", T.CYAN, True), ("big", T.MAGENTA, True), ("dim", T.MUTED, False),
                                 ("text", T.TEXT, False), ("warn", T.YELLOW, False)):
            self.summary.tag_configure(tag, foreground=color, font=(T.FONT_LOG[0], T.FONT_LOG[1] + (2 if tag == "big" else 0),
                                                                    "bold" if bold else "normal"))
        st = ttk.Style(self)
        st.configure("Usage.Treeview", background=T.PANEL, fieldbackground=T.PANEL, foreground=T.TEXT,
                     rowheight=row_height(self, 1.1, 8, 22),
                     borderwidth=0, font=T.FONT_S)
        st.map("Usage.Treeview", background=[("selected", T.SEL)], foreground=[("selected", T.SEL_FG)])
        st.configure("Usage.Treeview.Heading", background=T.HEAD, foreground=T.CYAN, relief="flat", font=T.FONT_B, padding=4)
        st.map("Usage.Treeview.Heading", background=[("active", T.HEAD_HI)])
        tbox = tk.Frame(lower, bg=T.BG)
        tbox.pack(side="left", fill="both", expand=True)
        cols = ("period", "used", "share", "total", "peak", "done", "site")
        self.table = ttk.Treeview(tbox, columns=cols, show="headings", style="Usage.Treeview", selectmode="browse")
        for c, t, w, a in (("period", "PERIOD", 200, "w"), ("used", "DATA USED", 90, "e"), ("share", "SHARE", 58, "e"),
                           ("total", "RUNNING TOTAL", 106, "e"), ("peak", "PEAK SPEED", 94, "e"),
                           ("done", "DONE", 46, "e"), ("site", "TOP SITE", 100, "w")):
            self.table.heading(c, text=t)
            self.table.column(c, width=w, anchor=a, stretch=(c == "period"), minwidth=40)
        tsb = ttk.Scrollbar(tbox, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=tsb.set)
        self.table.pack(side="left", fill="both", expand=True)
        tsb.pack(side="right", fill="y")
        self.table.tag_configure("now", foreground=T.MAGENTA)
        self.table.tag_configure("peak", foreground=T.YELLOW)
        self.table.tag_configure("zero", foreground=T.MUTED)
        self.table.tag_configure("future", foreground=T.DIM)

        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        self.after(50, lambda: dark_titlebar(self))
        self._refresh()
        self.after(1000, self._poll)

    # ---- refreshing ----
    def _poll(self):
        if self.closed:
            return
        try:
            self._refresh()
        except tk.TclError:
            return
        except Exception:                      # never let a drawing problem pop up a message every second
            self.app.report_callback_exception(*sys.exc_info())
            return
        self.after(1000, self._poll)

    def _changed(self):
        self._sig, self._first = None, True
        self._refresh()

    def _refresh(self):
        now = datetime.now()
        self._cards(now)
        sig = (self.log.rev, self.mode_var.get(), now.strftime("%Y%m%d%H"))
        if sig != self._sig:
            self._sig = sig
            self.report = build_report(self.log, self.mode_var.get(), now)
            rep = self.report
            self.range_var.set(f"{rep['start']:%a %d %b %H:%M}  ->  {rep['end']:%a %d %b %H:%M}")
            self.note_var.set("Sizes come from yt-dlp's own progress text, so they can differ from the file on disk by a "
                              "fraction of a percent. Hover a bar for the exact hour. Hours are in your local time. "
                              f"History is kept for {HISTORY_DAYS} days.")
            self._draw()
            self._fill_table()
            self._fill_summary()

    def _cards(self, now):
        bps, n = self.app.live_speed()
        h = hour_floor(now)
        today = self.log.today_bytes(now)
        d24 = self.log.bytes_between(h - timedelta(hours=23), 24)
        d7 = self.log.bytes_between(h.replace(hour=0) - timedelta(days=6), 24 * 7)
        sess = (now - self.log.session_start).total_seconds()
        vals = {
            "now": (fmt_rate(bps) if n else "idle",
                    f"{n} downloading  |  {bps * 8 / 1e6:.1f} Mbit/s" if n else "nothing downloading"),
            "session": (fmt_size(self.log.session), f"since {self.log.session_start:%H:%M}  |  {fmt_dur(sess) or '0:00'} ago"),
            "today": (fmt_size(today), f"avg {fmt_size(today / max(1, now.hour + 1))}/hour so far"),
            "h24": (fmt_size(d24), f"avg {fmt_size(d24 / 24.0)}/hour"),
            "d7": (fmt_size(d7), f"avg {fmt_size(d7 / 7.0)}/day"),
            "all": (fmt_size(self.log.total), f"since {self.log.since}"),
        }
        for key, (big, sub) in vals.items():
            self.card[key][0].set(big)
            self.card[key][1].set(sub)

    # ---- chart ----
    def _draw(self):
        cv, rep = self.cv, self.report
        cv.delete("all")
        w, h = cv.winfo_width(), cv.winfo_height()
        if not rep or w < 160 or h < 100:
            return
        lay = self._lay = chart_layout(rep["bars"], w, h)
        l, t, r, b = lay["plot"]
        for y, v in lay["ticks"]:
            cv.create_line(l, y, r, y, fill=T.EDGE if v == 0 else T.TRACK)
            cv.create_text(l - 6, y, text=fmt_size(v).replace(".0 ", " ") if v else "0", anchor="e", font=T.FONT_XS, fill=T.MUTED)
        for bar, rc in zip(rep["bars"], lay["rects"]):
            cx = (rc[0] + rc[2]) / 2.0
            if bar["boundary"]:
                cv.create_line(rc[0] - 1, t, rc[0] - 1, b + 28, fill=T.EDGE, dash=(2, 3))
            if bar["future"]:
                cv.create_line(rc[0], b - 1, rc[2], b - 1, fill=T.GRID2)
            elif bar["b"] > 0:
                cv.create_rectangle(rc[0], rc[1], rc[2], rc[3], fill=T.MAGENTA if bar["current"] else T.CYAN, outline="")
            else:
                cv.create_line(rc[0], b - 1, rc[2], b - 1, fill=T.GRID3)
            if bar["label"]:
                cv.create_text(cx, b + 11, text=bar["label"], font=T.FONT_XS,
                               fill=T.MAGENTA if bar["current"] else (T.MUTED if not bar["future"] else T.DIM))
            if bar.get("date"):
                cv.create_text(rc[0], b + 26, text=bar["date"], anchor="w", font=T.FONT_XS, fill=T.CYAN)
        if rep["total"] == 0:
            cv.create_text((l + r) / 2, (t + b) / 2, text="No downloads recorded in this period yet",
                           font=T.FONT, fill=T.MUTED)
        self.hover = None
        self.tip_var.set("Move the mouse over a bar to see that hour.")

    def _on_move(self, e):
        lay, rep = self._lay, self.report
        if not lay or not rep:
            return
        l, t, r, b = lay["plot"]
        if not (l <= e.x <= r):
            self._set_hover(None)
            return
        self._set_hover(max(0, min(len(rep["bars"]) - 1, int((e.x - l) / lay["slot"]))))

    def _set_hover(self, i):
        if i == self.hover or not self._lay or not self.report:
            return
        self.hover = i
        self.cv.delete("hl")
        if i is None:
            self.tip_var.set("Move the mouse over a bar to see that hour.")
            return
        l, t, r, b = self._lay["plot"]
        rc = self._lay["rects"][i]
        self.cv.create_rectangle(rc[0] - 1, t, rc[2] + 1, b, outline=T.YELLOW, tags="hl")
        self.tip_var.set(self.report["bars"][i]["tip"])

    # ---- table ----
    def _fill_table(self):
        tv, rep = self.table, self.report
        top = tv.yview()[0] if tv.get_children() else 0.0
        tv.delete(*tv.get_children())
        peak = max(range(len(rep["rows"])), key=lambda i: rep["rows"][i]["b"], default=-1)
        total = rep["total"] or 1
        now_iid = None
        for i, r in enumerate(rep["rows"]):
            if r["future"]:
                vals = (r["period"], "", "", "", "", "", "")
                tag = "future"
            else:
                vals = (r["period"], fmt_size(r["b"]) if r["b"] else "-", f"{r['b'] * 100.0 / total:.1f}%" if r["b"] else "-",
                        fmt_size(r["cum"]), fmt_rate(r["pk"]) if r["pk"] else "-", r["n"] or "-", r["top"] or "-")
                tag = "now" if r["current"] else ("peak" if (i == peak and r["b"]) else ("zero" if not r["b"] else ""))
            tv.insert("", "end", iid=str(i), values=vals, tags=(tag,) if tag else ())
            if r["current"]:
                now_iid = str(i)
        if self._first and now_iid:
            self._first = False
            tv.see(now_iid)
        else:
            tv.yview_moveto(top)

    # ---- summary ----
    def _fill_summary(self):
        rep, t = self.report, self.summary
        t.config(state="normal")
        t.delete("1.0", "end")

        def put(tag, text):
            t.insert("end", text, tag)
        put("head", rep["mode"].upper() + "\n")
        put("big", fmt_size(rep["total"]) + "\n")
        put("dim", "downloaded in this period\n\n")
        if rep["daily"]:
            put("text", f"Average per day      {fmt_size(rep['total'] / rep['days'])}\n")
        if rep["elapsed_hours"]:
            put("text", f"Active hours         {rep['active_hours']} of {rep['elapsed_hours']}\n")
        if rep["active_hours"]:
            put("text", f"Avg per active hour  {fmt_size(rep['total'] / rep['active_hours'])}\n")
        put("text", f"Downloads finished   {rep['downloads']}\n")
        if rep["peak_speed"]:
            put("text", f"Top speed            {fmt_rate(rep['peak_speed'])}\n")
            put("dim", f"                     ({rep['peak_speed'] * 8 / 1e6:.1f} Mbit/s)\n")
        if rep["peak_hour"] is not None:
            put("head", "\nBUSIEST HOUR\n")
            put("warn", f"{rep['peak_hour']:%a %d %b}  {rep['peak_hour']:%H}:00 - "
                        f"{(rep['peak_hour'] + timedelta(hours=1)):%H}:00\n")
            put("text", f"{fmt_size(rep['peak_bytes'])} in that hour\n")
        put("head", "\nBY SITE\n")
        if rep["sites"]:
            for name, b, share in rep["sites"][:10]:
                put("text", f"{name[:18]:<18} {fmt_size(b):>9} {share * 100:4.0f}%\n")
                put("dim", "\u2588" * max(1, int(round(share * 28))) + "\n")
        else:
            put("dim", "nothing yet\n")
        t.config(state="disabled")

    # ---- buttons ----
    def _export(self):
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv", initialfile="windows-dlp-bandwidth.csv",
                                            filetypes=[("CSV file (opens in Excel)", "*.csv")])
        if not path:
            return
        try:
            n = self.log.export_csv(path)
        except OSError as e:
            messagebox.showerror("Could not save", str(e), parent=self)
            return
        messagebox.showinfo("Saved", f"{n} hourly rows saved to:\n{path}", parent=self)

    def _reset(self):
        if not messagebox.askyesno("Reset bandwidth history",
                                   "Erase the whole bandwidth history (all hours, the session and the all-time total)?\n\n"
                                   "Your downloaded files are not touched.", parent=self):
            return
        self.log.reset()
        self._changed()

    def close(self):
        self.closed = True
        self.destroy()
