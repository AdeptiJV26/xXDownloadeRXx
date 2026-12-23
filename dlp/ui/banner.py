"""The animated header banner."""
import math
import os
import random
import time

import tkinter as tk
from tkinter import font as tkfont

from dlp.ui import theme as T
from dlp.ui.glow import Sprites
from dlp.ui.theme import lerp


class Banner(tk.Canvas):
    """Animated header: glitching logo + an arc reactor. While something downloads its ten coils light up in a
    chase, the core glows and three electrons circle it on tilted 3D orbits: nearer ones look bigger and brighter,
    farther ones pass behind the core. The speed follows the total download speed
    and stops increasing at 500 Mbps. In Focus mode the whole header eases into gold. When nothing moves the
    reactor sits dark and the header redraws only ~20x a second. While moving it aims for a steady 60 frames a second."""

    MAX_MBPS = 500.0           # at or above this the atoms circle at their fastest
    SLOW_DEG, FAST_DEG = 45.0, 540.0   # degrees per second at the slowest / fastest
    SUB = "// NEURAL MEDIA RIPPER  ::  YT-DLP CORE  ::  LINK ESTABLISHED"
    SUB_FOCUS = "// FOCUS LOCK  ::  FULL BANDWIDTH ON ONE TRANSFER  ::  OTHERS ON HOLD"
    COILS = 10                 # coils around the reactor ring
    TILTS = (0.0, 60.0, 120.0)  # tilt of each atom orbit, in degrees
    ORBIT_PTS, TRAIL = 48, 9   # points on an orbit outline / balls per electron (the head and its fading tail)
    RATES = (1.0, 0.83, 1.19)  # each electron has its own pace, so they never move in lockstep
    FRAME = 1.0 / 60.0         # target time between frames while something moves
    CORE_RINGS = (0.30, 0.22, 0.14, 0.07)   # glowing core: radius of each layer as a share of the reach

    def __init__(self, master):
        # the header follows the logo font: a bigger logo gets a taller header
        try:
            lh = tkfont.Font(root=master, font=(T.BANNER_FONT, T.BANNER_SIZE, "bold")).metrics("linespace")
        except tk.TclError:
            lh = int(T.BANNER_SIZE * 1.6)
        self.ty = 7 + lh / 2.0             # centre of the logo
        self.sy = self.ty + lh / 2.0 + 10  # tag line
        self.ly = self.sy + 18             # underline
        height = int(self.ly + 4)
        super().__init__(master, height=height, bg=T.BG, highlightthickness=0)
        self.glitch = 0.0              # seconds of logo glitch still to run
        self._glitch_step = 0.0
        self._due = 0.0                # when the next frame should start
        self._fine_timer = False       # Windows: 1 ms timer while the reactor runs
        self._last = time.perf_counter()
        self.angle, self.omega, self.shown_mbps = 0.0, 0.0, 0.0
        self.prec = 0.0                  # slow turn of the whole atom
        self.phase = [k * 2.0944 for k in range(3)]     # where each electron is on its orbit
        self.squash = 0.34               # how flat the orbits look (breathes slowly while running)
        self.mbps = None                 # None = nothing downloading; set by the App
        self.focus_mode = False          # set by the App
        self.mix = 0.0                   # 0 = normal colours ... 1 = focus colours (eased)
        self.sub_a, self.sub_text = 1.0, self.SUB
        self.sweep_x, self.span, self._sweep_on = 0.0, 1000, False
        small = max(7, T.UI_SIZE - 1)
        self.shadow = self.create_text(26, self.ty + 2, text="WINDOWS-DLP", anchor="w", fill=T.MAGENTA,
                                       font=(T.BANNER_FONT, T.BANNER_SIZE, "bold"))
        self.title = self.create_text(24, self.ty, text="WINDOWS-DLP", anchor="w", fill=T.CYAN,
                                      font=(T.BANNER_FONT, T.BANNER_SIZE, "bold"))
        self.sub = self.create_text(26, self.sy, anchor="w", fill=T.MUTED, font=(T.BANNER_FONT, small), text=self.SUB)
        self.R = max(18.0, self.ly / 2.0 - 4.0)      # reach of the atom orbits; the reactor is drawn inside it
        self.cx, self.cy = 960, self.ly / 2.0
        self.tag = self.create_text(900, self.cy - 12, text="[ MK-I ]", anchor="e", fill=T.YELLOW,
                                    font=(T.BANNER_FONT, T.UI_SIZE + 2, "bold"))
        self.rate = self.create_text(900, self.cy + 12, text="IDLE", anchor="e", fill=T.MUTED,
                                     font=(T.BANNER_FONT, small))
        self.line = self.create_line(0, self.ly, 10, self.ly, fill=T.EDGE, width=2)
        # a short comet of light that runs along the underline while something downloads
        self.sweeps = [self.create_line(0, self.ly, 0, self.ly, fill=T.BG, width=2, state="hidden") for _ in range(10)]
        # the arc reactor, back to front: atom orbits, housing ring, coils, inner ring, glowing core, electrons
        self.orbits = [self.create_polygon(*([0, 0] * 3), smooth=True, fill="", outline=T.EDGE, width=1)
                       for _ in self.TILTS]
        self.housing = self.create_oval(0, 0, 1, 1, outline=T.EDGE, width=2)
        self.coils = [self.create_arc(0, 0, 1, 1, start=0, extent=24, style="arc", outline=T.EDGE, width=4)
                      for _ in range(self.COILS)]
        self.inner = self.create_oval(0, 0, 1, 1, outline=T.EDGE, width=1)
        self.core = [self.create_oval(0, 0, 1, 1, fill=T.BG, outline="") for _ in self.CORE_RINGS]
        self.sprites = Sprites(self)
        self.electrons = [[self.create_image(0, 0, state="hidden") for _ in range(self.TRAIL)] for _ in self.TILTS]
        self._behind = [False] * (len(self.TILTS) * self.TRAIL)   # which balls are currently drawn behind the core
        self._paint = {}                 # last colour given to each item, to skip useless redraws
        self._idle_key = None            # what the dark reactor was last drawn with (None = redraw it)
        self._layout()
        self.bind("<Configure>", self._resize)
        self.bind("<Destroy>", lambda e: self._set_fine_timer(False), add="+")
        self._loop()

    def _resize(self, e):
        self.span = e.width
        self.coords(self.line, 0, self.ly, e.width, self.ly)
        self.cx = e.width - self.R - 12
        self._layout()

    def _layout(self):
        """Place everything that never moves: housing, coils, inner ring, core and the two labels."""
        R, cx, cy = self.R, self.cx, self.cy

        def circle(item, r):
            self.coords(item, cx - r, cy - r, cx + r, cy + r)

        step = 360.0 / self.COILS
        circle(self.housing, 0.72 * R)
        for i, coil in enumerate(self.coils):
            circle(coil, 0.62 * R)
            self.itemconfig(coil, start=i * step + 5, extent=step - 10, width=max(3, int(R * 0.14)))
        circle(self.inner, 0.36 * R)
        for item, share in zip(self.core, self.CORE_RINGS):
            circle(item, share * R)
        self.coords(self.tag, cx - R - 12, cy - 12)
        self.coords(self.rate, cx - R - 12, cy + 12)
        self._idle_key = None                                  # the dark reactor has to be drawn again

    def _orbit_point(self, tilt, t):
        """Point on an atom orbit (a flat ellipse tilted by `tilt` degrees) at the angle t, in radians."""
        th = math.radians(tilt + self.prec)
        ex, ey = self.R * math.cos(t), self.R * self.squash * math.sin(t)
        return (self.cx + ex * math.cos(th) - ey * math.sin(th),
                self.cy + ex * math.sin(th) + ey * math.cos(th))

    def _set(self, item, option, value):
        """itemconfig only when the value changed: fewer redraws, steadier frames."""
        if self._paint.get((item, option)) != value:
            self._paint[(item, option)] = value
            self.itemconfig(item, **{option: value})

    def _set_fine_timer(self, on):
        """Windows times 'after' in ~15 ms steps, which makes frames uneven. Ask for 1 ms only while animating."""
        if on == self._fine_timer or os.name != "nt":
            return
        try:
            import ctypes
            (ctypes.windll.winmm.timeBeginPeriod if on else ctypes.windll.winmm.timeEndPeriod)(1)
            self._fine_timer = on
        except (OSError, AttributeError):
            pass

    def _electrons(self, dt, spark):
        """Move the three electrons. Depth (towards / away from the viewer) sets size, brightness and layering."""
        presence = min(1.0, self.omega / 40.0)                  # fade in on start, fade out as it winds down
        scale = self.R / 33.0
        for k, (tilt, trail) in enumerate(zip(self.TILTS, self.electrons)):
            self.phase[k] = (self.phase[k] - math.radians(self.omega * self.RATES[k] * dt)) % (2 * math.pi)
            gap = 0.075 + 0.05 * min(1.0, self.omega / self.FAST_DEG)      # the tail stretches with speed
            for j, ball in enumerate(trail):
                t = self.phase[k] + j * gap                      # behind the head (they run towards smaller t)
                x, y = self._orbit_point(tilt, t)
                depth = math.sin(t)                              # +1 nearest, -1 farthest
                near = 0.5 + 0.5 * depth
                age = 1.0 - j / self.TRAIL
                radius = (3.1 if j == 0 else 2.3 * age) * scale * (0.72 + 0.4 * near)
                halo = (5.0 if j == 0 else 2.0 * age + 0.5) * scale
                level = presence * (0.5 + 0.5 * near) * (1.0 if j == 0 else 0.75 * age ** 1.4)
                image, ix, iy = self.sprites.place(x, y, spark, max(0.75, radius), max(1.0, halo), level)
                self.coords(ball, ix, iy)
                self._set(ball, "image", str(image))
                self._set(ball, "state", "normal")
                n = k * self.TRAIL + j
                behind = depth < -0.15
                if behind != self._behind[n]:                    # pass behind the core, then come back in front
                    self._behind[n] = behind
                    if behind:
                        self.tag_lower(ball, self.core[0])
                    else:
                        self.tag_raise(ball)

    def _reactor(self, live, now, dt, ratio, mix):
        """Draw the arc reactor: dark and still while idle; while downloading the coils chase round, the core
        glows with the speed (ratio 0..1) and the three atoms circle it. `mix` blends the colours towards Focus gold."""
        accent = lerp(T.CYAN, T.YELLOW, mix)                   # the reactor's light
        spark = lerp(T.MAGENTA, T.GLOW, 0.75 * mix)            # the circling electrons
        if not live:
            key = (round(mix, 3), self.cx)
            if key == self._idle_key:                          # already drawn dark: nothing to do
                return
            self._idle_key = key
            self.prec, self.squash = 0.0, 0.34
            self._paint.clear()
            heat = 0.12
            for coil in self.coils:
                self.itemconfig(coil, outline=lerp(T.EDGE, T.BG, 0.25))
            self.itemconfig(self.housing, outline=T.EDGE)
            self.itemconfig(self.inner, outline=lerp(T.EDGE, accent, 0.2))
            for trail in self.electrons:
                for dot in trail:
                    self.itemconfig(dot, state="hidden")
            orbit_col = lerp(T.BG, T.EDGE, 0.55)
        else:
            self._idle_key = None
            self.prec = (self.prec + dt * self.omega * 0.08) % 360.0
            self.squash = 0.34 + 0.06 * math.sin(math.radians(self.prec) * 3.0)
            heat = min(1.0, 0.72 + 0.2 * ratio + 0.08 * math.sin(now * 9.0))
            n = self.COILS
            head = (self.angle / (360.0 / n)) % n              # the coil at the front of the chase
            for i, coil in enumerate(self.coils):
                d = (i - head) % n
                glow = (1.0 - d / n) ** 1.6                    # fades away behind the front
                if d > n - 1:                                  # the next coil warms up instead of snapping on
                    rise = d - (n - 1)
                    glow += (1.0 - glow) * rise * rise * (3.0 - 2.0 * rise)
                self._set(coil, "outline", lerp(T.EDGE, accent, glow * (0.45 + 0.55 * heat)))
            self._set(self.housing, "outline", lerp(T.EDGE, accent, 0.25 * heat))
            self._set(self.inner, "outline", lerp(T.EDGE, accent, 0.4 + 0.5 * heat))
            orbit_col = lerp(T.EDGE, accent, 0.5)
            self._electrons(dt, spark)
        for tilt, orbit in zip(self.TILTS, self.orbits):
            pts = [c for p in range(self.ORBIT_PTS)
                   for c in self._orbit_point(tilt, 6.2832 * p / self.ORBIT_PTS)]
            self.coords(orbit, *pts)
            self._set(orbit, "outline", orbit_col)
        last = len(self.core) - 1
        for k, item in enumerate(self.core):                   # core: brighter and whiter towards the middle
            col = lerp(T.BG, accent, min(1.0, heat * (0.3 + 0.23 * k)))
            self._set(item, "fill", lerp(col, T.GLOW, 0.55 * heat) if k == last else col)

    def _loop(self):
        try:
            now = time.perf_counter()
            dt = max(0.001, min(0.1, now - self._last))   # real elapsed time -> same smooth speed on any PC
            self._last = now
            if self.mbps is None:                       # nothing downloading -> ease to a stop
                target, self.shown_mbps = 0.0, 0.0
            else:
                self.shown_mbps += (self.mbps - self.shown_mbps) * (1 - math.exp(-dt * 5.0))
                ratio = min(self.shown_mbps / self.MAX_MBPS, 1.0)
                target = self.SLOW_DEG + (self.FAST_DEG - self.SLOW_DEG) * ratio
            self.omega += (target - self.omega) * (1 - math.exp(-dt * 3.0))
            if self.mbps is None and self.omega < 1.0:
                self.omega = 0.0
            self.angle = (self.angle - self.omega * dt) % 360      # clockwise
            live = self.omega > 0.0

            # colours ease between normal and focus
            goal = 1.0 if self.focus_mode else 0.0
            moving_mix = abs(goal - self.mix) > 0.003
            self.mix = goal if not moving_mix else self.mix + (goal - self.mix) * (1 - math.exp(-dt * 6.0))
            self._reactor(live, now, dt, min(self.shown_mbps / self.MAX_MBPS, 1.0), self.mix)

            # light comet along the underline
            if live:
                self.sweep_x = (self.sweep_x + dt * (130.0 + self.omega * 0.9)) % (self.span + 200)
                hx, ns = self.sweep_x - 30, len(self.sweeps)
                comet = lerp(T.CYAN, T.YELLOW, self.mix)
                for i, s in enumerate(self.sweeps):
                    x1 = hx - i * 13
                    self.coords(s, x1 - 13, self.ly, x1, self.ly)
                    self.itemconfig(s, state="normal", fill=lerp(T.EDGE, comet, (1 - i / ns) ** 2))
                self._sweep_on = True
            elif self._sweep_on:
                for s in self.sweeps:
                    self.itemconfig(s, state="hidden")
                self._sweep_on = False

            # right-hand labels
            pulse = 0.5 + 0.5 * math.sin(now * 4.0)
            self.itemconfig(self.tag, text="[ FOCUS ]" if self.mix > 0.5 else "[ MK-I ]",
                            fill=lerp(T.YELLOW, T.GLOW, 0.5 * pulse * self.mix))
            if self.mbps is None:
                self.itemconfig(self.rate, text="IDLE", fill=lerp(T.MUTED, T.YELLOW, 0.6 * self.mix))
            else:
                m = self.shown_mbps
                self.itemconfig(self.rate, fill=lerp(T.CYAN, T.YELLOW, self.mix),
                                text=(f"{m:.0f} Mbps" if m >= 10 else f"{m:.1f} Mbps"))

            # the tag line fades out, changes, and fades back in
            want = self.SUB_FOCUS if self.focus_mode else self.SUB
            if self.sub_text != want:
                self.sub_a -= dt * 7.0
                if self.sub_a <= 0.0:
                    self.sub_a, self.sub_text = 0.0, want
                    self.itemconfig(self.sub, text=want)
            elif self.sub_a < 1.0:
                self.sub_a = min(1.0, self.sub_a + dt * 7.0)
            self.itemconfig(self.sub, fill=lerp(T.BG, lerp(T.MUTED, T.YELLOW, 0.7 * self.mix), self.sub_a))

            # logo glitch (about once every three seconds)
            if self.glitch > 0:
                self.glitch -= dt
                self._glitch_step -= dt
                if self._glitch_step <= 0:              # same jumpy pace whatever the frame rate
                    self._glitch_step = 0.016
                    self.coords(self.shadow, 26 + random.choice((-6, -3, 3, 6)),
                                self.ty + 2 + random.choice((-2, 0, 2)))
                    self.itemconfig(self.shadow, fill=random.choice((T.MAGENTA, T.YELLOW, T.CYAN)))
            else:
                self.coords(self.shadow, 26, self.ty + 2)
                self.itemconfig(self.shadow, fill=lerp(T.MAGENTA, T.YELLOW, 0.5 * self.mix))
                if random.random() < 0.35 * dt:
                    self.glitch = 0.11
            busy = (live or self.glitch > 0 or moving_mix or self.sub_a < 1.0 or self.sub_text != want
                    or self.mix > 0.0)
            self._set_fine_timer(live)
            if busy:                                    # pace by the clock, so drawing time does not slow frames
                done = time.perf_counter()
                self._due = max(done, min(self._due + self.FRAME, now + self.FRAME))
                delay = max(1, int(round((self._due - done) * 1000)))
            else:
                delay = 50                              # idle = ~20 fps, almost no CPU
            self.after(delay, self._loop)
        except tk.TclError:
            pass
