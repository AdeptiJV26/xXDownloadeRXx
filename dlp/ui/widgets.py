"""Custom themed widgets: combobox, neon buttons and the 'all for one' button."""
import math
import random
import time

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from dlp.ui import theme as T
from dlp.ui.theme import lerp, on_color


class Heading(tk.Frame):
    """A section heading: an accent mark (a numbered badge, or a slim bar), the title in bold, and an optional
    quieter hint after it - instead of one long line of "// 01  TITLE - hint" text."""

    def __init__(self, master, text, hint="", num=None, color=None, bg=None):
        bg, color = bg or T.BG, color or T.MAGENTA
        super().__init__(master, bg=bg)
        if num:
            tk.Label(self, text=num, font=T.FONT_XSB, fg=on_color(color), bg=color, padx=6).pack(side="left", padx=(0, 8))
        else:
            tk.Frame(self, bg=color, width=3).pack(side="left", fill="y", padx=(0, 8), pady=1)
        tk.Label(self, text=text, font=T.FONT_B, fg=color, bg=bg).pack(side="left")
        if hint:
            tk.Label(self, text=hint, font=T.FONT_S, fg=T.MUTED, bg=bg).pack(side="left", padx=(12, 0))


def section(master, text, hint="", num=None, color=None):
    """A framed section whose label is a Heading."""
    frame = ttk.LabelFrame(master)
    frame.configure(labelwidget=Heading(frame, text, hint, num, color))
    return frame


# (ThemedCombobox sets the list colours directly on each drop-down, because the option database alone can be missed
# when Tk builds it - that was the white-text-on-white-list bug.)
class ThemedCombobox(ttk.Combobox):
    """A combobox whose drop-down list ALWAYS wears the theme colours.
    Tk builds the list lazily as a separate window and does not reliably pick up the theme from the option database,
    which could leave it with its default white background under light-coloured text. Here the list is created up
    front and given its colours explicitly, again every time it is about to open."""

    def __init__(self, master=None, **kw):
        super().__init__(master, **kw)
        self.after_idle(self._theme_popdown)
        for seq in ("<Button-1>", "<Key-Down>", "<Alt-Down>", "<F4>"):
            self.bind(seq, lambda _e: self._theme_popdown(), add="+")

    def _theme_popdown(self):
        try:
            listbox = str(self.tk.call("ttk::combobox::PopdownWindow", str(self))) + ".f.l"
            self.tk.call(listbox, "configure", "-background", T.FIELD, "-foreground", T.TEXT,
                         "-selectbackground", T.MAGENTA, "-selectforeground", T.ACC_FG,
                         "-borderwidth", 0, "-highlightthickness", 0, "-font", T.FONT)
        except tk.TclError:
            pass


class NeonButton(tk.Label):
    """Flat neon button. Hover and press ease with real elapsed time (the same feel on any PC);
    set_active(True) makes it breathe - used by the Focus toggle."""

    def __init__(self, master, text, command, color=T.CYAN, big=False, base=T.PANEL):
        super().__init__(master, text=text.upper(), font=T.FONT_BTN_BIG if big else T.FONT_BTN,
                         fg=color, bg=base, padx=22 if big else 14, pady=10 if big else 6,
                         cursor="hand2", bd=0, highlightthickness=1,
                         highlightbackground=color, highlightcolor=color)
        self.command, self.color, self.base = command, color, base
        self.t = self.goal = 0.0          # 0 = resting, 1 = fully hovered
        self.active = False
        self.selected = False             # True = stays filled (a chosen tab)
        self._job = None
        self._last = 0.0
        self.bind("<Enter>", lambda e: self._go(1.0))
        self.bind("<Leave>", lambda e: self._go(0.0))
        self.bind("<ButtonPress-1>", lambda e: self._go(0.55))
        self.bind("<ButtonRelease-1>", self._release)

    def set_text(self, text):
        self.config(text=text.upper())

    def set_active(self, on):
        self.active = bool(on)
        self._wake()

    def _go(self, goal):
        self.goal = goal
        self._wake()

    def _wake(self):
        if self._job is None:
            self._last = time.perf_counter()
            self._step()

    def _step(self):
        try:
            now = time.perf_counter()
            dt = max(0.001, min(0.1, now - self._last))
            self._last = now
            self.t += (self.goal - self.t) * (1.0 - math.exp(-dt / 0.055))
            if abs(self.goal - self.t) < 0.01:
                self.t = self.goal
            level = max(self.t, 0.85) if self.selected else self.t
            if self.active:                                   # slow "breathing" glow
                level = max(level, 0.16 + 0.22 * (0.5 + 0.5 * math.sin(now * 3.4)))
            edge = lerp(self.color, T.GLOW, 0.5 * level)
            self.config(bg=lerp(self.base, self.color, level), fg=lerp(self.color, T.BG, level),
                        highlightbackground=edge, highlightcolor=edge)
            if self.t != self.goal or self.active:
                self._job = self.after(15, self._step)
            else:
                self._job = None
        except tk.TclError:
            self._job = None

    def _release(self, e):
        inside = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
        self._go(1.0 if inside else 0.0)
        if inside and self.command:
            self.command()


class AllForOneButton(tk.Canvas):
    """The Plus Ultra button: a dark core with a flowing violet > magenta > crimson gradient, a pulsing halo and,
    while Plus Ultra is ON, crackling energy arcs (All For One style). Animates only while it is on screen."""

    STOPS = ("#1a0033", "#5b21b6", "#a21caf", "#e11d48", "#a21caf", "#5b21b6")
    HOT = "#ffd0f0"
    M = 12                                   # room around the button for the halo and the arcs

    def __init__(self, master, text, command, texts=()):
        self.fnt = tkfont.Font(font=T.FONT_BTN_BIG)
        wide = max([self.fnt.measure(t.upper()) for t in (tuple(texts) + (text,))])
        self.bw, self.bh = wide + 44, max(self.fnt.metrics("linespace") + 16, 34)
        super().__init__(master, width=self.bw + 2 * self.M, height=self.bh + 2 * self.M, bg=T.BG,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.text, self.command, self.on = text.upper(), command, False
        self.k, self.goal, self.hover = 0.0, 0.0, False
        self.bolts, self.burst, self._job, self._last = [], 0.0, None, 0.0
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Map>", self._on_map)
        self.bind("<Unmap>", lambda e: self._stop())
        self.bind("<Destroy>", lambda e: self._stop())

    def set_text(self, text):
        self.text = text.upper()

    def set_active(self, on):
        self.on = bool(on)

    def _hover(self, v):
        self.hover = v

    def _release(self, e):
        if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height() and self.command:
            self.command()

    def _on_map(self, e=None):
        self.burst = time.perf_counter() + 0.7          # a flare when the button replaces Focus
        self.k = 1.3
        if self._job is None:
            self._last = time.perf_counter()
            self._tick()

    def _stop(self):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    @classmethod
    def grad(cls, t):
        n = len(cls.STOPS)
        f = (t % 1.0) * n
        i = int(f)
        return lerp(cls.STOPS[i % n], cls.STOPS[(i + 1) % n], f - i)

    def _spawn_bolt(self, now):
        M, w, h = self.M, self.bw, self.bh
        side = random.randrange(4)
        if side == 0:   x, y, dx, dy = M + random.random() * w, M, 0, -1
        elif side == 1: x, y, dx, dy = M + random.random() * w, M + h, 0, 1
        elif side == 2: x, y, dx, dy = M, M + random.random() * h, -1, 0
        else:           x, y, dx, dy = M + w, M + random.random() * h, 1, 0
        pts = [x, y]
        for _ in range(random.randint(3, 4)):
            x += dx * random.randint(3, 6) + random.randint(-4, 4) * (1 if dx == 0 else 0)
            y += dy * random.randint(3, 6) + random.randint(-4, 4) * (1 if dy == 0 else 0)
            pts += [min(max(x, 1), self.bw + 2 * M - 1), min(max(y, 1), self.bh + 2 * M - 1)]
        self.bolts.append((pts, now + random.uniform(0.05, 0.16), random.random()))

    def _tick(self):
        try:
            now = time.perf_counter()
            dt = max(0.001, min(0.1, now - self._last))
            self._last = now
            bursting = now < self.burst
            self.goal = 1.0 if self.on else (0.5 if self.hover else 0.25)
            self.k += (self.goal - self.k) * (1.0 - math.exp(-dt / 0.14))
            self._draw(now, bursting)
            self._job = self.after(33, self._tick)
        except tk.TclError:
            self._job = None

    def _draw(self, now, bursting):
        M, w, h, k = self.M, self.bw, self.bh, self.k
        self.delete("all")
        speed = 0.35 + 0.9 * min(k, 1.2)
        phase = now * speed * 0.35
        # halo: rings fading outwards, colour drifts through the gradient
        halo = self.grad(phase * 0.6 + 0.35)
        g = max(0.0, min(1.0, 0.12 + 0.62 * k + 0.10 * math.sin(now * 5.0)))
        for i in range(M, 0, -1):
            a = g * 0.8 * (1.0 - i / (M + 1.0)) ** 2
            self.create_rectangle(M - i, M - i, M + w + i, M + h + i, outline=lerp(T.BG, halo, a), width=1)
        # body: horizontal gradient that flows sideways
        step = 4
        for x in range(0, w, step):
            c = self.grad(x / float(w) * 0.9 - phase)
            body = lerp(self.STOPS[0], c, 0.30 + 0.55 * min(k, 1.0))
            self.create_rectangle(M + x, M, M + min(x + step, w), M + h, fill=body, outline="")
            rim = lerp(c, self.HOT, 0.15 + 0.3 * min(k, 1.0))
            self.create_rectangle(M + x, M, M + min(x + step, w), M + 2, fill=rim, outline="")
            self.create_rectangle(M + x, M + h - 2, M + min(x + step, w), M + h, fill=rim, outline="")
        self.create_rectangle(M, M, M + 2, M + h, fill=lerp(self.grad(-phase), self.HOT, 0.25), outline="")
        self.create_rectangle(M + w - 2, M, M + w, M + h,
                              fill=lerp(self.grad(0.9 - phase), self.HOT, 0.25), outline="")
        # energy arcs (while ON, and in the flare when the button first appears)
        if (self.on or bursting) and random.random() < (0.9 if bursting else 0.35):
            self._spawn_bolt(now)
        self.bolts = [b for b in self.bolts if b[1] > now][-8:]
        for pts, _, hue in self.bolts:
            self.create_line(*pts, fill=lerp(T.BG, self.grad(hue), 0.55), width=3)
            self.create_line(*pts, fill=self.HOT, width=1)
        # text with a soft violet glow under it
        cx, cy = M + w // 2, M + h // 2
        glow = lerp(T.BG, self.grad(phase + 0.3), 0.35 + 0.4 * min(k, 1.0))
        for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            self.create_text(cx + ox, cy + oy, text=self.text, font=self.fnt, fill=glow)
        self.create_text(cx, cy, text=self.text, font=self.fnt, fill="#ffffff")


def style_listbox(lb):
    lb.configure(bg=T.FIELD, fg=T.TEXT, selectbackground=T.MAGENTA, selectforeground=T.ACC_FG,
                 font=T.FONT, relief="flat", bd=0, highlightthickness=1,
                 highlightbackground=T.EDGE, highlightcolor=T.CYAN, activestyle="none")
