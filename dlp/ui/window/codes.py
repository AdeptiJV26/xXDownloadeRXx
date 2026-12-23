"""Download codes (presets), extras and the link box."""
import tkinter as tk
from tkinter import messagebox

from dlp.args import clean_args, extra_args, EXTRAS, is_audio_args, split_args, standard_args
from dlp.constants import ALLOW_LOCAL_LINKS, PRESETS_FILE
from dlp.sites import describe_sites, normalize_link
from dlp.util import save_json


class CodesMixin:
    """Download codes (presets), extras and the link box."""

    # ---------------- presets ----------------
    def save_presets(self):
        try:
            save_json(PRESETS_FILE, self.presets)
        except OSError as e:
            messagebox.showerror("Save failed", str(e))

    def presets_changed(self, initial=False):
        cats = list(self.presets.keys())
        self.cat_cb["values"] = cats
        want = self.cat_var.get() or self.settings.get("category")
        self.cat_var.set(want if want in cats else (cats[0] if cats else ""))
        self._fill_codes(initial)

    def _fill_codes(self, initial=False):
        codes = [c["name"] for c in self.presets.get(self.cat_var.get(), [])]
        self.code_cb["values"] = codes
        want = self.code_var.get() or (self.settings.get("code") if initial else "")
        self.code_var.set(want if want in codes else (codes[0] if codes else ""))
        self._show_args()

    def _find_code(self):
        for c in self.presets.get(self.cat_var.get(), []):
            if c["name"] == self.code_var.get():
                return c
        return None

    def _chosen_extras(self):
        return [k for k, v in self.extra_vars.items() if v.get()]

    def _show_args(self):
        c = self._find_code()
        if not c:
            self.args_var.set("(no code in this category - use 'Customize code')")
            return
        audio = is_audio_args(c["args"])
        for key, label, _a, video_only in EXTRAS:              # subtitles / chapters make no sense for audio
            self.extra_cbs[key].state(["disabled"] if (audio and video_only) else ["!disabled"])
        extra = extra_args(self._chosen_extras(), split_args(clean_args(c["args"])), audio)
        text = "$ yt-dlp " + c["args"] + ((" " + " ".join(extra)) if extra else "")
        if self.fallback_var.get():
            text += "\nStandard (used if the above fails): $ yt-dlp " + standard_args(c["args"])
        self.args_var.set(text)

    # ---------------- actions ----------------
    def _paste(self):
        try:
            txt = self.clipboard_get()
        except tk.TclError:
            return
        self.url_text.insert("end", txt.strip() + "\n")
        self._update_sites()

    def _update_sites(self):
        """Tell the person which sites their pasted links belong to (and show the hint while the box is empty)."""
        raw = self.url_text.get("1.0", "end")
        if raw.strip():
            self.url_hint.place_forget()
        else:
            self.url_hint.place(x=9, y=7)
        urls = [u for u in (normalize_link(t) for t in raw.split()) if u]
        if not urls:
            self.site_var.set("Paste links from YouTube, Facebook, Bilibili, LokLok, Instagram, TikTok, X and "
                              "more - press 'Supported sites' for the list.")
            return
        self.site_var.set("Detected: " + describe_sites(urls))

    # ---------------- start downloads ----------------
    def _read_links(self):
        """(code, [urls], skipped) from the input boxes - or (None, [], 0) after saying what is missing."""
        code = self._find_code()
        if not code:
            messagebox.showwarning("No code", "Pick a category and a code first.")
            return None, [], 0
        tokens = self.url_text.get("1.0", "end").split()
        fixed = [normalize_link(t) for t in tokens]
        urls = [u for u in fixed if u]
        if not urls:
            messagebox.showinfo("No links", "Paste at least one http(s) link first.")
            return None, [], 0
        return code, urls, len(tokens) - len(urls)

    def _local_links_changed(self):
        on = bool(self.local_var.get())
        if on and not messagebox.askyesno(
                "Allow local-network links?",
                "Links sent by a web page or the browser extension will be allowed to point at this PC or your "
                "local network (for example 192.168.x.x or localhost).\n\nA malicious page could use that to make "
                "yt-dlp read from devices on your network. Only turn this on if you download from a NAS or media "
                "server on purpose.\n\nAllow it?", parent=self):
            self.local_var.set(False)
            on = False
        self.settings["allow_local_links"] = on
        ALLOW_LOCAL_LINKS[0] = on
