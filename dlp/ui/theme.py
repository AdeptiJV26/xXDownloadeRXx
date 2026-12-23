"""Themes, palettes, fonts and sizing. The colour and font names (BG, CYAN, FONT ...) are filled in by
set_palette / set_fonts; other modules read them as T.BG, T.CYAN ... so a theme change is always seen."""
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from dlp.constants import DEFAULT_SETTINGS, SETTINGS_FILE, upgrade_look
from dlp.util import load_json


# --------------------------------------------------------------------------
# THEMES AND FONTS  (the colour and font names below are filled in by set_palette / set_fonts)
# --------------------------------------------------------------------------


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def lerp(c1, c2, t):
    a, b = _rgb(c1), _rgb(c2)
    t = max(0.0, min(1.0, t))
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _luminance(c):
    def lin(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(x) for x in _rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a, b):
    """WCAG contrast ratio between two colours (1 = identical, 21 = black on white)."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def legible(color, surfaces, target, light):
    """`color` nudged towards white (dark themes) or black (light themes) just far enough to reach the contrast
    `target` on EVERY one of the surfaces it is drawn on. Colours that already pass are returned unchanged."""
    goal = "#000000" if light else "#ffffff"
    c = color
    for step in range(1, 21):
        if min(contrast_ratio(c, s) for s in surfaces) >= target:
            return c
        c = lerp(color, goal, step * 0.05)
    return c


def on_color(c):
    """Black or white, whichever is easier to read on top of colour c."""
    lum = _luminance(c)
    return "#000000" if (lum + 0.05) / 0.05 > 1.05 / (lum + 0.05) else "#ffffff"   # the one with more contrast


def _theme(light=False, **c):
    c["light"] = light
    return c


# Every theme needs these 12 colours. CYAN / MAGENTA are the two accent colours (names kept from the first
# theme), YELLOW / GREEN / RED mean warning / success / error. Everything else is worked out from them.
THEMES = {
    # Iron Man: arc-reactor blue (CYAN) and gold (MAGENTA) on gunmetal, with armour-red edges, headings and selection.
    "Tony Stark": _theme(BG="#0b0c12", PANEL="#141722", FIELD="#0d0f16", EDGE="#74323a",
                         CYAN="#59d8ff", MAGENTA="#ffb62e", YELLOW="#ffd966", GREEN="#46e3a1", RED="#ff4a52",
                         TEXT="#e8f3ff", MUTED="#8b93a8", SEL="#4a1a22",
                         DEEP="#07080d", STATUS="#07080c", HEAD="#2a1218", HEAD_HI="#3d1a24", TRACK="#1a1f2e",
                         GRID2="#1d2230", GRID3="#34405a", DIM="#4a5470", PARK="#a98a3a"),
    "Cyberpunk": _theme(BG="#0a0a14", PANEL="#10101e", FIELD="#0d0d1a", EDGE="#1f3d4d",
                        CYAN="#00f0ff", MAGENTA="#ff2bd6", YELLOW="#fcee0a", GREEN="#39ff14", RED="#ff3860",
                        TEXT="#d6f6ff", MUTED="#6b7a99", SEL="#3a0f3a",
                        DEEP="#05050a", STATUS="#07070f", HEAD="#101028", HEAD_HI="#1a1a3a", TRACK="#16162b",
                        GRID2="#1b2030", GRID3="#2b3a55", DIM="#3b4560", PARK="#b8923a"),
    "Matrix": _theme(BG="#020a04", PANEL="#07140a", FIELD="#040e06", EDGE="#14472a",
                     CYAN="#00ff6a", MAGENTA="#b6ff3c", YELLOW="#e6ff4a", GREEN="#39ff14", RED="#ff4d4d",
                     TEXT="#c8ffd8", MUTED="#5a9470", SEL="#0f3d1c"),
    "Synthwave": _theme(BG="#1a1033", PANEL="#241448", FIELD="#1d1038", EDGE="#4b2a8a",
                        CYAN="#36f9f6", MAGENTA="#ff5ccd", YELLOW="#fede5d", GREEN="#72f1b8", RED="#fe4450",
                        TEXT="#f1e8ff", MUTED="#9b87c9", SEL="#4a1f6e"),
    "Dracula": _theme(BG="#282a36", PANEL="#2f3142", FIELD="#21222c", EDGE="#44475a",
                      CYAN="#8be9fd", MAGENTA="#ff79c6", YELLOW="#f1fa8c", GREEN="#50fa7b", RED="#ff5555",
                      TEXT="#f8f8f2", MUTED="#8189b0", SEL="#44475a"),
    "Nord": _theme(BG="#2e3440", PANEL="#3b4252", FIELD="#272c36", EDGE="#4c566a",
                   CYAN="#88c0d0", MAGENTA="#b48ead", YELLOW="#ebcb8b", GREEN="#a3be8c", RED="#e5808a",
                   TEXT="#eceff4", MUTED="#9099ae", SEL="#434c5e"),
    "Midnight Blue": _theme(BG="#0b1220", PANEL="#111c33", FIELD="#0d1628", EDGE="#24406e",
                            CYAN="#4cc9f0", MAGENTA="#7b9cff", YELLOW="#ffd166", GREEN="#3ddc97", RED="#ff5d73",
                            TEXT="#dbe7ff", MUTED="#7488b0", SEL="#1c3566"),
    "Deep Ocean": _theme(BG="#07161c", PANEL="#0d222b", FIELD="#091a21", EDGE="#1f5a6b",
                         CYAN="#2ee6d6", MAGENTA="#5aa9ff", YELLOW="#ffe066", GREEN="#5ee6a0", RED="#ff6b6b",
                         TEXT="#d3f3f5", MUTED="#6f9aa5", SEL="#12404d"),
    "Amber Terminal": _theme(BG="#120c00", PANEL="#1c1300", FIELD="#150e00", EDGE="#5a3d00",
                             CYAN="#ffb000", MAGENTA="#ff7a00", YELLOW="#ffd24a", GREEN="#9ccc3c", RED="#ff4a3a",
                             TEXT="#ffd9a0", MUTED="#9c7a3c", SEL="#3d2700"),
    "Sunset": _theme(BG="#1a0f1f", PANEL="#261530", FIELD="#1f1126", EDGE="#5c2e6b",
                     CYAN="#ff9a5c", MAGENTA="#ff5c93", YELLOW="#ffd86b", GREEN="#7bd88f", RED="#ff4d4d",
                     TEXT="#ffe9dc", MUTED="#aa84a0", SEL="#4d1f4a"),
    "Forest": _theme(BG="#0e1510", PANEL="#15201a", FIELD="#101a13", EDGE="#2f5240",
                     CYAN="#7bd3a4", MAGENTA="#d7b56d", YELLOW="#f2d379", GREEN="#6fdc6f", RED="#e5605a",
                     TEXT="#dcefe2", MUTED="#7f9a8a", SEL="#23402f"),
    "Solarized Dark": _theme(BG="#002b36", PANEL="#073642", FIELD="#00252e", EDGE="#586e75",
                             CYAN="#2aa198", MAGENTA="#d33682", YELLOW="#b58900", GREEN="#859900", RED="#f2605c",
                             TEXT="#93a1a1", MUTED="#6f858c", SEL="#0b4a5a"),
    "Monokai": _theme(BG="#272822", PANEL="#2f302a", FIELD="#1e1f1c", EDGE="#49483e",
                      CYAN="#66d9ef", MAGENTA="#f92672", YELLOW="#e6db74", GREEN="#a6e22e", RED="#ff5555",
                      TEXT="#f8f8f2", MUTED="#939489", SEL="#49483e"),
    "Graphite": _theme(BG="#121212", PANEL="#1b1b1b", FIELD="#161616", EDGE="#3a3a3a",
                       CYAN="#e0e0e0", MAGENTA="#a8a8a8", YELLOW="#f5c542", GREEN="#6fcf97", RED="#eb5757",
                       TEXT="#e6e6e6", MUTED="#8a8a8a", SEL="#333333"),
    "High Contrast": _theme(BG="#000000", PANEL="#0a0a0a", FIELD="#000000", EDGE="#8a8a8a",
                            CYAN="#00e5ff", MAGENTA="#ffea00", YELLOW="#ffea00", GREEN="#00ff66", RED="#ff4040",
                            TEXT="#ffffff", MUTED="#b8b8b8", SEL="#0044cc"),
    "Paper (light)": _theme(light=True, BG="#f4f1ea", PANEL="#ffffff", FIELD="#ffffff", EDGE="#c9c2b0",
                            CYAN="#0b6e99", MAGENTA="#b0125f", YELLOW="#9a6b00", GREEN="#1b7f3b", RED="#c62828",
                            TEXT="#222222", MUTED="#6b6b6b", SEL="#cfe3f0"),
    "Snow (light)": _theme(light=True, BG="#eef3f8", PANEL="#ffffff", FIELD="#ffffff", EDGE="#b8c7d9",
                           CYAN="#0a66c2", MAGENTA="#8e24aa", YELLOW="#a85f00", GREEN="#2e7d32", RED="#d32f2f",
                           TEXT="#1c2b3a", MUTED="#66788a", SEL="#cfe0f5"),
}


DEFAULT_THEME = DEFAULT_SETTINGS["theme"]


_PAL_KEYS = ("BG", "PANEL", "FIELD", "EDGE", "CYAN", "MAGENTA", "YELLOW", "GREEN", "RED", "TEXT", "MUTED", "SEL")


def build_palette(name):
    """All the colours of one theme (the 12 it defines plus the ones worked out from them)."""
    t = THEMES.get(name) if isinstance(name, str) else None
    t = t or THEMES[DEFAULT_THEME]
    light = bool(t.get("light"))
    p = {k: t[k] for k in _PAL_KEYS}
    bg, panel, muted = p["BG"], p["PANEL"], p["MUTED"]
    deep = t.get("DEEP") or lerp(bg, "#ffffff" if light else "#000000", 0.5)
    head = t.get("HEAD") or lerp(panel, p["CYAN"], 0.10)
    head_hi = t.get("HEAD_HI") or lerp(panel, p["CYAN"], 0.20)
    # Readability guard: whatever colours a theme picks, text keeps a usable contrast on every surface it sits on
    # (4.5:1 for body text, 3.5:1 for coloured headings and status words).
    surfaces = [bg, panel, p["FIELD"], deep, head, head_hi]
    for key, need in (("TEXT", 4.5), ("CYAN", 4.5), ("MUTED", 4.5), ("MAGENTA", 3.5), ("YELLOW", 3.5),
                      ("GREEN", 3.5), ("RED", 3.5)):
        p[key] = legible(p[key], surfaces, need, light)
    muted = p["MUTED"]
    p["DEEP"] = deep                                                                     # log / detail boxes
    p["STATUS"] = t.get("STATUS") or lerp(bg, "#000000", 0.06 if light else 0.3)         # bottom status bar
    p["HEAD"] = head                                                                     # table headings
    p["HEAD_HI"] = head_hi
    p["TRACK"] = t.get("TRACK") or lerp(bg, muted, 0.18)                                 # empty part of a bar
    p["GRID2"] = t.get("GRID2") or lerp(bg, muted, 0.22)
    p["GRID3"] = t.get("GRID3") or lerp(bg, muted, 0.38)
    p["DIM"] = t.get("DIM") or lerp(bg, muted, 0.50)
    p["PARK"] = t.get("PARK") or lerp(p["YELLOW"], bg, 0.40)                             # paused download
    p["GLOW"] = "#000000" if light else "#ffffff"                                        # flashes on the header
    p["SEL_FG"] = on_color(p["SEL"])                                                     # text on a selected row
    p["ACC_FG"] = on_color(p["MAGENTA"])                                                 # text on the accent colour
    p["DARK_UI"] = not light
    return p


def set_palette(name):
    globals().update(build_palette(name))
    globals()["THEME_NAME"] = name if isinstance(name, str) and name in THEMES else DEFAULT_THEME


FONT_DEFAULTS = {"ui_font": "Consolas", "ui_size": 9, "text_font": "Consolas", "text_size": 9,
                 "title_font": "Consolas", "title_size": 20}


SIZE_LIMITS = {"ui_size": (8, 16), "text_size": (8, 18), "title_size": (16, 44)}


def clean_font_cfg(src):
    """The six font settings, with anything missing or silly replaced by a safe value."""
    src = src if isinstance(src, dict) else {}
    cfg = {}
    for k, d in FONT_DEFAULTS.items():
        v = src.get(k, d)
        if k.endswith("_size"):
            lo, hi = SIZE_LIMITS[k]
            try:
                v = int(float(v))
            except (TypeError, ValueError):
                v = d
            v = max(lo, min(hi, v))
        else:
            v = str(v).strip() or d
        cfg[k] = v
    return cfg


def build_fonts(cfg):
    uf, us = cfg["ui_font"], cfg["ui_size"]
    tf, ts = cfg["text_font"], cfg["text_size"]
    small, tiny, log = max(7, us - 1), max(7, us - 2), max(7, ts - 1)
    return {
        "FONT": (uf, us), "FONT_B": (uf, us, "bold"), "FONT_S": (uf, small),
        "FONT_XS": (uf, tiny), "FONT_XSB": (uf, tiny, "bold"),
        "FONT_BTN": (uf, small, "bold"), "FONT_BTN_BIG": (uf, us + 2, "bold"), "FONT_CARD": (uf, us + 3, "bold"),
        "FONT_MONO": (tf, ts), "FONT_LOG": (tf, log), "FONT_LOG_B": (tf, log, "bold"),
        "UI_SIZE": us, "BANNER_FONT": cfg["title_font"], "BANNER_SIZE": cfg["title_size"], "FONT_CFG": dict(cfg),
    }


def set_fonts(src):
    globals().update(build_fonts(clean_font_cfg(src)))


def validate_fonts(root):
    """A saved font that is not installed on this PC (settings copied from another computer) is swapped for a safe one."""
    try:
        fams = {f.lower(): f for f in tkfont.families(root)}
        fixed = tkfont.nametofont("TkFixedFont").actual("family")
    except tk.TclError:
        return
    cfg, changed = dict(FONT_CFG), False
    for k in ("ui_font", "text_font", "title_font"):
        want = cfg[k]
        if want.lower() in fams:
            if fams[want.lower()] != want:
                cfg[k], changed = fams[want.lower()], True
            continue
        for alt in ("Consolas", "Courier New", fixed):
            if alt.lower() in fams:
                cfg[k] = fams[alt.lower()]
                break
        changed = True
    if changed:
        set_fonts(cfg)


def font_scale():
    """Windows and dialogs grow with the interface font so bigger text still fits."""
    return max(1.0, UI_SIZE / 9.0)


def sized(win, w, h):
    k = font_scale()
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    return f"{min(int(w * k), sw - 40)}x{min(int(h * k), sh - 90)}"


def sized_min(win, w, h):
    k = font_scale()
    return min(int(w * k), win.winfo_screenwidth() - 40), min(int(h * k), win.winfo_screenheight() - 90)


def row_height(root, k, pad, floor):
    """Table row height that follows the interface font (and Windows display scaling)."""
    try:
        ppp = root.winfo_fpixels("1p")
    except tk.TclError:
        ppp = 4.0 / 3.0
    return max(floor, int(UI_SIZE * ppp * k) + pad)


# the saved look is read once, when the program starts (before any window or button is made)
_BOOT = upgrade_look(load_json(SETTINGS_FILE, {}))


set_palette(_BOOT.get("theme", DEFAULT_THEME))


set_fonts(_BOOT)


def dark_titlebar(win):
    """Dark Windows title bar (Windows 10 1809+ / 11). Silently ignored elsewhere."""
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        val = ctypes.c_int(1 if DARK_UI else 0)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def apply_theme(root):
    root.configure(bg=BG)
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    st.configure(".", background=BG, foreground=TEXT, fieldbackground=FIELD, font=FONT,
                 bordercolor=EDGE, lightcolor=BG, darkcolor=BG, troughcolor=BG,
                 focuscolor=BG, insertcolor=MAGENTA)
    st.configure("TFrame", background=BG)
    st.configure("TLabel", background=BG, foreground=TEXT)
    st.configure("TLabelframe", background=BG, bordercolor=EDGE, lightcolor=EDGE,
                 darkcolor=EDGE, relief="solid", borderwidth=1)
    st.configure("TLabelframe.Label", background=BG, foreground=MAGENTA, font=FONT_B)
    for w in ("TEntry", "TSpinbox"):
        st.configure(w, fieldbackground=FIELD, foreground=CYAN, bordercolor=EDGE, lightcolor=EDGE,
                     darkcolor=EDGE, insertcolor=MAGENTA, arrowcolor=CYAN, padding=4,
                     background=PANEL, selectbackground=SEL, selectforeground=SEL_FG)
        st.map(w, bordercolor=[("focus", CYAN)], lightcolor=[("focus", CYAN)],
               darkcolor=[("focus", CYAN)], arrowcolor=[("active", MAGENTA), ("disabled", MUTED)],
               foreground=[("disabled", MUTED)], fieldbackground=[("disabled", PANEL)])
    st.configure("TCombobox", fieldbackground=FIELD, background=PANEL, foreground=CYAN,
                 arrowcolor=CYAN, bordercolor=EDGE, lightcolor=EDGE, darkcolor=EDGE, padding=4,
                 selectbackground=SEL, selectforeground=SEL_FG)
    # state order matters: the first matching state wins, so "disabled" comes first
    st.map("TCombobox",
           fieldbackground=[("disabled", PANEL), ("readonly", FIELD)],
           foreground=[("disabled", MUTED), ("readonly", CYAN)],
           selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", CYAN)],
           bordercolor=[("focus", CYAN), ("active", CYAN)],
           arrowcolor=[("disabled", MUTED), ("active", MAGENTA)],
           background=[("active", PANEL)])
    st.configure("ComboboxPopdownFrame", background=EDGE, bordercolor=EDGE, lightcolor=EDGE, darkcolor=EDGE)
    st.configure("TCheckbutton", background=BG, foreground=TEXT, indicatorbackground=FIELD,
                 indicatorforeground=CYAN, upperbordercolor=EDGE, lowerbordercolor=EDGE)
    st.map("TCheckbutton", background=[("active", BG)], foreground=[("disabled", MUTED), ("active", CYAN)],
           indicatorbackground=[("selected", SEL)], indicatorforeground=[("selected", CYAN)])
    st.configure("Vertical.TScrollbar", background=EDGE, troughcolor=BG, bordercolor=BG,
                 arrowcolor=CYAN, lightcolor=EDGE, darkcolor=EDGE, gripcount=0)
    st.map("Vertical.TScrollbar", background=[("active", CYAN), ("pressed", MAGENTA)])
    st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                 rowheight=row_height(root, 1.3, 18, 38), borderwidth=0, bordercolor=EDGE, font=FONT)
    st.map("Treeview", background=[("selected", SEL)], foreground=[("selected", SEL_FG)])
    st.configure("Treeview.Heading", background=HEAD, foreground=CYAN, relief="flat",
                 font=FONT_B, padding=6, bordercolor=EDGE)
    st.map("Treeview.Heading", background=[("active", HEAD_HI)])
    # drop-down list of comboboxes
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", MAGENTA)
    root.option_add("*TCombobox*Listbox.selectForeground", ACC_FG)
    root.option_add("*TCombobox*Listbox.font", FONT)
    root.option_add("*TCombobox*Listbox.borderWidth", 0)
    root.option_add("*TCombobox*Listbox.highlightThickness", 0)
