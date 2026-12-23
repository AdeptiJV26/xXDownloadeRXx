"""The arc reactor icon for every window of the app."""
import os

import tkinter as tk

from dlp.constants import APP_DIR

ICO = os.path.join(APP_DIR, "assets", "arc-reactor.ico")
PNG = os.path.join(APP_DIR, "assets", "arc-reactor.png")


def apply_icon(root):
    """Set the icon for this window and every dialog opened later. A missing file is not an error."""
    try:
        if os.name == "nt" and os.path.exists(ICO):
            root.iconbitmap(default=ICO)
        elif os.path.exists(PNG):
            root._icon_image = tk.PhotoImage(file=PNG)
            root.iconphoto(True, root._icon_image)
    except (tk.TclError, AttributeError):
        pass
