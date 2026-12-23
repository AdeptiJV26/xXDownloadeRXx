"""Dialog window: manage."""
from copy import deepcopy

import tkinter as tk
from tkinter import messagebox
from tkinter import simpledialog
from tkinter import ttk

from dlp.ui import theme as T
from dlp.args import blocked_flags, BLOCKED_WHY, extract_code, standard_args
from dlp.constants import DEFAULT_PRESETS
from dlp.ui.theme import dark_titlebar, sized
from dlp.ui.widgets import Heading, NeonButton, style_listbox


class ManageDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.configure(bg=T.BG)
        self.title("Customize code - categories, codes and the Standard fallback")
        self.geometry(sized(self, 960, 560))
        self.minsize(800, 480)
        self.transient(app)
        self.grab_set()
        self.cat, self.idx = None, None

        self.columnconfigure(2, weight=1)
        self.rowconfigure(1, weight=1)
        for col, txt in enumerate(("CATEGORIES", "CODES", "CODE EDITOR")):
            Heading(self, txt).grid(row=0, column=col, sticky="w", padx=10, pady=(12, 4))

        self.lb_cat = tk.Listbox(self, exportselection=False, width=16)
        style_listbox(self.lb_cat)
        self.lb_cat.grid(row=1, column=0, sticky="ns", padx=(10, 4), pady=2)
        self.lb_cat.bind("<<ListboxSelect>>", self.on_cat)
        self.lb_code = tk.Listbox(self, exportselection=False, width=32)
        style_listbox(self.lb_code)
        self.lb_code.grid(row=1, column=1, sticky="ns", padx=4, pady=2)
        self.lb_code.bind("<<ListboxSelect>>", self.on_code)

        ed = ttk.Frame(self)
        ed.grid(row=1, column=2, sticky="nsew", padx=(8, 10), pady=2)
        ed.columnconfigure(0, weight=1)
        ed.rowconfigure(3, weight=1)
        ttk.Label(ed, text="Name (shown in the dropdown)").grid(row=0, column=0, sticky="w")
        self.var_name = tk.StringVar()
        ttk.Entry(ed, textvariable=self.var_name).grid(row=1, column=0, sticky="ew", pady=(2, 8))
        ttk.Label(ed, text="yt-dlp arguments (the 'code') - options only, no 'yt-dlp', no link").grid(
            row=2, column=0, sticky="w")
        self.txt = tk.Text(ed, height=8, wrap="word", font=T.FONT_MONO, bg=T.FIELD, fg=T.CYAN,
                           insertbackground=T.MAGENTA, selectbackground=T.MAGENTA, relief="flat",
                           highlightthickness=1, highlightbackground=T.EDGE, highlightcolor=T.CYAN,
                           padx=8, pady=6, undo=True, autoseparators=True)
        self.txt.grid(row=3, column=0, sticky="nsew", pady=(2, 0))
        self.txt.bind("<<Paste>>", lambda e: self.after_idle(self.tidy_paste), add="+")
        tk.Label(
            ed, bg=T.BG, fg=T.MUTED, font=T.FONT_S, wraplength=540, justify="left", anchor="w",
            text=("You can paste a whole AI answer: the program name, links and explanations are removed.\n"
                  "Examples:\n"
                  "MP3:  -f ba/b -x --audio-format mp3 --audio-quality 0\n"
                  "MP4:  -f bv*+ba/b -S vcodec:h264,res,acodec:m4a --merge-output-format mp4 --remux-video mp4\n\n"
                  "If YouTube breaks something, change a code here or add a new one - no restart needed. "
                  "Keep '--audio-format' / '--remux-video' so the output is only the file type you want.\n\n"
                  "Subtitles, thumbnail, metadata and chapters do not need to be typed here: tick them under 'Add' "
                  "on the main screen whenever you download.")
        ).grid(row=4, column=0, sticky="w", pady=(8, 0))
        self.std_var = tk.StringVar()
        tk.Label(ed, textvariable=self.std_var, bg=T.BG, fg=T.GREEN, font=T.FONT_S, wraplength=540, justify="left",
                 anchor="w").grid(row=5, column=0, sticky="w", pady=(8, 0))

        bl = tk.Frame(self, bg=T.BG)
        bl.grid(row=2, column=0, sticky="w", padx=10, pady=8)
        NeonButton(bl, "New category", self.new_cat).pack(side="left", padx=(0, 6))
        NeonButton(bl, "Delete", self.del_cat, color=T.RED).pack(side="left")
        bm = tk.Frame(self, bg=T.BG)
        bm.grid(row=2, column=1, sticky="w", padx=10, pady=8)
        NeonButton(bm, "New code", self.new_code).pack(side="left", padx=(0, 6))
        NeonButton(bm, "Delete code", self.del_code, color=T.RED).pack(side="left")
        br = tk.Frame(self, bg=T.BG)
        br.grid(row=2, column=2, sticky="e", padx=10, pady=8)
        NeonButton(br, "Save code", self.save_code, color=T.GREEN).pack(side="right")

        bot = tk.Frame(self, bg=T.BG)
        bot.grid(row=3, column=0, columnspan=3, sticky="ew", padx=10, pady=(4, 12))
        NeonButton(bot, "Reset everything to defaults", self.reset, color=T.YELLOW).pack(side="left")
        NeonButton(bot, "Close", self.close, color=T.MAGENTA).pack(side="right")

        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(50, lambda: dark_titlebar(self))
        self.refresh_cats(self.app.cat_var.get())

    # ----- refreshing -----
    def refresh_cats(self, select=None):
        self.lb_cat.delete(0, "end")
        cats = list(self.app.presets.keys())
        for c in cats:
            self.lb_cat.insert("end", c)
        if cats:
            sel = select if select in cats else cats[0]
            self.lb_cat.selection_set(cats.index(sel))
            self.cat = sel
        else:
            self.cat = None
        self.refresh_codes()

    def refresh_codes(self, select_idx=None):
        self.lb_code.delete(0, "end")
        codes = self.app.presets.get(self.cat, []) if self.cat else []
        for c in codes:
            self.lb_code.insert("end", c["name"])
        if codes and select_idx is not None and 0 <= select_idx < len(codes):
            self.lb_code.selection_set(select_idx)
            self.idx = select_idx
            self.var_name.set(codes[select_idx]["name"])
            self.txt.delete("1.0", "end")
            self.txt.insert("1.0", codes[select_idx]["args"])
            self._show_standard(codes[select_idx]["args"])
        else:
            self.new_code()

    # ----- events -----
    def on_cat(self, _e=None):
        sel = self.lb_cat.curselection()
        if sel:
            self.cat = self.lb_cat.get(sel[0])
            self.refresh_codes()

    def on_code(self, _e=None):
        sel = self.lb_code.curselection()
        if sel:
            self.refresh_codes(sel[0])

    def _show_standard(self, args):
        if args:
            self.std_var.set("STANDARD (used automatically if a download with this code fails):\n"
                             "$ yt-dlp " + standard_args(args))
        else:
            self.std_var.set("")

    def new_code(self):
        self.idx = None
        self.lb_code.selection_clear(0, "end")
        self.var_name.set("")
        self.txt.delete("1.0", "end")
        self.std_var.set("")

    def tidy_paste(self):
        """Strip everything that is not an option from what was just pasted. Ctrl+Z brings the original back."""
        raw = self.txt.get("1.0", "end-1c")
        args = extract_code(raw)
        if args and args != " ".join(raw.split()):
            self.txt.edit_separator()
            self.txt.delete("1.0", "end")
            self.txt.insert("1.0", args)
            self.txt.edit_separator()
            self.std_var.set("Cleaned up the pasted text - only the options were kept. Ctrl+Z to undo.")

    def save_code(self):
        if not self.cat:
            messagebox.showwarning("No category", "Create or select a category first.", parent=self)
            return
        name = self.var_name.get().strip()
        raw = " ".join(self.txt.get("1.0", "end").split())
        args = extract_code(self.txt.get("1.0", "end"))
        if args and args != raw:
            messagebox.showinfo("Cleaned up", "Removed 'yt-dlp', links, placeholders or other text that is not an option. "
                                "The code is now:\n\n" + args, parent=self)
        if not name or not args:
            messagebox.showwarning("Missing info", "Both a name and the arguments are required.", parent=self)
            return
        bad = blocked_flags(args)
        if bad:
            messagebox.showwarning("Option not allowed",
                                   "These yt-dlp options are blocked: " + ", ".join(bad) + "\n\n" + BLOCKED_WHY +
                                   "\n\nRemove them and save again.", parent=self)
            return
        codes = self.app.presets[self.cat]
        dup = [i for i, c in enumerate(codes) if c["name"].lower() == name.lower() and i != self.idx]
        if dup:
            messagebox.showwarning("Name exists", "Another code in this category already uses that name.", parent=self)
            return
        if self.idx is None:
            codes.append({"name": name, "args": args})
            self.idx = len(codes) - 1
        else:
            codes[self.idx] = {"name": name, "args": args}
        self.app.save_presets()
        self.refresh_codes(self.idx)          # shows the cleaned code

    def del_code(self):
        if not self.cat or self.idx is None:
            return
        name = self.app.presets[self.cat][self.idx]["name"]
        if messagebox.askyesno("Delete code", f"Delete '{name}'?", parent=self):
            del self.app.presets[self.cat][self.idx]
            self.app.save_presets()
            self.refresh_codes()

    def new_cat(self):
        name = simpledialog.askstring("New category", "Category name (e.g. WEBM, M4A, OPUS):", parent=self)
        if not name or not name.strip():
            return
        name = name.strip()
        if name in self.app.presets:
            messagebox.showinfo("Exists", "That category already exists.", parent=self)
            return
        self.app.presets[name] = []
        self.app.save_presets()
        self.refresh_cats(name)

    def del_cat(self):
        if not self.cat:
            return
        if messagebox.askyesno("Delete category", f"Delete category '{self.cat}' and all its codes?", parent=self):
            del self.app.presets[self.cat]
            self.app.save_presets()
            self.refresh_cats()

    def reset(self):
        if messagebox.askyesno("Reset", "Replace ALL categories and codes with the built-in defaults?", parent=self):
            self.app.presets = deepcopy(DEFAULT_PRESETS)
            self.app.save_presets()
            self.refresh_cats("MP3")

    def close(self):
        self.app.presets_changed()
        self.destroy()
