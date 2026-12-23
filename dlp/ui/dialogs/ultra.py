"""Dialog window: ultra."""
import re
import threading

import tkinter as tk
from tkinter import ttk

from dlp.ui import theme as T
from dlp.optional import PU
from dlp.settings import save_settings
from dlp.ui.theme import dark_titlebar, sized, sized_min
from dlp.ui.widgets import Heading, NeonButton


class UltraConfirmDialog(tk.Toplevel):
    """Shows what Plus Ultra is about to silence and lets the person untick anything to keep running."""

    def __init__(self, app, rows):
        super().__init__(app)
        self.app, self.rows = app, rows
        self.configure(bg=T.BG)
        self.title("Plus Ultra - what will be silenced")
        self.geometry(sized(self, 640, 520))
        self.minsize(*sized_min(self, 520, 380))
        self.transient(app)
        cfg = app.ultra.cfg()
        name, _ = PU.METHOD_INFO[cfg["method"]]
        Heading(self, "PLUS ULTRA", color=T.RED).pack(anchor="w", padx=12, pady=(12, 0))
        tk.Label(self, text=f"Method: {name}. These programs will be silenced while the focused download runs, then "
                            "put back exactly as they were. Untick any you want to keep running (for example, "
                            "a call in progress).",
                 bg=T.BG, fg=T.MUTED, font=T.FONT_S, wraplength=600, justify="left").pack(anchor="w", padx=12, pady=(2, 6))
        box = tk.Frame(self, bg=T.BG)
        box.pack(fill="both", expand=True, padx=12)
        cv = tk.Canvas(box, bg=T.BG, highlightthickness=0)
        sb = ttk.Scrollbar(box, orient="vertical", command=cv.yview)
        inner = tk.Frame(cv, bg=T.BG)
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.create_window((0, 0), window=inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.bind("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120), "units"))
        self.vars = []
        for r in rows:
            v = tk.BooleanVar(value=bool(r.get("checked", True)))
            self.vars.append(v)
            extra = "  (using the network now)" if r["net"] else ""
            ttk.Checkbutton(inner, variable=v,
                            text=f"{r['name']}   [{r['group']}]  {len(r['pids'])} process(es){extra}"
                            ).pack(anchor="w", pady=1)
        self.ask_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(self, text="Ask me every time (turn off to start Plus Ultra instantly; "
                                   "change it in Plus Ultra settings)",
                        variable=self.ask_var).pack(anchor="w", padx=12, pady=(8, 0))
        bar = tk.Frame(self, bg=T.BG)
        bar.pack(fill="x", padx=12, pady=12)
        NeonButton(bar, "Start Plus Ultra", self._go, color=T.RED).pack(side="left")
        NeonButton(bar, "Cancel", self.destroy, color=T.MUTED).pack(side="left", padx=8)
        self.bind("<Escape>", lambda e: self.destroy())
        self.after(50, lambda: dark_titlebar(self))
        self.grab_set()

    def _go(self):
        names = [r["name"] for r, v in zip(self.rows, self.vars) if v.get()]
        if not self.ask_var.get():
            cfg = PU.merged_settings(self.app.settings.get("plus_ultra"))
            cfg["confirm"] = False
            self.app.settings["plus_ultra"] = cfg
            try:
                save_settings(self.app.settings)
            except OSError:
                pass
        self.destroy()
        if names:
            self.app._ultra_go(names)


class UltraDialog(tk.Toplevel):
    """Settings page for Plus Ultra: default method, fallbacks, which programs, safety limits, dry run."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.configure(bg=T.BG)
        self.title("Plus Ultra - settings")
        self.geometry(sized(self, 1060, 760))
        self.minsize(*sized_min(self, 940, 600))
        self.transient(app)
        c = PU.merged_settings(app.settings.get("plus_ultra"))
        self.method_var = tk.StringVar(value=c["method"])
        self.fallback_var = tk.BooleanVar(value=c["fallback"])
        self.alsosvc_var = tk.BooleanVar(value=c["also_services"])
        self.confirm_var = tk.BooleanVar(value=c["confirm"])
        self.auto_var = tk.BooleanVar(value=c["auto"])
        self.other_var = tk.BooleanVar(value=c["include_other"])
        self.max_var = tk.IntVar(value=c["max_minutes"])
        self.group_vars = {g: tk.BooleanVar(value=c["groups"].get(g, False)) for g in PU.KNOWN_GROUPS}
        self.custom_var = tk.StringVar(value=", ".join(c["custom"]))
        self.never_var = tk.StringVar(value=", ".join(c["never"]))
        self.chain_var = tk.StringVar()
        self.msg_var = tk.StringVar()
        self._build()
        for v in (self.method_var, self.fallback_var):
            v.trace_add("write", lambda *a: self._chain())
        self._chain()
        self.bind("<Escape>", lambda e: self.destroy())
        self.after(50, lambda: dark_titlebar(self))

    def _radio(self, parent, text, value):
        return tk.Radiobutton(parent, text=text, value=value, variable=self.method_var, bg=T.BG, fg=T.TEXT,
                              selectcolor=T.FIELD, activebackground=T.BG, activeforeground=T.CYAN, font=T.FONT_B,
                              highlightthickness=0, bd=0, anchor="w", cursor="hand2")

    def _build(self):
        Heading(self, "PLUS ULTRA", "Settings", color=T.RED).pack(anchor="w", padx=12, pady=(12, 0))
        tk.Label(self, text="Plus Ultra silences everything else on this PC that uses the network while a focused "
                            "download runs, then puts it all back. It never touches the download or its files.",
                 bg=T.BG, fg=T.MUTED, font=T.FONT_S, wraplength=1000, justify="left").pack(anchor="w", padx=12, pady=(2, 6))
        cols = tk.Frame(self, bg=T.BG)
        cols.pack(fill="both", expand=True, padx=12)
        cols.columnconfigure(0, weight=1, uniform="c")
        cols.columnconfigure(1, weight=1, uniform="c")
        left = tk.Frame(cols, bg=T.BG)
        right = tk.Frame(cols, bg=T.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        # ---- left: method + fallbacks + behaviour
        admin = self.app.ultra.is_admin() if self.app.ultra is not None else False
        Heading(left, "DEFAULT METHOD").pack(anchor="w")
        for m in PU.METHODS:
            title, about = PU.METHOD_INFO[m]
            self._radio(left, title + ("   (recommended)" if m == "suspend" else ""), m).pack(anchor="w", pady=(6, 0))
            note = about
            if m != "suspend":
                note += "  Administrator now: " + ("YES" if admin else "NO - this method would fall back to Suspend.")
            tk.Label(left, text=note, bg=T.BG, fg=T.MUTED, font=T.FONT_S, wraplength=470, justify="left"
                     ).pack(anchor="w", padx=(24, 0))
        Heading(left, "FALLBACKS").pack(anchor="w", pady=(14, 0))
        ttk.Checkbutton(left, text="If a method fails for a program, try the next one (recommended)",
                        variable=self.fallback_var).pack(anchor="w", pady=(4, 0))
        tk.Label(left, textvariable=self.chain_var, bg=T.BG, fg=T.CYAN, font=T.FONT_S, wraplength=470, justify="left"
                 ).pack(anchor="w", padx=(24, 0))
        ttk.Checkbutton(left, text="Also pause Windows Update / BITS / Delivery Optimization (needs administrator)",
                        variable=self.alsosvc_var).pack(anchor="w", pady=(6, 0))
        tk.Label(left, text="Services are never stopped while an update or installer is running, and only the ones "
                            "that were running are started again.",
                 bg=T.BG, fg=T.MUTED, font=T.FONT_S, wraplength=470, justify="left").pack(anchor="w", padx=(24, 0))
        Heading(left, "BEHAVIOUR & SAFETY").pack(anchor="w", pady=(14, 0))
        ttk.Checkbutton(left, text="Show me what will be silenced before it starts",
                        variable=self.confirm_var).pack(anchor="w", pady=(4, 0))
        ttk.Checkbutton(left, text="Start Plus Ultra automatically whenever Focus starts",
                        variable=self.auto_var).pack(anchor="w", pady=(2, 0))
        row = tk.Frame(left, bg=T.BG)
        row.pack(anchor="w", pady=(4, 0))
        tk.Label(row, text="Always put everything back after at most", bg=T.BG, fg=T.TEXT, font=T.FONT).pack(side="left")
        ttk.Spinbox(row, from_=5, to=1440, increment=15, width=5, textvariable=self.max_var,
                    font=T.FONT).pack(side="left", padx=6)
        tk.Label(row, text="minutes", bg=T.BG, fg=T.TEXT, font=T.FONT).pack(side="left")
        tk.Label(left, text="Always restored when: the download finishes, fails or is cancelled; Focus is turned off; "
                            "the app closes; the app crashes (a small watchdog restores everything); or on the next "
                            "start. Emergency: PLUS-ULTRA-RESTORE.bat.",
                 bg=T.BG, fg=T.MUTED, font=T.FONT_S, wraplength=470, justify="left").pack(anchor="w", pady=(6, 0))

        # ---- right: which programs
        Heading(right, "WHICH PROGRAMS").pack(anchor="w")
        for g, (label, names) in PU.KNOWN_GROUPS.items():
            ttk.Checkbutton(right, text=label, variable=self.group_vars[g]).pack(anchor="w", pady=(4, 0))
            tk.Label(right, text=", ".join(n[:-4] for n in names[:6]) + (" ..." if len(names) > 6 else ""),
                     bg=T.BG, fg=T.MUTED, font=T.FONT_S).pack(anchor="w", padx=(24, 0))
        ttk.Checkbutton(right, text="Also silence ANY other program that is using the network right now",
                        variable=self.other_var).pack(anchor="w", pady=(10, 0))
        tk.Label(right, text="Also silence these (program names, separated by commas):", bg=T.BG, fg=T.TEXT,
                 font=T.FONT_S).pack(anchor="w", pady=(10, 0))
        ttk.Entry(right, textvariable=self.custom_var, font=T.FONT).pack(fill="x")
        tk.Label(right, text="NEVER touch these (program names, separated by commas):", bg=T.BG, fg=T.TEXT,
                 font=T.FONT_S).pack(anchor="w", pady=(8, 0))
        ttk.Entry(right, textvariable=self.never_var, font=T.FONT).pack(fill="x")
        tk.Label(right, text="Always protected, whatever you tick: Windows itself, anything inside the Windows folder, "
                             "security software, VPNs, remote-access tools, command windows, this app and its download "
                             "tools (yt-dlp, ffmpeg).",
                 bg=T.BG, fg=T.MUTED, font=T.FONT_S, wraplength=470, justify="left").pack(anchor="w", pady=(8, 0))

        # ---- bottom: dry run output + buttons
        self.out = tk.Text(self, height=7, wrap="word", bg=T.FIELD, fg=T.TEXT, font=T.FONT_S, relief="flat", padx=8, pady=6,
                           highlightthickness=1, highlightbackground=T.EDGE)
        self.out.pack(fill="x", padx=12, pady=(8, 0))
        self.out.insert("end", "Press \"Test (changes nothing)\" to see which programs Plus Ultra would silence "
                               "with the settings above.")
        self.out.configure(state="disabled")
        bar = tk.Frame(self, bg=T.BG)
        bar.pack(fill="x", padx=12, pady=10)
        NeonButton(bar, "Save", self._save, color=T.GREEN).pack(side="left")
        NeonButton(bar, "Test (changes nothing)", self._test, color=T.CYAN).pack(side="left", padx=8)
        NeonButton(bar, "Restore everything now", self._restore, color=T.YELLOW).pack(side="left")
        NeonButton(bar, "Defaults", self._defaults, color=T.MUTED).pack(side="left", padx=8)
        tk.Label(bar, textvariable=self.msg_var, bg=T.BG, fg=T.GREEN, font=T.FONT_S).pack(side="left", padx=8)
        NeonButton(bar, "Close", self.destroy, color=T.MAGENTA).pack(side="right")

    # ---- helpers ----
    def _collect(self):
        def names(s):
            return [n for n in (PU.clean_name(x) for x in re.split(r"[,;\n]", s)) if n]
        try:
            mins = int(self.max_var.get())
        except (tk.TclError, ValueError):
            mins = 240
        return PU.merged_settings({
            "method": self.method_var.get(), "fallback": bool(self.fallback_var.get()),
            "also_services": bool(self.alsosvc_var.get()), "confirm": bool(self.confirm_var.get()),
            "auto": bool(self.auto_var.get()), "include_other": bool(self.other_var.get()),
            "max_minutes": mins, "groups": {g: bool(v.get()) for g, v in self.group_vars.items()},
            "custom": names(self.custom_var.get()), "never": names(self.never_var.get()),
            "services": PU.merged_settings(self.app.settings.get("plus_ultra"))["services"]})

    def _chain(self):
        m = self.method_var.get()
        first = m if m in ("suspend", "firewall") else "suspend"
        order = [first] + ([x for x in ("suspend", "firewall") if x != first] if self.fallback_var.get() else [])
        text = "Order for programs:  " + "  ->  ".join(PU.METHOD_INFO[x][0] for x in order)
        if m == "services":
            text += "   (Windows services are stopped as well; programs use the order above)"
        self.chain_var.set(text)

    def _say(self, text):
        self.out.configure(state="normal")
        self.out.delete("1.0", "end")
        self.out.insert("end", text)
        self.out.configure(state="disabled")

    def _save(self):
        cfg = self._collect()
        self.app.settings["plus_ultra"] = cfg
        try:
            save_settings(self.app.settings)
            self.msg_var.set("Saved")
        except OSError as e:
            self.msg_var.set(f"Could not save: {e}")
        self.after(2500, lambda: self.msg_var.set(""))

    def _defaults(self):
        d = PU.merged_settings(None)
        self.method_var.set(d["method"])
        self.fallback_var.set(d["fallback"])
        self.alsosvc_var.set(d["also_services"])
        self.confirm_var.set(d["confirm"])
        self.auto_var.set(d["auto"])
        self.other_var.set(d["include_other"])
        self.max_var.set(d["max_minutes"])
        for g, v in self.group_vars.items():
            v.set(d["groups"][g])
        self.custom_var.set("")
        self.never_var.set("")
        self.msg_var.set("Defaults loaded - press Save to keep them")

    def _test(self):
        u = self.app.ultra
        if u is None or not u.supported:
            self._say("Plus Ultra needs Windows.")
            return
        self._say("Looking...")
        cfg = self._collect()

        def work():
            try:
                rows = u.scan(cfg)
                admin = u.is_admin()
            except Exception as e:                      # noqa: BLE001
                rows, admin = [], False
                text = f"Could not scan: {e}"
            else:
                m = cfg["method"]
                lines = [f"Method: {PU.METHOD_INFO[m][0]}   |   Administrator: {'yes' if admin else 'no'}   |   "
                         f"Fallback: {'on' if cfg['fallback'] else 'off'}"]
                if m != "suspend" and not admin:
                    lines.append("Note: this method needs administrator, so Suspend would be used instead.")
                lines.append(f"{len(rows)} program(s) would be silenced (nothing was changed):")
                for r in rows:
                    lines.append(f"  - {r['name']}  [{r['group']}]  {len(r['pids'])} process(es)"
                                 + ("  (using the network now)" if r["net"] else ""))
                text = "\n".join(lines)
            try:
                self.after(0, lambda: self._say(text))
            except Exception:                           # noqa: BLE001
                pass
        threading.Thread(target=work, daemon=True).start()

    def _restore(self):
        u = self.app.ultra
        if u is None:
            return
        if self.app.ultra_busy:
            self.msg_var.set("Busy - try again in a moment")
            return
        self.app._ultra_thread(u.release)
        self.msg_var.set("Restoring everything...")
        self.after(3000, lambda: self.msg_var.set(""))
