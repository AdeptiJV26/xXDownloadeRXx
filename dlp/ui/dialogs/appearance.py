"""Dialog window: appearance."""
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from dlp.ui import theme as T
from dlp.ui.theme import (
    build_fonts, build_palette, dark_titlebar, DEFAULT_THEME, FONT_DEFAULTS, SIZE_LIMITS, sized,
    sized_min, THEMES,
)
from dlp.ui.widgets import Heading, NeonButton, style_listbox, ThemedCombobox


# name, (interface font, size), (text font, size), (logo font, size); "A|B" = the first one that is installed
FONT_PRESETS = [
    ("Classic terminal (default)", ("Consolas", 10), ("Consolas", 10), ("Consolas", 26)),
    ("Clean and modern", ("Segoe UI", 10), ("Cascadia Mono|Consolas", 10), ("Segoe UI Semibold|Segoe UI", 26)),
    ("Big and easy to read", ("Segoe UI", 13), ("Consolas", 13), ("Segoe UI Semibold|Segoe UI", 30)),
    ("Compact", ("Segoe UI", 9), ("Consolas", 9), ("Consolas", 22)),
    ("Retro typewriter", ("Courier New", 10), ("Courier New", 10), ("Courier New", 28)),
    ("Rounded and friendly", ("Verdana|Segoe UI", 10), ("Lucida Console|Consolas", 10), ("Verdana|Segoe UI", 26)),
]


class AppearanceDialog(tk.Toplevel):
    """Pick a theme and the fonts, see a live preview, then apply (the app restarts to use them)."""

    ROLES = (("ui", "Interface font", "buttons, labels, lists"),
             ("text", "Text font", "link box, logs, details"),
             ("title", "Logo font", "the big title at the top"))

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.configure(bg=T.BG)
        self.title("Appearance - themes and fonts")
        self.geometry(sized(self, 1060, 700))
        self.minsize(*sized_min(self, 900, 560))
        self.transient(app)
        self.families = sorted({f for f in tkfont.families(self) if f and not f.startswith("@")},
                               key=lambda f: f.lower())
        self._fixed = None
        self._job = None
        self.theme_var = tk.StringVar(value=T.THEME_NAME)
        self.vars = {k: tk.StringVar(value=str(T.FONT_CFG[k])) for k in FONT_DEFAULTS}
        self.fixed_var = tk.BooleanVar(value=False)
        self.msg_var = tk.StringVar(value="")
        self._build()
        for v in list(self.vars.values()) + [self.theme_var]:
            v.trace_add("write", lambda *a: self._soon())
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<MouseWheel>", self._wheel)
        self.after(50, lambda: dark_titlebar(self))
        self._render()

    # ---------------- layout ----------------
    def _build(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        left = tk.Frame(self, bg=T.BG)
        left.grid(row=0, column=0, sticky="ns", padx=(12, 6), pady=(10, 0))

        Heading(left, "THEME").pack(anchor="w")
        lbox = tk.Frame(left, bg=T.BG)
        lbox.pack(fill="both", expand=True, pady=(2, 8))
        self.lb = tk.Listbox(lbox, height=9, exportselection=False, width=24)
        style_listbox(self.lb)
        lsb = ttk.Scrollbar(lbox, orient="vertical", command=self.lb.yview)
        self.lb.configure(yscrollcommand=lsb.set)
        self.lb.pack(side="left", fill="both", expand=True)
        lsb.pack(side="right", fill="y")
        for name in THEMES:
            self.lb.insert("end", name)
        idx = list(THEMES).index(self.theme_var.get()) if self.theme_var.get() in THEMES else 0
        self.lb.selection_set(idx)
        self.lb.see(idx)
        self.lb.bind("<<ListboxSelect>>", self._pick_theme)

        Heading(left, "FONTS").pack(anchor="w")
        self.combos = []
        for key, label, hint in self.ROLES:
            tk.Label(left, text=f"{label}  -  {hint}", bg=T.BG, fg=T.MUTED, font=T.FONT_S).pack(anchor="w", pady=(6, 0))
            row = tk.Frame(left, bg=T.BG)
            row.pack(fill="x")
            cb = ThemedCombobox(row, textvariable=self.vars[key + "_font"], values=self.families, width=26, font=T.FONT)
            cb.pack(side="left", fill="x", expand=True)
            lo, hi = SIZE_LIMITS[key + "_size"]
            ttk.Spinbox(row, from_=lo, to=hi, width=4, textvariable=self.vars[key + "_size"], font=T.FONT).pack(
                side="left", padx=(6, 0))
            self.combos.append(cb)
        ttk.Checkbutton(left, text="Show fixed-width fonts only", variable=self.fixed_var,
                        command=self._refresh_lists).pack(anchor="w", pady=(8, 0))

        tk.Label(left, text="Font sets", bg=T.BG, fg=T.MUTED, font=T.FONT_S).pack(anchor="w", pady=(8, 0))
        self.preset_cb = ThemedCombobox(left, values=[p[0] for p in FONT_PRESETS], state="readonly", width=30, font=T.FONT)
        self.preset_cb.pack(fill="x")
        self.preset_cb.bind("<<ComboboxSelected>>", self._preset)

        tk.Label(left, textvariable=self.msg_var, bg=T.BG, fg=T.RED, font=T.FONT_S, wraplength=330, justify="left",
                 anchor="w").pack(anchor="w", pady=(8, 0))
        tk.Label(left, bg=T.BG, fg=T.MUTED, font=T.FONT_S, wraplength=330, justify="left", anchor="w",
                 text="Type any font name installed on this PC, or pick one from the list. The app restarts to use "
                      "the new look; your queue is kept and running downloads can be resumed.").pack(
            anchor="w", pady=(8, 0))

        # live preview
        right = tk.Frame(self, bg=T.EDGE)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 12), pady=(10, 0))
        self.pv_canvas = tk.Canvas(right, bg=T.BG, highlightthickness=0)
        psb = ttk.Scrollbar(right, orient="vertical", command=self.pv_canvas.yview)
        self.pv_canvas.configure(yscrollcommand=psb.set)
        psb.pack(side="right", fill="y", padx=(0, 1), pady=1)
        self.pv_canvas.pack(side="left", fill="both", expand=True, padx=1, pady=1)
        self.pv = tk.Frame(self.pv_canvas, bg=T.BG)
        self._pv_win = self.pv_canvas.create_window(0, 0, window=self.pv, anchor="nw")
        self.pv_canvas.bind("<Configure>", self._pv_resize)

        bar = tk.Frame(self, bg=T.BG)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=10)
        NeonButton(bar, "Reset to defaults", self._reset, color=T.MUTED).pack(side="left")
        NeonButton(bar, "Cancel", self.destroy, color=T.MUTED).pack(side="right")
        NeonButton(bar, "Apply and restart", self._apply, color=T.GREEN, big=True).pack(side="right", padx=8)

    def _pv_resize(self, e):
        try:
            self.pv_canvas.itemconfigure(self._pv_win, width=e.width)
            self.pv.update_idletasks()
            self.pv_canvas.configure(scrollregion=self.pv_canvas.bbox("all"))
        except tk.TclError:
            pass

    def _wheel(self, e):
        try:
            if str(e.widget).startswith(str(self.pv_canvas)):
                self.pv_canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
        except tk.TclError:
            pass

    # ---------------- reading the choices ----------------
    def _lookup(self):
        return {f.lower(): f for f in self.families}

    def _cfg(self, strict=False):
        """The six font settings typed in the window. With strict=True a wrong value raises ValueError."""
        lower, cfg = self._lookup(), {}
        for k, d in FONT_DEFAULTS.items():
            raw = self.vars[k].get().strip()
            if k.endswith("_size"):
                lo, hi = SIZE_LIMITS[k]
                try:
                    v = int(float(raw))
                except ValueError:
                    if strict:
                        raise ValueError(f"'{raw}' is not a size. Use a number from {lo} to {hi}.")
                    v = d
                if strict and not lo <= v <= hi:
                    raise ValueError(f"Sizes for this font go from {lo} to {hi} (you typed {v}).")
                v = max(lo, min(hi, v))
            else:
                if not raw:
                    v = d
                elif raw.lower() in lower:
                    v = lower[raw.lower()]
                elif strict:
                    raise ValueError(f"The font '{raw}' is not installed on this PC. Pick one from the list.")
                else:
                    v = raw
            cfg[k] = v
        return cfg

    def _pick_theme(self, e=None):
        sel = self.lb.curselection()
        if sel:
            self.theme_var.set(self.lb.get(sel[0]))

    def _fixed_set(self):
        if self._fixed is None:
            self.configure(cursor="watch")
            self.update_idletasks()
            found = set()
            for f in self.families:
                try:
                    if tkfont.Font(root=self, family=f, size=10).metrics("fixed"):
                        found.add(f)
                except tk.TclError:
                    pass
            self._fixed = found
            self.configure(cursor="")
        return self._fixed

    def _refresh_lists(self):
        vals = [f for f in self.families if f in self._fixed_set()] if self.fixed_var.get() else self.families
        for cb in self.combos:
            cb.configure(values=vals)

    def _preset(self, e=None):
        idx = self.preset_cb.current()
        if idx < 0:
            return
        _, ui, text, title = FONT_PRESETS[idx]
        lower = self._lookup()

        def pick(names):
            for n in names.split("|"):
                if n.lower() in lower:
                    return lower[n.lower()]
            return lower.get("consolas") or (self.families[0] if self.families else names.split("|")[0])

        for key, (names, size) in (("ui", ui), ("text", text), ("title", title)):
            self.vars[key + "_font"].set(pick(names))
            self.vars[key + "_size"].set(str(size))

    def _reset(self):
        self.theme_var.set(DEFAULT_THEME)
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(list(THEMES).index(DEFAULT_THEME))
        self.lb.see(list(THEMES).index(DEFAULT_THEME))
        for k, d in FONT_DEFAULTS.items():
            self.vars[k].set(str(d))
        self.preset_cb.set("")
        self.msg_var.set("")

    # ---------------- preview ----------------
    def _soon(self):
        if self._job is None:
            self._job = self.after(120, self._render)

    def _render(self):
        self._job = None
        try:
            P = build_palette(self.theme_var.get())
            F = build_fonts(self._cfg())
            for w in self.pv.winfo_children():
                w.destroy()
            self.pv.configure(bg=P["BG"])
            self.pv_canvas.configure(bg=P["BG"])
            logo = (F["BANNER_FONT"], F["BANNER_SIZE"], "bold")
            lh = tkfont.Font(root=self, font=logo).metrics("linespace")
            ban = tk.Canvas(self.pv, height=lh + 34, bg=P["BG"], highlightthickness=0)
            ban.pack(fill="x")
            ty = 8 + lh / 2.0
            ban.create_text(16, ty + 2, text="WINDOWS-DLP", anchor="w", fill=P["MAGENTA"], font=logo)
            ban.create_text(14, ty, text="WINDOWS-DLP", anchor="w", fill=P["CYAN"], font=logo)
            ban.create_text(16, lh + 18, text="// NEURAL MEDIA RIPPER  ::  PREVIEW", anchor="w", fill=P["MUTED"],
                            font=(F["BANNER_FONT"], max(7, F["UI_SIZE"] - 1)))
            ban.create_line(0, lh + 30, 4000, lh + 30, fill=P["EDGE"], width=2)

            body = tk.Frame(self.pv, bg=P["BG"])
            body.pack(fill="x", padx=14, pady=10)

            def heading(text, num=None, pady=(0, 0)):             # the same look as Heading, in the previewed palette
                row = tk.Frame(body, bg=P["BG"])
                row.pack(anchor="w", pady=pady)
                if num:
                    tk.Label(row, text=num, bg=P["MAGENTA"], fg=P["ACC_FG"], font=F["FONT_XSB"], padx=6).pack(
                        side="left", padx=(0, 8))
                else:
                    tk.Frame(row, bg=P["MAGENTA"], width=3).pack(side="left", fill="y", padx=(0, 8), pady=1)
                tk.Label(row, text=text, bg=P["BG"], fg=P["MAGENTA"], font=F["FONT_B"]).pack(side="left")

            heading("TARGET LINKS", "01")
            txt = tk.Text(body, height=2, wrap="none", bg=P["FIELD"], fg=P["CYAN"], font=F["FONT_MONO"],
                          relief="flat", highlightthickness=1, highlightbackground=P["EDGE"], padx=8, pady=6)
            txt.insert("1.0", "https://www.youtube.com/watch?v=example\nhttps://www.bilibili.com/video/example")
            txt.configure(state="disabled", cursor="arrow")
            txt.pack(fill="x", pady=(2, 8))

            row = tk.Frame(body, bg=P["BG"])
            row.pack(fill="x", pady=(0, 8))
            for text, key in (("Download", "CYAN"), ("Continue", "GREEN"), ("Focus", "YELLOW"),
                              ("Cancel", "RED"), ("Delete", "MUTED")):
                tk.Label(row, text=text.upper(), font=F["FONT_BTN"], fg=P[key], bg=P["PANEL"], padx=12, pady=4,
                         bd=0, highlightthickness=1, highlightbackground=P[key]).pack(side="left", padx=(0, 6))

            q = tk.Frame(body, bg=P["PANEL"], highlightthickness=1, highlightbackground=P["EDGE"])
            q.pack(fill="x")
            tk.Label(q, text="#  TITLE                       STATUS   PROGRESS", bg=P["HEAD"], fg=P["CYAN"],
                     font=F["FONT_B"], anchor="w", padx=8, pady=3).pack(fill="x")
            for n, (title, status, key, pct, selected) in enumerate((
                    ("Lo-fi beats to study to", "Downloading", "CYAN", 62, False),
                    ("Weekly vlog #14", "Done - verified", "GREEN", 100, True),
                    ("Members-only video", "Failed: sign in", "RED", 18, False),
                    ("Next song in line", "Queued", "MUTED", 0, False)), 1):
                bg = P["SEL"] if selected else P["PANEL"]
                fg = P["SEL_FG"] if selected else P[key]
                rw = tk.Frame(q, bg=bg)
                rw.pack(fill="x")
                tk.Label(rw, text=f"{n}  {title}", bg=bg, fg=fg, font=F["FONT"], anchor="w", padx=8, pady=5).pack(
                    side="left")
                tk.Label(rw, text=status, bg=bg, fg=fg, font=F["FONT_S"], padx=8).pack(side="right")
                bar = tk.Canvas(rw, width=110, height=10, bg=bg, highlightthickness=0)
                bar.pack(side="right", padx=6)
                bar.create_rectangle(0, 2, 109, 8, fill=P["TRACK"], outline=P["EDGE"])
                if pct:
                    bar.create_rectangle(0, 2, 109 * pct / 100.0, 8, fill=P[key], outline="")

            heading("LOG", pady=(10, 0))
            log = tk.Text(body, height=5, wrap="none", bg=P["DEEP"], fg=P["TEXT"], font=F["FONT_LOG"],
                          relief="flat", highlightthickness=1, highlightbackground=P["EDGE"], padx=8, pady=6)
            for tag, key, bold in (("head", "CYAN", True), ("ok", "GREEN", True), ("warn", "YELLOW", False),
                                   ("err", "RED", False), ("dim", "MUTED", False)):
                log.tag_configure(tag, foreground=P[key], font=F["FONT_LOG_B"] if bold else F["FONT_LOG"])
            log.insert("end", "[download] Destination: Lo-fi beats.mp4\n", "head")
            log.insert("end", "[download]  62.4% of 85.30MiB at 5.20MiB/s ETA 00:06\n")
            log.insert("end", "WARNING: video and audio lengths differ slightly\n", "warn")
            log.insert("end", "ERROR: Sign in to confirm you are not a bot\n", "err")
            log.insert("end", "Done - verified\n", "ok")
            log.insert("end", "queued: 1 more link\n", "dim")
            log.configure(state="disabled", cursor="arrow")
            log.pack(fill="x", pady=(2, 8))

            sw = tk.Frame(body, bg=P["BG"])
            sw.pack(fill="x")
            for key in ("BG", "PANEL", "EDGE", "CYAN", "MAGENTA", "YELLOW", "GREEN", "RED", "TEXT", "MUTED"):
                tk.Label(sw, text="  ", bg=P[key], highlightthickness=1, highlightbackground=P["EDGE"]).pack(
                    side="left", padx=(0, 4))
            self.pv.update_idletasks()
            self.pv_canvas.configure(scrollregion=self.pv_canvas.bbox("all"))
        except tk.TclError:
            pass

    # ---------------- apply ----------------
    def _apply(self):
        try:
            cfg = self._cfg(strict=True)
        except ValueError as e:
            self.msg_var.set(str(e))
            return
        self.msg_var.set("")
        for k, v in cfg.items():                       # show the corrected values (capital letters, limits)
            self.vars[k].set(str(v))
        theme = self.theme_var.get()
        if theme == T.THEME_NAME and cfg == T.FONT_CFG:
            self.msg_var.set("Nothing changed - this is the look you already have.")
            return
        if self.app.apply_appearance({"theme": theme, **cfg}):
            return                                     # the app is restarting
