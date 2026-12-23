"""Window layout: building the widgets, the slide-in panels and responsive sizing."""
import time

import tkinter as tk
from tkinter import ttk

from dlp.ui import theme as T
from dlp.optional import PU
from dlp.args import EXTRAS
from dlp.constants import BROWSERS
from dlp.folders import quick_folders
from dlp.ui.banner import Banner
from dlp.ui.dialogs.manage import ManageDialog
from dlp.ui.dialogs.sites import SitesDialog
from dlp.ui.theme import lerp
from dlp.ui.widgets import AllForOneButton, NeonButton, section, ThemedCombobox
from dlp.ui.window.columns import Col, FlexColumns


class LayoutMixin:
    """Window layout: building the widgets, the slide-in panels and responsive sizing."""

    # ---------------- UI ----------------
    def _build(self):
        self.banner = Banner(self)
        self.banner.pack(fill="x")

        # status bar first so it always stays at the bottom
        self.status_var = tk.StringVar()
        self.data_var = tk.StringVar()
        sbar = tk.Frame(self, bg=T.STATUS)
        sbar.pack(fill="x", side="bottom")
        data_lbl = tk.Label(sbar, textvariable=self.data_var, bg=T.STATUS, fg=T.MAGENTA, font=T.FONT_S,
                            anchor="e", padx=10, pady=5, cursor="hand2")
        data_lbl.pack(side="right")
        data_lbl.bind("<Button-1>", lambda e: self.open_bandwidth())       # click = open the bandwidth review
        tk.Label(sbar, textvariable=self.status_var, bg=T.STATUS, fg=T.CYAN, font=T.FONT_S,
                 anchor="w", padx=10, pady=5).pack(side="left", fill="x", expand=True)

        # tab strip + page area (the Downloads page is self.page_dl; the Dashboard page is built when first opened)
        self._build_tabs()

        # bottom bar is packed BEFORE the big sections so a small window can never push it out of view
        self.f5 = tk.Frame(self.page_dl, bg=T.BG)
        self.f5.pack(side="bottom", fill="x", padx=16, pady=(6, 12))

        self._build_focusbar()                  # Setup (default) | Error Logs

        # setup sections (can be folded away with the "Setup" button when the window is small)
        self.setup_wrap = tk.Frame(self.page_dl, bg=T.BG)         # clips the panel while it slides open / shut
        self.setup_wrap.pack(fill="x")
        self.setup = tk.Frame(self.setup_wrap, bg=T.BG)
        self.setup.pack(fill="x")

        # links
        f1 = section(self.setup, "TARGET LINKS", "One link per line  \u00B7  Ctrl+Enter to start", num="01")
        f1.pack(fill="x", padx=16, pady=(10, 8))
        self.url_text = tk.Text(f1, height=3, wrap="none", undo=True, font=T.FONT_MONO,
                                bg=T.FIELD, fg=T.CYAN, insertbackground=T.MAGENTA,
                                selectbackground=T.MAGENTA, selectforeground=T.ACC_FG,
                                relief="flat", highlightthickness=1, highlightbackground=T.EDGE,
                                highlightcolor=T.CYAN, padx=10, pady=8)
        self.url_text.pack(side="left", fill="x", expand=True, padx=(14, 8), pady=12)
        self.url_hint = tk.Label(self.url_text, text="Paste or type video, playlist or channel links here...",
                                 bg=T.FIELD, fg=lerp(T.MUTED, T.FIELD, 0.25), font=T.FONT_MONO, cursor="xterm")
        self.url_hint.bind("<Button-1>", lambda e: self.url_text.focus_set())
        self.url_text.bind("<Control-Return>", lambda e: (self.start_downloads(), "break")[1])
        NeonButton(f1, "Paste", self._paste).pack(side="left", padx=(0, 10), anchor="n", pady=10)
        rs = tk.Frame(self.setup, bg=T.BG)
        rs.pack(fill="x", padx=18, pady=(0, 4))
        self.site_var = tk.StringVar()
        tk.Label(rs, textvariable=self.site_var, bg=T.BG, fg=T.MUTED, font=T.FONT_S, anchor="w").pack(side="left")
        NeonButton(rs, "Supported sites", lambda: SitesDialog(self), color=T.MUTED).pack(side="right")
        for ev in ("<KeyRelease>", "<<Paste>>", "<<Cut>>", "<ButtonRelease-1>"):
            self.url_text.bind(ev, lambda e: self.after_idle(self._update_sites), add="+")
        self._update_sites()

        # format
        f2 = section(self.setup, "OUTPUT FORMAT", "Category, code and extras", num="02")
        f2.pack(fill="x", padx=16, pady=8)
        row = ttk.Frame(f2)
        row.pack(fill="x", padx=14, pady=(12, 8))
        NeonButton(row, "\u25B6  Download", self.start_downloads, color=T.MAGENTA, big=True).pack(side="right")
        ttk.Label(row, text="Category").pack(side="left")
        self.cat_var = tk.StringVar()
        self.cat_cb = ThemedCombobox(row, textvariable=self.cat_var, state="readonly", width=9, font=T.FONT)
        self.cat_cb.pack(side="left", padx=(6, 16))
        self.cat_cb.bind("<<ComboboxSelected>>", lambda e: self._fill_codes())
        ttk.Label(row, text="Code").pack(side="left")
        self.code_var = tk.StringVar()
        self.code_cb = ThemedCombobox(row, textvariable=self.code_var, state="readonly", width=28, font=T.FONT)
        self.code_cb.pack(side="left", padx=(6, 12))
        self.code_cb.bind("<<ComboboxSelected>>", lambda e: self._show_args())
        NeonButton(row, "Customize code", lambda: ManageDialog(self), color=T.YELLOW).pack(side="left")
        NeonButton(row, "Quality...", self.open_preview, color=T.CYAN).pack(side="left", padx=(6, 0))
        self.playlist_var = tk.BooleanVar(value=bool(self.settings["playlist"]))
        ttk.Checkbutton(row, text="Whole playlist", variable=self.playlist_var).pack(side="left", padx=16)
        rx = ttk.Frame(f2)
        rx.pack(fill="x", padx=14, pady=(0, 8))
        ttk.Label(rx, text="Add").pack(side="left")
        self.extra_vars, self.extra_cbs = {}, {}
        saved_extras = self.settings.get("extras") if isinstance(self.settings.get("extras"), list) else []
        for key, label, _a, _v in EXTRAS:
            self.extra_vars[key] = tk.BooleanVar(value=key in saved_extras)
            cb = ttk.Checkbutton(rx, text=label, variable=self.extra_vars[key], command=self._show_args)
            cb.pack(side="left", padx=(10, 0))
            self.extra_cbs[key] = cb
        self.fallback_var = tk.BooleanVar(value=bool(self.settings.get("fallback_standard", True)))
        ttk.Checkbutton(rx, text="If it fails, retry with Standard", variable=self.fallback_var,
                        command=self._show_args).pack(side="left", padx=(24, 0))
        self.args_var = tk.StringVar()
        args_lbl = tk.Label(f2, textvariable=self.args_var, bg=T.BG, fg=T.MUTED, font=T.FONT_S, wraplength=1000,
                            justify="left", anchor="w")
        args_lbl.pack(fill="x", padx=16, pady=(0, 12))
        f2.bind("<Configure>", lambda e: args_lbl.config(wraplength=max(200, e.width - 30)))

        # save location
        f3 = section(self.setup, "SAVE LOCATION & SYSTEM", "Where files go and how downloads behave", num="03")
        f3.pack(fill="x", padx=16, pady=8)
        r3 = ttk.Frame(f3)
        r3.pack(fill="x", padx=14, pady=(12, 8))
        ttk.Label(r3, text="Save to").pack(side="left")
        self.out_var = tk.StringVar(value=self.settings["out_dir"])
        self.out_cb = ThemedCombobox(r3, textvariable=self.out_var, font=T.FONT,
                                   values=self.settings.get("recent_dirs", []))
        self.out_cb.pack(side="left", fill="x", expand=True, padx=6)
        self.out_cb.bind("<<ComboboxSelected>>", lambda e: self._dir_check())
        self.out_cb.bind("<FocusOut>", lambda e: self._normalize_dir())
        self.out_cb.bind("<Return>", lambda e: self._normalize_dir())
        NeonButton(r3, "Browse...", self._browse).pack(side="left")
        NeonButton(r3, "Open folder", self._open_folder).pack(side="left", padx=(6, 0))

        rq = ttk.Frame(f3)
        rq.pack(fill="x", padx=14, pady=(0, 8))
        ttk.Label(rq, text="Quick pick").pack(side="left", padx=(0, 6))
        for label, path in quick_folders():
            NeonButton(rq, label, lambda p=path: self._set_dir(p), color=T.MUTED).pack(side="left", padx=(0, 5))
        self.dir_info = tk.Label(rq, text="", bg=T.BG, fg=T.MUTED, font=T.FONT_S, anchor="e")
        self.dir_info.pack(side="right")

        # the system checkboxes fold away on their own, so a smaller window still shows links, format and folder
        self.sys_opts = ttk.Frame(f3)
        self.sys_opts.pack(fill="x")
        self.sys_shown, self.sys_auto = True, True
        self.btn_sys = NeonButton(rq, "\u25BE Options", self._toggle_sys, color=T.MUTED)
        self.btn_sys.pack(side="right", padx=(8, 0))
        r4 = ttk.Frame(self.sys_opts)
        r4.pack(fill="x", padx=14, pady=(2, 8))
        self.ask_var = tk.BooleanVar(value=bool(self.settings.get("ask_each_time")))
        ttk.Checkbutton(r4, text="Ask where to save every time I press Download",
                        variable=self.ask_var).pack(side="left")
        ttk.Label(r4, text="      Parallel").pack(side="left")
        self.par_var = tk.IntVar(value=int(self.settings["max_parallel"]))
        ttk.Spinbox(r4, from_=1, to=10, width=3, textvariable=self.par_var, font=T.FONT).pack(side="left", padx=6)
        ttk.Label(r4, text="   Cookies").pack(side="left")
        self.cookie_var = tk.StringVar(value=self.settings["cookies"])
        ThemedCombobox(r4, textvariable=self.cookie_var, values=BROWSERS, state="readonly",
                     width=8, font=T.FONT).pack(side="left", padx=6)
        r5 = ttk.Frame(self.sys_opts)
        r5.pack(fill="x", padx=14, pady=(0, 8))
        self.verify_var = tk.BooleanVar(value=bool(self.settings.get("verify_files", True)))
        ttk.Checkbutton(r5, text="Check every file after it downloads (recommended)",
                        variable=self.verify_var).pack(side="left")
        self.deep_var = tk.BooleanVar(value=bool(self.settings.get("deep_check", False)))
        ttk.Checkbutton(r5, text="Deep check: decode the whole file (slower)",
                        variable=self.deep_var).pack(side="left", padx=16)
        r6 = ttk.Frame(self.sys_opts)
        r6.pack(fill="x", padx=14, pady=(0, 8))
        self.polite_var = tk.BooleanVar(value=bool(self.settings.get("polite", True)))
        ttk.Checkbutton(r6, text="Polite: low priority (other apps stay smooth)",
                        variable=self.polite_var).pack(side="left")
        self.disk_var = tk.BooleanVar(value=bool(self.settings.get("disk_guard", True)))
        ttk.Checkbutton(r6, text="Pause when the disk is almost full",
                        variable=self.disk_var).pack(side="left", padx=16)
        self.boost_var = tk.BooleanVar(value=bool(self.settings.get("focus_boost", True)))
        ttk.Checkbutton(r6, text="Focus boost: extra connections",
                        variable=self.boost_var).pack(side="left")
        r7 = ttk.Frame(self.sys_opts)
        r7.pack(fill="x", padx=14, pady=(0, 8))
        self.idname_var = tk.BooleanVar(value=bool(self.settings.get("video_id_in_name", True)))
        ttk.Checkbutton(r7, text="Add the video ID to file names (same-title videos never overwrite each other)",
                        variable=self.idname_var,
                        command=lambda: self.settings.update(video_id_in_name=bool(self.idname_var.get()))
                        ).pack(side="left")
        self.local_var = tk.BooleanVar(value=bool(self.settings.get("allow_local_links", False)))
        ttk.Checkbutton(r7, text="Allow local-network links from the browser (off is safer)",
                        variable=self.local_var, command=self._local_links_changed).pack(side="left", padx=16)
        r8 = ttk.Frame(self.sys_opts)
        r8.pack(fill="x", padx=14, pady=(0, 12))
        self.archive_var = tk.BooleanVar(value=bool(self.settings.get("use_archive", False)))
        ttk.Checkbutton(r8, text="Skip videos I already downloaded (remembered in download-archive.txt)",
                        variable=self.archive_var, command=self._archive_changed).pack(side="left")
        self.archive_lbl = tk.Label(r8, text="", bg=T.BG, fg=T.MUTED, font=T.FONT_S, anchor="w")
        self.archive_lbl.pack(side="left", padx=(12, 0))
        NeonButton(r8, "Forget all", self._archive_forget, color=T.MUTED).pack(side="right")
        self._archive_refresh(force=True)
        self.after(4000, self._archive_tick)
        self.out_var.trace_add("write", lambda *a: self._schedule_dir_check())

        # job list
        f4 = section(self.page_dl, "DOWNLOAD QUEUE", "Double-click a row to open its log", num="04")
        f4.pack(fill="both", expand=True, padx=16, pady=8)
        self.f4 = f4
        sel = tk.Frame(f4, bg=T.BG)
        sel.pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(sel, text="Select:", bg=T.BG, fg=T.MUTED, font=T.FONT_S).pack(side="left", padx=(2, 6))
        for txt, mode in (("All", "all"), ("None", "none"), ("Failed", "failed"),
                          ("Finished", "done"), ("Active", "active")):
            NeonButton(sel, txt, lambda m=mode: self._select_mode(m), color=T.MUTED).pack(side="left", padx=(0, 5))
        self.sel_lbl = tk.Label(sel, text="", bg=T.BG, fg=T.CYAN, font=T.FONT_S)
        self.sel_lbl.pack(side="right", padx=4)
        self.btn_setup = NeonButton(sel, "\u25BE Setup", self._toggle_setup, color=T.CYAN)
        self.btn_setup.pack(side="right", padx=4)
        NeonButton(sel, "Bandwidth", self.open_bandwidth, color=T.MAGENTA).pack(side="right", padx=4)
        if PU is not None:
            NeonButton(sel, "Plus Ultra", self.open_ultra_settings, color=T.RED).pack(side="right", padx=4)
        NeonButton(sel, "Appearance", self.open_appearance, color=T.YELLOW).pack(side="right", padx=4)
        NeonButton(sel, "Browser", self.open_browser_setup, color=T.GREEN).pack(side="right", padx=4)
        self.queue_lbl = tk.Label(sel, text="", bg=T.BG, fg=T.YELLOW, font=T.FONT_S)
        self.queue_lbl.pack(side="left", padx=(12, 0))
        inner = ttk.Frame(f4)
        inner.pack(fill="both", expand=True, padx=8, pady=8)
        cols = (Col("sel", "\u2610", 34, 34, "center", True), Col("id", "#", 30, 30, "center", True),
                Col("title", "TITLE", 240, 90, "w"), Col("format", "FORMAT", 104, 72, "center"),
                Col("status", "STATUS", 220, 90, "center"), Col("size", "SIZE", 84, 62, "center"),
                Col("pct", "PROGRESS", 230, 120, "w"), Col("speed", "SPEED", 78, 74, "center"),
                Col("eta", "ETA", 56, 54, "center"))
        self.tree = ttk.Treeview(inner, columns=[c.cid for c in cols], show="headings", selectmode="extended", height=4)
        self.flex_cols = FlexColumns(self.tree, cols, scale=T.font_scale())
        sb = ttk.Scrollbar(inner, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=lambda a, b: (sb.set(a, b), self._place_bars()))
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("run", foreground=T.CYAN)
        self.tree.tag_configure("queued", foreground=T.MUTED)
        self.tree.tag_configure("done", foreground=T.GREEN)
        self.tree.tag_configure("failed", foreground=T.RED)
        self.tree.tag_configure("cancelled", foreground=T.MUTED)
        self.tree.tag_configure("warnfile", foreground=T.YELLOW)
        self.tree.tag_configure("focus", foreground=T.YELLOW)
        self.tree.tag_configure("parked", foreground=T.PARK)
        self.tree.bind("<Button-1>", self._on_tree_click, add="+")       # "+": keep the column-drag handler
        self.tree.bind("<Double-1>", self._on_dbl)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<space>", self._on_space)
        self.tree.bind("<Delete>", lambda e: (self.remove_selected(), "break")[1])
        self.tree.bind("<Control-a>", lambda e: (self._select_mode("all"), "break")[1])
        for ev in ("<Configure>", "<B1-Motion>", "<ButtonRelease-1>"):
            self.tree.bind(ev, lambda e: self.after_idle(self._place_bars), add="+")
        self._init_row_tips()
        self.bind("<Configure>", self._on_resize, add="+")

        # the Focus switch is packed first so a narrow window can never push it out of view
        # Stage 1 "Focus"; once a download has the focus, "Plus Ultra" takes Focus's place (stage 2)
        self.focus_slot = tk.Frame(self.f5, bg=T.BG)
        self.focus_slot.pack(side="right", padx=(10, 0))
        self.btn_focus = NeonButton(self.focus_slot, "\u26A1 Focus", self.toggle_focus, color=T.YELLOW)
        self.btn_focus.pack(side="right")
        self.btn_ultra = AllForOneButton(self.focus_slot, "\u26A1 Plus Ultra", self.toggle_ultra,
                                         texts=("\u26A1 Plus Ultra ON", "\u26A1 Working..."))
        self.btn_exit = NeonButton(self.focus_slot, "\u2715 Exit Focus",
                                   lambda: self._release_focus("Focus turned off - other downloads are resuming"),
                                   color=T.YELLOW)

        # bottom bar: the buttons shown here depend on what is ticked
        self.act = tk.Frame(self.f5, bg=T.BG)
        self.act.pack(side="left")
        self.btn_toggle = NeonButton(self.act, "\u25B8 Actions", self._toggle_actions, color=T.MAGENTA)
        self.btn_cancel = NeonButton(self.act, "Cancel", self.cancel_selected, color=T.RED)
        self.btn_continue = NeonButton(self.act, "Continue", self.continue_selected, color=T.GREEN)
        self.btn_restart = NeonButton(self.act, "Restart", self.restart_selected, color=T.YELLOW)
        self.btn_remove = NeonButton(self.act, "Delete", self.remove_selected, color=T.RED)
        self.act_hint = tk.Label(self.act, bg=T.BG, fg=T.MUTED, font=T.FONT_S,
                                 text="Tick a box \u2610 to choose downloads")
        NeonButton(self.f5, "Update yt-dlp", lambda: self.update_ytdlp(False), color=T.GREEN).pack(side="right")
        NeonButton(self.f5, "Diagnostics", self.open_diagnostics, color=T.CYAN).pack(side="right", padx=(0, 6))
        self.btn_clear_finished = NeonButton(self.f5, "Clear finished", self.clear_finished)
        self.btn_clear_finished.pack(side="right", padx=6)
        # always there (dimmed while nothing has failed): restarts ALL failed downloads in one click, or Ctrl+Shift+R
        self.btn_restart_failed = NeonButton(self.f5, "\u21BB Restart all failed", self.restart_all_failed,
                                             color=T.MUTED)
        self.btn_restart_failed.pack(side="right", padx=(0, 6))
        self._restart_failed_n = -1
        self._build_detail()
        self._build_errlog()
        self.bind("<Control-R>", lambda e: self.restart_all_failed())
        self._update_actions()
        self.after(150, self._dir_check)

    def _set_sys(self, show):
        if show == self.sys_shown:
            return
        self.sys_shown = show
        if show:
            self.sys_opts.pack(fill="x")
        else:
            self.sys_opts.pack_forget()
        self.btn_sys.set_text(("\u25BE" if show else "\u25B8") + " Options")

    def _toggle_sys(self):
        self.sys_auto = False                       # the person decided
        self._set_sys(not self.sys_shown)

    def _focus_setup(self):
        """The Setup tab: come back to Setup, or open it up fully when it is already selected."""
        if self.compartment != "setup":
            self.show_compartment("setup")
            return
        self.setup_auto = self.sys_auto = False
        self._set_sys(True)
        self._set_setup(True)

    def _build_detail(self):
        """Details panel: hidden until a finished / failed row needs explaining."""
        self.detail = section(self.page_dl, "DETAILS")
        top = tk.Frame(self.detail, bg=T.BG)
        top.pack(fill="x", padx=10, pady=(8, 2))
        NeonButton(top, "\u2715", lambda: self._hide_detail(True), color=T.MUTED).pack(side="right")
        NeonButton(top, "Full log", self._show_log, color=T.GREEN).pack(side="right", padx=6)
        self.copy_btn = NeonButton(top, "Copy", self._copy_detail, color=T.YELLOW)
        self.copy_btn.pack(side="right")
        self.more_btn = NeonButton(top, "Show more", self._toggle_detail, color=T.CYAN)
        self.more_btn.pack(side="right", padx=6)
        self.detail_title = tk.Label(top, text="", bg=T.BG, fg=T.RED, font=T.FONT_B, anchor="w")
        self.detail_title.pack(side="left", fill="x", expand=True)
        body = tk.Frame(self.detail, bg=T.BG)
        body.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.detail_txt = tk.Text(body, height=4, wrap="word", font=T.FONT_LOG, bg=T.DEEP, fg=T.TEXT,
                                  relief="flat", padx=8, pady=6, highlightthickness=1,
                                  highlightbackground=T.EDGE, state="disabled", cursor="arrow")
        dsb = ttk.Scrollbar(body, orient="vertical", command=self.detail_txt.yview)
        self.detail_txt.configure(yscrollcommand=dsb.set)
        self.detail_txt.pack(side="left", fill="both", expand=True)
        dsb.pack(side="right", fill="y")
        for tag, color, bold in (("head", T.CYAN, True), ("err", T.RED, False), ("warn", T.YELLOW, False),
                                 ("hint", T.GREEN, False), ("ok", T.GREEN, True), ("dim", T.MUTED, False),
                                 ("text", T.TEXT, False)):
            self.detail_txt.tag_configure(tag, foreground=color,
                                          font=T.FONT_LOG_B if bold else T.FONT_LOG)

    def _actions_changed(self):
        jobs = self._target_jobs()
        sig = (tuple(j.id for j in jobs), tuple(j.state for j in jobs), len(self.checked), len(self.jobs))
        if sig != self._act_sig:
            self._update_actions()

    def _update_actions(self):
        """Show only the buttons that make sense for the chosen downloads."""
        jobs = self._target_jobs()
        active = [j for j in jobs if j.state in ("queued", "running")]
        resumable = [j for j in jobs if j.state in ("failed", "cancelled")]
        finished = [j for j in jobs if j.state in ("failed", "cancelled", "done")]
        for w in (self.btn_toggle, self.btn_cancel, self.btn_continue, self.btn_restart,
                  self.btn_remove, self.act_hint):
            w.pack_forget()
        has = bool(jobs)
        if has != self._had_sel:           # picking something opens the toggle, picking nothing folds it
            self.act_open, self._had_sel = has, has
        self.btn_toggle.set_text(("\u25BE" if self.act_open else "\u25B8") +
                                 (f" Actions ({len(jobs)})" if has else " Actions"))
        self.btn_toggle.pack(side="left", padx=(0, 8))
        if self.act_open:
            shown = False
            for btn, lst, label in ((self.btn_cancel, active, "Cancel"), (self.btn_continue, resumable, "Continue"),
                                    (self.btn_restart, finished, "Restart"), (self.btn_remove, jobs, "Delete")):
                if lst:
                    btn.set_text(f"{label} ({len(lst)})")
                    btn.pack(side="left", padx=(0, 6))
                    shown = True
            if not shown:
                self.act_hint.pack(side="left")
        if self.checked:
            self.sel_lbl.config(text=f"{len(self.checked)} ticked")
        elif jobs:
            self.sel_lbl.config(text=f"{len(jobs)} highlighted")
        else:
            self.sel_lbl.config(text="")
        all_on = bool(self.jobs) and all(i in self.checked for i in self.jobs)
        self.tree.heading("sel", text="\u2611" if all_on else "\u2610")
        self._act_sig = (tuple(j.id for j in jobs), tuple(j.state for j in jobs),
                         len(self.checked), len(self.jobs))

    def _toggle_actions(self):
        self.act_open = not self.act_open
        self._update_actions()

    def _toggle_setup(self):
        self.setup_auto = False                     # the person decided - stop auto-folding
        if self.compartment != "setup":             # asking for Setup from Error Logs: go back to it
            self.show_compartment("setup")
            self._set_setup(True)
            return
        self._set_setup(not self.setup_open)

    def _set_setup(self, show):
        if show == self.setup_open:
            return
        self.setup_open = show
        self.btn_setup.set_text(("\u25BE" if show else "\u25B8") + " Setup")
        try:
            self._slide_setup(show)
        except tk.TclError:                              # animation trouble: just switch instantly
            self._slide_job = self._slide_h = None
            self.setup.place_forget()
            self.setup.pack(fill="x")
            self.setup_wrap.pack_propagate(True)
            if show:
                self.setup_wrap.pack(fill="x", before=self.f4)
            else:
                self.setup_wrap.pack_forget()

    def _stop_slide(self):
        """Finish any running slide at once and leave the setup panel in its normal packed form."""
        if self._slide_job is not None:
            self.after_cancel(self._slide_job)
        self._slide_job = self._slide_h = None
        self.setup.place_forget()
        self.setup.pack(fill="x")
        self.setup_wrap.pack_propagate(True)
        if not self.setup_open:
            self.setup_wrap.pack_forget()

    def _slide_setup(self, show):
        """Open / close the setup panel with an eased slide instead of a jump."""
        wrap, inner = self.setup_wrap, self.setup
        if self._slide_job is not None:
            self.after_cancel(self._slide_job)
            self._slide_job = None
        self.update_idletasks()
        full = max(1, inner.winfo_reqheight())
        if self._slide_h is None:                         # at rest: switch to a clipping frame of fixed height
            if wrap.winfo_ismapped():
                start = max(1, wrap.winfo_height())
                wrap.configure(height=start)
                wrap.pack_propagate(False)
            else:
                start = 0
                wrap.configure(height=1)
                wrap.pack_propagate(False)
                wrap.pack(fill="x", before=self.f4)
            inner.pack_forget()
            inner.place(x=0, y=0, relwidth=1.0, height=full)
        else:                                             # reversed in the middle of a slide
            start = self._slide_h
        goal = full if show else 0
        t0 = time.perf_counter()
        dur = 0.16 + 0.14 * min(1.0, abs(goal - start) / 300.0)

        def step():
            try:
                p = min(1.0, (time.perf_counter() - t0) / dur)
                e = p * p * (3.0 - 2.0 * p)               # smoothstep: gentle start, gentle landing
                h = int(round(start + (goal - start) * e))
                self._slide_h = h
                wrap.configure(height=max(1, h))
                if p < 1.0:
                    self._slide_job = self.after(12, step)
                    return
                self._slide_job = self._slide_h = None
                inner.place_forget()
                inner.pack(fill="x")
                wrap.pack_propagate(True)
                if not show:
                    wrap.pack_forget()
                self._place_bars()
            except tk.TclError:
                self._slide_job = self._slide_h = None

        step()

    def _on_resize(self, e):
        if e.widget is not self or (e.width, e.height) == self._size:
            return
        self._size = (e.width, e.height)
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(120, self._fit_layout)

    def _fit_layout(self):
        """Small window: fold the setup sections so the queue, buttons and details always have room."""
        self._resize_job = None
        if self.tab != "downloads" or self.compartment != "setup":   # the queue is hidden behind the Dashboard: nothing to fit
            return
        self.update_idletasks()
        qh = self.f4.winfo_height()
        if self.sys_auto and self.setup_auto and self.setup_open:
            if self.sys_shown and qh < 170:
                self._set_sys(False)
                self.update_idletasks()
                qh = self.f4.winfo_height()
            elif not self.sys_shown and qh >= 170 + self.sys_opts.winfo_reqheight() + 10:
                self._set_sys(True)
        if self.setup_auto:
            if self.setup_open and qh < 170:
                self._set_setup(False)
                self._auto_hidden = True
            elif self._auto_hidden and not self.setup_open and qh >= 170 + self.setup.winfo_reqheight() + 30:
                self._set_setup(True)
                self._auto_hidden = False
        if self.detail_open:
            self._apply_detail_size()
        self._place_bars()
