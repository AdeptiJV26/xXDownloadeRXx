"""Dialog window: preview."""
import itertools
import queue
import threading

import tkinter as tk
from tkinter import messagebox
from tkinter import ttk

from dlp.ui import theme as T
from dlp.args import is_audio_args
from dlp.formats import audio_options, parse_info, pick_option, STD_ABR, STD_HEIGHTS, video_options
from dlp.probe import fetch_info
from dlp.process import kill_tree
from dlp.ui.theme import dark_titlebar, sized
from dlp.ui.widgets import Heading, NeonButton, ThemedCombobox
from dlp.util import fmt_dur


# --------------------------------------------------------------------------
# dialog: look up links, tick videos, choose quality ("Highest possible" first)
# --------------------------------------------------------------------------
class PreviewDialog(tk.Toplevel):
    def __init__(self, app, urls, code):
        super().__init__(app)
        self.app, self.urls, self.code = app, urls, code
        self.kind = "audio" if is_audio_args(code["args"]) else "video"
        self.rows = {}                      # iid -> row dict
        self.results = queue.Queue()
        self.procs, self.closed, self.pending = [], False, len(urls)
        self._ids = itertools.count(1)
        self.configure(bg=T.BG)
        self.title("Preview and quality")
        self.geometry(sized(self, 1000, 640))
        self.minsize(860, 520)
        self.transient(app)
        try:
            self.grab_set()
        except tk.TclError:
            pass

        head = tk.Frame(self, bg=T.BG)
        head.pack(fill="x", padx=12, pady=(12, 4))
        Heading(head, "PREVIEW & QUALITY", f"{app.cat_var.get()} | {code['name']}").pack(side="left")
        self.status = tk.Label(head, text="", bg=T.BG, fg=T.CYAN, font=T.FONT_S)
        self.status.pack(side="right")

        bar = tk.Frame(self, bg=T.BG)
        bar.pack(fill="x", padx=12, pady=4)
        tk.Label(bar, text="Quality for ticked rows", bg=T.BG, fg=T.TEXT, font=T.FONT).pack(side="left")
        self.apply_var = tk.StringVar()
        self.apply_cb = ThemedCombobox(bar, textvariable=self.apply_var, state="readonly", width=26, font=T.FONT)
        self.apply_cb.pack(side="left", padx=6)
        NeonButton(bar, "Apply", self._apply_global, color=T.GREEN).pack(side="left")
        NeonButton(bar, "Tick all", lambda: self._tick_all(True), color=T.MUTED).pack(side="left", padx=(18, 5))
        NeonButton(bar, "Untick all", lambda: self._tick_all(False), color=T.MUTED).pack(side="left")
        tk.Label(bar, text="click a QUALITY cell to choose for one video", bg=T.BG, fg=T.MUTED,
                 font=T.FONT_S).pack(side="right")

        mid = tk.Frame(self, bg=T.BG)
        mid.pack(fill="both", expand=True, padx=12, pady=4)
        cols = ("sel", "title", "len", "source", "quality")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="browse")
        for c, t, w, a in [("sel", "\u2610", 38, "center"), ("title", "TITLE", 420, "w"),
                           ("len", "LENGTH", 72, "center"), ("source", "SOURCE", 170, "w"),
                           ("quality", "QUALITY  \u25BE", 250, "w")]:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor=a, stretch=(c in ("title", "quality")))
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("bad", foreground=T.RED)
        self.tree.tag_configure("loading", foreground=T.MUTED)
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        box = tk.Frame(self, bg=T.BG)
        box.pack(fill="x", padx=12, pady=(4, 4))
        self.info = tk.Text(box, height=5, wrap="word", font=T.FONT_LOG, bg=T.DEEP, fg=T.TEXT, relief="flat",
                            padx=8, pady=6, highlightthickness=1, highlightbackground=T.EDGE,
                            state="disabled", cursor="arrow")
        isb = ttk.Scrollbar(box, orient="vertical", command=self.info.yview)
        self.info.configure(yscrollcommand=isb.set)
        self.info.pack(side="left", fill="x", expand=True)
        isb.pack(side="right", fill="y")
        for tag, color, bold in (("head", T.CYAN, True), ("err", T.RED, False), ("dim", T.MUTED, False),
                                 ("warn", T.YELLOW, False)):
            self.info.tag_configure(tag, foreground=color, font=T.FONT_LOG_B if bold else T.FONT_LOG)

        foot = tk.Frame(self, bg=T.BG)
        foot.pack(fill="x", padx=12, pady=(4, 12))
        self.count = tk.Label(foot, text="", bg=T.BG, fg=T.CYAN, font=T.FONT_S)
        self.count.pack(side="left")
        NeonButton(foot, "Cancel", self.close, color=T.MUTED).pack(side="right")
        self.add_btn = NeonButton(foot, "Add to queue", self._add, color=T.MAGENTA, big=True)
        self.add_btn.pack(side="right", padx=10)

        for i, u in enumerate(urls):
            self.tree.insert("", "end", iid=f"p{i}", values=("", f"Looking up {u} ...", "", "", ""),
                             tags=("loading",))
        self._set_global_values()
        self._summary()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(50, lambda: dark_titlebar(self))
        self._launch()
        self.after(150, self._poll)

    # ----- looking links up (worker threads never touch Tk) -----
    def _launch(self):
        playlist, cookies = bool(self.app.playlist_var.get()), self.app.cookie_var.get()
        gate = threading.Semaphore(3)

        def work(i, u):
            with gate:
                if self.closed:
                    return
                data, err = fetch_info(u, playlist, cookies, self.procs)
            self.results.put((i, u, data, err))

        for i, u in enumerate(self.urls):
            threading.Thread(target=work, args=(i, u), daemon=True).start()

    def _poll(self):
        if self.closed:
            return
        try:
            while True:
                self._fill(*self.results.get_nowait())
        except queue.Empty:
            pass
        self.status.config(text=f"looking up {self.pending} link(s)..." if self.pending else "all links looked up")
        self.after(150, self._poll)

    def _fill(self, i, u, data, err):
        self.pending -= 1
        rows = parse_info(u, data, self.kind) if data is not None else []
        if not rows:
            rows = [{"url": u, "title": u, "duration": None, "source": "", "note": "",
                     "error": err or "yt-dlp found nothing to download at this link.",
                     "opts": video_options() if self.kind == "video" else audio_options()}]
        ph = f"p{i}"
        pos = self.tree.index(ph) if self.tree.exists(ph) else None
        for k, row in enumerate(rows):
            row["choice"], row["ticked"] = 0, not row["error"]
            iid = f"r{next(self._ids)}"
            self.rows[iid] = row
            self.tree.insert("", "end" if pos is None else pos + k, iid=iid, values=self._values(row),
                             tags=("bad",) if row["error"] else ())
        if self.tree.exists(ph):
            self.tree.delete(ph)
        self._set_global_values()
        self._summary()

    # ----- rows -----
    @staticmethod
    def _values(row):
        return ("\u2611" if row["ticked"] else "\u2610", row["title"], fmt_dur(row["duration"]),
                row["source"], row["opts"][row["choice"]]["label"])

    def _redraw(self, iid):
        self.tree.item(iid, values=self._values(self.rows[iid]))

    def _set_global_values(self):
        if self.kind == "audio":
            vals = ["Highest possible"] + [f"{k} kbps" for k in STD_ABR]
        else:
            hs = {o["res"] for r in self.rows.values() if not r["error"] for o in r["opts"] if o.get("res")}
            vals = ["Highest possible"] + [f"{h}p" for h in sorted(hs or STD_HEIGHTS, reverse=True)]
        self.apply_cb["values"] = vals
        if self.apply_var.get() not in vals:
            self.apply_var.set(vals[0])

    def _tick_all(self, on):
        for iid, row in self.rows.items():
            row["ticked"] = on
            self._redraw(iid)
        self._summary()

    def _apply_global(self):
        label, n = self.apply_var.get(), 0
        for iid, row in self.rows.items():
            if row["ticked"]:
                row["choice"] = pick_option(row["opts"], label)
                self._redraw(iid)
                n += 1
        self._summary(f"quality set for {n} row(s)")

    def _choose(self, iid, idx):
        self.rows[iid]["choice"] = idx
        self._redraw(iid)

    def _on_click(self, e):
        region, col = self.tree.identify_region(e.x, e.y), self.tree.identify_column(e.x)
        if region == "heading" and col == "#1":
            self._tick_all(not (self.rows and all(r["ticked"] for r in self.rows.values())))
            return "break"
        if region != "cell":
            return None
        iid = self.tree.identify_row(e.y)
        if iid not in self.rows:
            return None
        if col == "#1":
            self.rows[iid]["ticked"] = not self.rows[iid]["ticked"]
            self._redraw(iid)
            self._summary()
            return "break"
        if col == "#5":
            self.tree.selection_set(iid)
            self._menu(iid, e)
            return "break"
        return None

    def _menu(self, iid, e):
        row = self.rows[iid]
        m = tk.Menu(self, tearoff=0, bg=T.FIELD, fg=T.TEXT, activebackground=T.MAGENTA, activeforeground=T.ACC_FG,
                    disabledforeground=T.MUTED, selectcolor=T.CYAN, font=T.FONT, bd=1, relief="solid",
                    activeborderwidth=0)
        for idx, o in enumerate(row["opts"]):
            m.add_command(label=("\u2713  " if idx == row["choice"] else "    ") + o["label"],
                          command=lambda i=idx, k=iid: self._choose(k, i))
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def _on_select(self, _e=None):
        sel = self.tree.selection()
        t = self.info
        t.config(state="normal")
        t.delete("1.0", "end")
        if sel and sel[0] in self.rows:
            r = self.rows[sel[0]]
            t.insert("end", r["title"] + "\n", "head")
            if r["error"]:
                t.insert("end", "LOOKUP FAILED\n" + r["error"] + "\n", "err")
                t.insert("end", "You can still tick this row and let the download try anyway.\n", "dim")
            if r.get("note"):
                t.insert("end", r["note"] + "\n", "warn")
            t.insert("end", f"Link: {r['url']}\n", "dim")
            t.insert("end", "Choices: " + ", ".join(o["label"] for o in r["opts"]) + "\n", "dim")
        t.config(state="disabled")

    def _summary(self, extra=""):
        n = sum(1 for r in self.rows.values() if r["ticked"])
        self.count.config(text=f"{n} of {len(self.rows)} ticked" + (f"    {extra}" if extra else ""))
        self.add_btn.set_text(f"Add {n} to queue")
        all_on = bool(self.rows) and all(r["ticked"] for r in self.rows.values())
        self.tree.heading("sel", text="\u2611" if all_on else "\u2610")

    def _add(self):
        items = []
        for iid in self.tree.get_children():
            row = self.rows.get(iid)
            if row and row["ticked"]:
                items.append({"url": row["url"], "quality": dict(row["opts"][row["choice"]]),
                              "duration": row["duration"], "single": True,
                              "title": None if row["error"] else row["title"]})
        if not items:
            messagebox.showinfo("Nothing ticked", "Tick at least one row first.", parent=self)
            return
        if self.app.queue_items(items, self.code):
            self.close()

    def close(self):
        self.closed = True
        for p in list(self.procs):
            if p.poll() is None:
                kill_tree(p)
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
