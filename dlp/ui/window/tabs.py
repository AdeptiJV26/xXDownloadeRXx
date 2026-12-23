"""The two tabs under the banner: Downloads (the queue and its settings) and Dashboard (statistics)."""
import tkinter as tk

from dlp.log import get_logger
from dlp.ui import theme as T
from dlp.ui.dashboard import DashboardPage

log = get_logger(__name__)

TABS = (("downloads", "DOWNLOADS"), ("dashboard", "DASHBOARD"))


class TabsMixin:
    """Tab strip + page switching. The Dashboard page is built the first time it is opened."""

    def _build_tabs(self):
        """Packs the tab strip and the page area. self.page_dl is where the Downloads widgets live."""
        self.tab = "downloads"
        self.dashboard = None
        bar = tk.Frame(self, bg=T.BG)
        bar.pack(fill="x", padx=12, pady=(8, 0))
        self.tab_bar = bar                              # the Setup / Error Logs switch sits at its right end
        self._tab_widgets = {}
        for key, text in TABS:
            box = tk.Frame(bar, bg=T.BG, cursor="hand2")
            box.pack(side="left", padx=(0, 6))
            lbl = tk.Label(box, text=text, bg=T.BG, fg=T.MUTED, font=T.FONT_BTN_BIG, padx=16, pady=5, cursor="hand2")
            lbl.pack()
            line = tk.Frame(box, bg=T.BG, height=3)
            line.pack(fill="x")
            for w in (box, lbl, line):
                w.bind("<Button-1>", lambda e, k=key: self.show_tab(k))
                w.bind("<Enter>", lambda e, k=key: self._tab_hover(k, True))
                w.bind("<Leave>", lambda e, k=key: self._tab_hover(k, False))
            self._tab_widgets[key] = (lbl, line)
        tk.Frame(self, bg=T.EDGE, height=1).pack(fill="x", padx=12)
        self.pages = tk.Frame(self, bg=T.BG)
        self.pages.pack(fill="both", expand=True)
        self.page_dl = tk.Frame(self.pages, bg=T.BG)
        self.page_dl.pack(fill="both", expand=True)
        self._style_tabs()
        self.bind("<Control-Key-1>", lambda e: self.show_tab("downloads"))
        self.bind("<Control-Key-2>", lambda e: self.show_tab("dashboard"))

    def _style_tabs(self):
        for key, (lbl, line) in self._tab_widgets.items():
            on = key == self.tab
            lbl.config(fg=T.CYAN if on else T.MUTED)
            line.config(bg=T.CYAN if on else T.BG)

    def _tab_hover(self, key, inside):
        if key != self.tab:
            self._tab_widgets[key][0].config(fg=T.TEXT if inside else T.MUTED)

    def show_tab(self, key):
        if key == self.tab or key not in dict(TABS):
            return
        if key == "dashboard":
            if self.dashboard is None:
                self.dashboard = DashboardPage(self.pages, self)
            self.page_dl.pack_forget()
            if getattr(self, "focusbar", None):
                self.focusbar.pack_forget()
            self.dashboard.pack(fill="both", expand=True)
            self.tab = key
            self.dashboard.on_show()
        else:
            self.dashboard.on_hide()
            self.dashboard.pack_forget()
            self.page_dl.pack(fill="both", expand=True)
            if getattr(self, "focusbar", None):
                self.focusbar.pack(side="right", pady=(0, 3))
            self.tab = key
            self.after(60, self._fit_layout)             # the queue area may have a new size; re-check the folding
        self._style_tabs()
        log.debug("tab: %s", key)
