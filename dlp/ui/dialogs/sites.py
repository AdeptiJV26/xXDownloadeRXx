"""Dialog window: sites."""
import tkinter as tk

from dlp.ui import theme as T
from dlp.sites import SITES, STREAM_SITE
from dlp.ui.theme import sized
from dlp.ui.widgets import Heading, NeonButton


# --------------------------------------------------------------------------
# dialog: what to do with downloads left over from last time
# --------------------------------------------------------------------------
class SitesDialog(tk.Toplevel):
    """Read-only list of the sites the app knows about, with a tip for each."""
    def __init__(self, app):
        super().__init__(app)
        self.configure(bg=T.BG)
        self.title("Supported sites")
        self.geometry(sized(self, 820, 560))
        self.minsize(640, 420)
        self.transient(app)
        Heading(self, "SUPPORTED SITES").pack(anchor="w", padx=12, pady=(12, 2))
        tk.Label(self, text="Paste a link and the app picks the right settings. yt-dlp supports hundreds more sites - "
                            "any link it understands will work, even if it is not listed here.",
                 bg=T.BG, fg=T.MUTED, font=T.FONT_S, wraplength=780, justify="left").pack(anchor="w", padx=12)
        box = tk.Text(self, wrap="word", bg=T.FIELD, fg=T.TEXT, font=T.FONT, relief="flat", padx=10, pady=8,
                      highlightthickness=1, highlightbackground=T.EDGE)
        box.pack(fill="both", expand=True, padx=12, pady=10)
        box.tag_configure("name", foreground=T.CYAN, font=T.FONT_B)
        box.tag_configure("exp", foreground=T.YELLOW, font=T.FONT_B)
        box.tag_configure("dim", foreground=T.MUTED)
        box.insert("end", "YouTube  ", "name")
        box.insert("end", "Videos, Shorts, playlists, music. Sign-in prompts: set Cookies.\n\n")
        for site in SITES + [STREAM_SITE]:
            box.insert("end", site["name"] + "  ", "exp" if site.get("experimental") else "name")
            if site.get("login"):
                box.insert("end", "(login may be needed for some content)  ", "dim")
            box.insert("end", "\n" + site["about"] + "\n\n")
        box.insert("end", "Tip: for private or members-only videos, set Cookies (Save location panel) to a browser "
                          "where you are logged in to that site. Only download what you have the right to save.", "dim")
        box.configure(state="disabled")
        NeonButton(self, "Close", self.destroy, color=T.MAGENTA).pack(pady=(0, 12))
        self.bind("<Escape>", lambda e: self.destroy())
