"""Charts for the Dashboard tab, drawn with plain canvas calls (create_rectangle / create_text / create_line /
create_oval / create_arc).

Nothing here imports tkinter or reads the theme: everything comes in through a Ctx (palette, fonts and a function
that measures text). That keeps the drawing testable - the tests draw onto a recording canvas - and lets the
Dashboard hand in whatever theme is active.

Colour rules
  * every website keeps ONE colour in every chart (stacked bars, ring, ranking bars, legend);
  * 'Other sites' and 'Unknown' are always the neutral grey, so they never look like a real site;
  * the heat map uses its own cold-to-hot ramp, never the site colours.
"""
import math

from dlp import dashdata as D
from dlp.util import fmt_size

# ---- distinct colours that stay readable on dark / light themes (first ones match the app's accent colours)
SERIES_DARK = ("#00f0ff", "#ff2bd6", "#fcee0a", "#39ff14", "#ff8a3d", "#8f7bff",
               "#ff3860", "#2ee6a8", "#4da3ff", "#e8b4ff", "#c6ff4d", "#ffa8c5")
SERIES_LIGHT = ("#007c8a", "#b0128f", "#9a8600", "#1b8f0a", "#c25a00", "#5a45d6",
                "#c4143a", "#0a8a64", "#1f6fd1", "#8a4fc0", "#5d8f00", "#c4457a")


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def mix(c1, c2, t):
    """Colour between c1 and c2 (t = 0 gives c1, 1 gives c2)."""
    a, b = _rgb(c1), _rgb(c2)
    t = max(0.0, min(1.0, t))
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Ctx:
    """What the charts need to know about the look of the app."""

    def __init__(self, pal, fonts, measure, line_h=14):
        self.pal, self.fonts, self.measure, self.line_h = pal, fonts, measure, line_h


def default_pal(light=False):
    """A complete palette for tests and previews (the Dashboard builds the real one from the active theme)."""
    if light:
        base = dict(bg="#f4f7fb", panel="#ffffff", field="#ffffff", edge="#b9c6d6", text="#17202e", muted="#5b6b82",
                    cyan="#007c8a", magenta="#b0128f", yellow="#9a8600", green="#1b8f0a", red="#c4143a")
    else:
        base = dict(bg="#0a0a14", panel="#10101e", field="#0d0d1a", edge="#1f3d4d", text="#d6f6ff", muted="#8a98b8",
                    cyan="#00f0ff", magenta="#ff2bd6", yellow="#fcee0a", green="#39ff14", red="#ff3860")
    base["grid"] = mix(base["panel"], base["muted"], 0.22)
    base["track"] = mix(base["panel"], base["muted"], 0.16)
    base["hover"] = mix(base["panel"], base["cyan"], 0.14)
    base["other"] = mix(base["muted"], base["panel"], 0.25)
    base["series"] = SERIES_LIGHT if light else SERIES_DARK
    return base


def default_ctx(light=False):
    fonts = {"s": ("Consolas", 9), "xs": ("Consolas", 8), "b": ("Consolas", 10, "bold"), "big": ("Consolas", 16, "bold")}
    return Ctx(default_pal(light), fonts, lambda text, font: int(len(text) * font[1] * 0.78), 14)


# ---------------------------------------------------------------- helpers
def assign_colors(ctx, sites):
    """{site name: colour}. Keeps each site's long-term colour index when it is free, and gives a site whose index
    is already taken (or beyond the palette) the first unused colour, so two sites on screen never look alike."""
    series = ctx.pal["series"]
    out, used = {}, set()
    for s in sites:
        i = s["color"]
        if i < 0:
            out[s["name"]] = ctx.pal["other"]
        elif i < len(series) and i not in used:
            out[s["name"]] = series[i]
            used.add(i)
    for s in sites:
        if s["name"] in out:
            continue
        free = next((i for i in range(len(series)) if i not in used), None)
        if free is None:
            out[s["name"]] = ctx.pal["other"]
        else:
            out[s["name"]] = series[free]
            used.add(free)
    return out


def fit(ctx, text, font, maxw):
    """text shortened with an ellipsis so it is at most maxw pixels wide."""
    if maxw <= 0:
        return ""
    if ctx.measure(text, font) <= maxw:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if ctx.measure(text[:mid] + "\u2026", font) <= maxw:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "\u2026" if lo else ""


def fit_font(ctx, text, font, maxw, smallest=8):
    """The font (same family and style, smaller size) in which text fits into maxw pixels. Falls back to the smallest."""
    size = font[1]
    while size > smallest and ctx.measure(text, (font[0], size) + tuple(font[2:])) > maxw:
        size -= 1
    return (font[0], size) + tuple(font[2:])


def fmt_value(by_bytes, v):
    return fmt_size(v) if by_bytes else f"{int(v):,}"


def _text(cv, x, y, text, ctx, font="s", fill=None, anchor="nw", tags=()):
    return cv.create_text(x, y, text=text, font=ctx.fonts[font] if isinstance(font, str) else font,
                          fill=fill or ctx.pal["text"], anchor=anchor, tags=tags)


# ---------------------------------------------------------------- animation helpers
def clamp01(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def lerp(a, b, t):
    return a + (b - a) * t


def ease_out(t):
    """Fast start, soft landing (cubic) - used for things that grow into place."""
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out(t):
    """Slow-fast-slow - used when one picture turns into another."""
    t = clamp01(t)
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def stagger(prog, i, n, spread=0.5):
    """Eased progress of item i of n when the whole animation is at prog (0..1). The items start one after another
    (the last one starts when prog = spread) and every item is at 1.0 when prog reaches 1."""
    if n <= 1 or spread <= 0:
        return ease_out(prog)
    return ease_out((prog - spread * i / (n - 1)) / (1.0 - spread))


def structure_key(dash):
    """Two dashboards with the same key show the same bars, sites and axes, only the numbers may differ: that is
    when one can be animated smoothly into the other. Anything else grows in from nothing."""
    return (dash["mode"], dash["grain"], dash["metric"], dash["start"], dash["end"],
            tuple(s["name"] for s in dash["sites"]))


def same_structure(a, b):
    return a is not None and b is not None and structure_key(a) == structure_key(b)


def same_numbers(a, b):
    """True when nothing visible changed (no animation is needed)."""
    return (a["total"] == b["total"] and a["heat"] == b["heat"] and
            [(p["value"], tuple(p["seg"])) for p in a["periods"]] == [(p["value"], tuple(p["seg"])) for p in b["periods"]])


def draw_empty(cv, w, h, ctx, title, sub=""):
    cv.delete("all")
    _text(cv, w / 2, h / 2 - (ctx.line_h * 0.6 if sub else 0), title, ctx, "b", ctx.pal["muted"], "center")
    if sub:
        _text(cv, w / 2, h / 2 + ctx.line_h * 0.9, fit(ctx, sub, ctx.fonts["xs"], w - 24), ctx, "xs",
              ctx.pal["muted"], "center")


# ---------------------------------------------------------------- 1. stacked bars over time
def draw_timeline(cv, w, h, ctx, dash, colors, prog=1.0, prev=None, layers="all"):
    """One bar per period, stacked by website. Returns the geometry the hover needs.

    prog    0..1 animation progress (1 = finished picture)
    prev    the dashboard that was shown before: when it has the same structure the bars glide from its values to
            the new ones, otherwise they grow up from the axis one after another
    layers  'all' draws everything; 'dyn' only redraws the bars (the grid and labels stay as they are), which is what
            makes an animation cheap enough to run smoothly"""
    pal = ctx.pal
    by_bytes = dash["by_bytes"]
    periods = dash["periods"]
    n = max(1, len(periods))
    top_v, ticks = D.nice_scale(dash["vmax"], by_bytes)
    labels = [D.fmt_axis(v, by_bytes) for v in ticks]
    left = max(ctx.measure(t, ctx.fonts["xs"]) for t in labels) + 14
    right, top = 12, 10
    two_rows = dash["grain"] in ("hour", "day")
    bottom = ctx.line_h * (2 if two_rows else 1) + 12
    pw, ph = max(20, w - left - right), max(20, h - top - bottom)
    base = top + ph
    slot = pw / n
    gap = 0.0 if slot < 4 else max(1.0, min(slot * 0.22, 8.0))
    layout = {"plot": (left, top, left + pw, base), "slot": slot, "n": len(periods), "top_v": top_v}

    if layers == "all":
        cv.delete("all")
        for v, text in zip(ticks, labels):                           # grid + y labels
            y = base - ph * v / top_v
            cv.create_line(left, y, left + pw, y, fill=pal["grid"] if v else pal["edge"], tags=("static",))
            _text(cv, left - 6, y, text, ctx, "xs", pal["muted"], "e", tags=("static",))
        step = max(1, int(math.ceil((max(ctx.measure(p["label"], ctx.fonts["xs"]) for p in periods) + 8) / slot)))
        markers, prev_marker = [], None
        for i, p in enumerate(periods):                              # x labels (thinned out to fit)
            cx = left + (i + 0.5) * slot
            if i % step == 0:
                _text(cv, cx, base + 5, p["label"], ctx, "xs", pal["muted"] if not p["future"] else pal["grid"], "n",
                      tags=("static",))
            if two_rows:
                t = p["start"]
                marker = f"{t:%a %d %b}" if dash["grain"] == "hour" else f"{t:%b %Y}"
                key = (t.date() if dash["grain"] == "hour" else (t.year, t.month))
                starts_new = (t.hour == 0 if dash["grain"] == "hour" else t.day == 1)
                if key != prev_marker and (i == 0 or starts_new):
                    half = ctx.measure(marker, ctx.fonts["xs"]) / 2
                    markers.append((min(max(cx, left + half), left + pw - half), half, marker))
                    prev_marker = key
        right_edge = None
        for tx, half, marker in reversed(markers):                   # walk back from the newest: keep what does not collide
            if right_edge is not None and tx + half > right_edge - 8:
                continue
            _text(cv, tx, base + 5 + ctx.line_h, marker, ctx, "xs", pal["text"], "n", tags=("static",))
            right_edge = tx - half
    else:
        cv.delete("dyn")

    tween = prev is not None and same_structure(prev, dash)
    e_all = ease_in_out(prog)
    for i, p in enumerate(periods):                                  # bars
        x0 = left + i * slot + gap / 2
        x1 = max(left + (i + 1) * slot - gap / 2, x0 + 1)
        if p["future"]:
            cv.create_rectangle(x0, base - 1, x1, base, fill=pal["grid"], outline="", tags=("dyn",))
            continue
        if tween:
            old = prev["periods"][i]["seg"]
            vals = [(name, lerp(ov, v, e_all)) for (name, v), (_n, ov) in zip(p["seg"], old)]
        else:
            e = stagger(prog, i, n, 0.45)
            vals = [(name, v * e) for name, v in p["seg"]]
        total = sum(v for _n, v in vals)
        if total <= 1e-9:
            cv.create_rectangle(x0, base - 1, x1, base, fill=pal["grid"], outline="", tags=("dyn",))
            continue
        total_h = ph * total / top_v
        if prog >= 1.0:
            total_h = max(2.0, total_h)                              # a tiny value stays visible once settled
        cum, y_bottom = 0.0, base
        for name, v in vals:
            if v <= 0:
                continue
            cum += v
            y_top = base - total_h * cum / total
            if y_bottom - y_top >= 0.5:
                cv.create_rectangle(x0, y_top, x1, y_bottom, fill=colors.get(name, pal["other"]), outline="",
                                    tags=("dyn",))
            y_bottom = y_top
    return layout


def hover_box(layout, idx):
    """(x0, y0, x1, y1) of the highlighted column, or None."""
    if idx is None or not layout or not (0 <= idx < layout["n"]):
        return None
    l, t, r, b = layout["plot"]
    s = layout["slot"]
    return (l + idx * s, t, l + (idx + 1) * s, b)


def timeline_hover(cv, ctx, layout, idx):
    """Highlight one column (tag 'hover', put behind the bars)."""
    cv.delete("hover")
    box = hover_box(layout, idx)
    if box:
        cv.create_rectangle(*box, fill=ctx.pal["hover"], outline="", tags=("hover",))
        cv.tag_lower("hover")


def timeline_tip(dash, idx):
    """Text for the hover line: 'Tue 24 Nov 2026 - 1.2 GB - YouTube 800 MB, X 400 MB'."""
    if idx is None or not (0 <= idx < len(dash["periods"])):
        return ""
    p = dash["periods"][idx]
    by_bytes = dash["by_bytes"]
    if p["future"]:
        return f"{p['title']} - not yet"
    if p["value"] <= 0:
        return f"{p['title']} - nothing downloaded"
    parts = [f"{n} {fmt_value(by_bytes, v)}" for n, v in sorted(p["seg"], key=lambda kv: -kv[1]) if v > 0]
    unit = "" if by_bytes else " downloads"
    return f"{p['title']} - {fmt_value(by_bytes, p['value'])}{unit} - " + ", ".join(parts[:4]) + \
           (f", +{len(parts) - 4} more" if len(parts) > 4 else "")


# ---------------------------------------------------------------- 2. ring + legend
def draw_donut(cv, w, h, ctx, dash, colors, prog=1.0, prev=None):
    """The ring sweeps round clockwise when it first appears; when only the numbers change the slices slide
    into their new sizes and the total counts to its new value."""
    cv.delete("all")
    pal = ctx.pal
    sites = [s for s in dash["sites"] if s["value"] > 0]
    by_bytes = dash["by_bytes"]
    total = dash["total"]
    pad = 10
    side_by_side = w >= 300
    # beside the legend the ring may use the full height; stacked above it, it leaves room for the legend rows
    d = min(h - 2 * pad, w * 0.46) if side_by_side else min(w - 2 * pad, (h - 2 * pad) * 0.55)
    d = max(48, d)
    cx = pad + d / 2 if side_by_side else w / 2
    cy = h / 2 if side_by_side else pad + d / 2
    ring = max(10, d * 0.17)
    box = (cx - d / 2 + ring / 2, cy - d / 2 + ring / 2, cx + d / 2 - ring / 2, cy + d / 2 - ring / 2)

    tween = prev is not None and same_structure(prev, dash)
    if tween:
        e = ease_in_out(prog)
        old = {s["name"]: s["share"] for s in prev["sites"]}
        shares = {s["name"]: lerp(old.get(s["name"], 0.0), s["share"], e) for s in sites}
        shown_total = lerp(prev["total"], total, e)
    else:
        e = ease_out(prog)
        shares = {s["name"]: s["share"] * e for s in sites}                  # the whole ring is drawn up to e of a turn
        shown_total = total * e

    if not sites:
        cv.create_oval(*box, outline=pal["track"], width=ring)
    else:
        cv.create_oval(*box, outline=pal["track"], width=ring)               # the empty track behind the growing ring
        arcs = [(s["name"], 360.0 * shares[s["name"]]) for s in sites if shares[s["name"]] > 0]
        if len(arcs) == 1 and arcs[0][1] >= 359.5:
            cv.create_oval(*box, outline=colors.get(arcs[0][0], pal["other"]), width=ring)
        else:
            angle = 90.0                                                      # 12 o'clock, going clockwise
            for name, sweep in arcs:
                if sweep >= 0.4:
                    cv.create_arc(*box, start=angle, extent=-min(sweep, 359.9), style="arc", width=ring,
                                  outline=colors.get(name, pal["other"]))
                angle -= sweep
    big = fmt_value(by_bytes, shown_total)
    big_font = fit_font(ctx, fmt_value(by_bytes, total), ctx.fonts["big"], d - 2 * ring - 8)   # sized by the final number
    _text(cv, cx, cy - ctx.line_h * 0.35, big, ctx, big_font, pal["text"], "center")
    _text(cv, cx, cy + ctx.line_h * 1.1, "total" if by_bytes else "downloads", ctx, "xs", pal["muted"], "center")

    # legend
    lx = pad + d + 18 if side_by_side else pad
    ly = pad + 2 if side_by_side else pad + d + 10
    lw = w - lx - pad
    row = ctx.line_h + 7
    fit_rows = max(1, int((h - ly - pad) // row))
    shown = sites if len(sites) <= fit_rows else sites[:max(1, fit_rows - 1)]      # at least one row, even when tiny
    hidden = len(sites) - len(shown)
    if side_by_side:                                                  # centre the legend beside the ring
        ly = max(pad, cy - (len(shown) + (1 if hidden else 0)) * row / 2)
    for i, s in enumerate(shown):
        chip = max(8, ctx.line_h - 4)
        cv.create_rectangle(lx, ly + 2, lx + chip, ly + 2 + chip, fill=colors.get(s["name"], pal["other"]), outline="")
        right = f"{s['share'] * 100:.0f}%" if s["share"] >= 0.0095 else "<1%"
        _text(cv, lx + lw, ly + 2, right, ctx, "xs", pal["muted"], "ne")
        name = fit(ctx, s["name"], ctx.fonts["s"], lw - chip - ctx.measure(right, ctx.fonts["xs"]) - 16)
        _text(cv, lx + chip + 7, ly, name, ctx, "s", pal["text"], "nw")
        ly += row
    if hidden:
        _text(cv, lx, ly, f"+ {hidden} more", ctx, "xs", pal["muted"], "nw")
    return {"center": (cx, cy), "diameter": d}


# ---------------------------------------------------------------- 3. ranking bars
def draw_ranking(cv, w, h, ctx, dash, colors, prog=1.0, prev=None):
    """The bars slide out from the left one after another; on a live update they stretch to their new length."""
    cv.delete("all")
    pal = ctx.pal
    by_bytes = dash["by_bytes"]
    sites = [s for s in dash["sites"] if s["value"] > 0]
    if not sites:
        return {"rows": 0}
    pad = 10
    row_h = max(ctx.line_h + 8, min(34, (h - 2 * pad) / max(1, len(sites))))
    fit_rows = max(1, int((h - 2 * pad) // row_h))
    shown = sites if len(sites) <= fit_rows else sites[:max(1, fit_rows - 1)]      # at least one row, even when tiny
    hidden = len(sites) - len(shown)
    detail = [f"{fmt_size(s['bytes'])}  \u00b7  {s['count']} dl" if by_bytes else
              f"{s['count']} dl  \u00b7  {fmt_size(s['bytes'])}" for s in shown]
    dw = max(ctx.measure(t, ctx.fonts["xs"]) for t in detail) if detail else 0
    name_w = min(max(ctx.measure(f"{i + 1}. {s['name']}", ctx.fonts["s"]) for i, s in enumerate(shown)),
                 max(60, (w - 2 * pad) * 0.34))
    bx0 = pad + name_w + 10
    bx1 = w - pad - dw - 12

    tween = prev is not None and same_structure(prev, dash)
    values = [s["value"] for s in shown]
    if tween:
        e = ease_in_out(prog)
        old = {s["name"]: s["value"] for s in prev["sites"]}
        values = [lerp(old.get(s["name"], 0), s["value"], e) for s in shown]
        vmax = lerp(max([old.get(s["name"], 0) for s in shown] + [1]), max(s["value"] for s in shown), e) or 1
    else:
        vmax = max(s["value"] for s in shown) or 1
    y = pad
    for i, s in enumerate(shown):
        cy = y + row_h / 2
        _text(cv, pad, cy, fit(ctx, f"{i + 1}. {s['name']}", ctx.fonts["s"], name_w), ctx, "s", pal["text"], "w")
        bh = max(8, min(16, row_h - 8))
        cv.create_rectangle(bx0, cy - bh / 2, max(bx0 + 2, bx1), cy + bh / 2, fill=pal["track"], outline="")
        grow = 1.0 if tween else stagger(prog, i, len(shown), 0.5)
        bw = (bx1 - bx0) * values[i] / vmax * grow
        if bw < 3.0 and values[i] > 0 and prog >= 1.0:
            bw = 3.0                                                  # a tiny value stays visible once settled
        if bw > 0.5:
            cv.create_rectangle(bx0, cy - bh / 2, bx0 + bw, cy + bh / 2, fill=colors.get(s["name"], pal["other"]),
                                outline="")
        _text(cv, w - pad, cy, detail[i], ctx, "xs", pal["muted"], "e")
        y += row_h
    if hidden:
        _text(cv, pad, y + 2, f"+ {hidden} more", ctx, "xs", pal["muted"], "nw")
    return {"rows": len(shown)}


# ---------------------------------------------------------------- 4. weekday x hour heat map
def heat_color(ctx, t):
    """Cold-to-hot ramp: faint -> accent -> accent 2."""
    p = ctx.pal
    t = max(0.0, min(1.0, t)) ** 0.65                      # lifts the small values so they stay visible
    return mix(mix(p["track"], p["cyan"], 0.25), p["cyan"], t * 2) if t < 0.5 else mix(p["cyan"], p["magenta"], (t - 0.5) * 2)


def draw_heatmap(cv, w, h, ctx, dash, prog=1.0, prev=None):
    """The squares light up from left to right; on a live update each one fades to its new shade."""
    cv.delete("all")
    pal = ctx.pal
    heat, hmax = dash["heat"], dash["heat_max"]
    lab_w = max(ctx.measure(d, ctx.fonts["xs"]) for d in D.WEEKDAYS) + 8
    pad, top = 10, 8
    foot = ctx.line_h + 14 + 6
    x0, y0 = pad + lab_w, top
    cw = max(4.0, (w - x0 - pad) / 24.0)
    ch = max(8.0, (h - y0 - foot) / 7.0)
    tween = prev is not None and same_structure(prev, dash)
    if tween:
        e = ease_in_out(prog)
        old, omax = prev["heat"], prev["heat_max"]
    for r in range(7):
        _text(cv, x0 - 6, y0 + (r + 0.5) * ch, D.WEEKDAYS[r], ctx, "xs", pal["muted"], "e")
        for c in range(24):
            v = heat[r][c]
            if tween:
                shade = lerp(old[r][c] / omax if omax else 0.0, v / hmax if hmax else 0.0, e)
                col = heat_color(ctx, shade) if shade > 0.004 else pal["track"]
            elif hmax and v > 0:
                col = mix(pal["track"], heat_color(ctx, v / hmax), stagger(prog, c, 24, 0.5))
            else:
                col = pal["track"]
            cv.create_rectangle(x0 + c * cw + 1, y0 + r * ch + 1, x0 + (c + 1) * cw - 1, y0 + (r + 1) * ch - 1,
                                fill=col, outline="")
    lab_step = 3 if cw >= ctx.measure("00", ctx.fonts["xs"]) + 4 else 6
    for c in range(0, 24, lab_step):
        _text(cv, x0 + (c + 0.5) * cw, y0 + 7 * ch + 3, f"{c:02d}", ctx, "xs", pal["muted"], "n")
    # legend: less ... more
    sw, n = 14, 6
    gx = w - pad - n * sw - ctx.measure("more", ctx.fonts["xs"]) - 6
    gy = y0 + 7 * ch + 4 + ctx.line_h
    if gx > x0 + 60:
        _text(cv, gx - 6, gy + 5, "less", ctx, "xs", pal["muted"], "e")
        for i in range(n):
            cv.create_rectangle(gx + i * sw, gy, gx + (i + 1) * sw - 2, gy + 10, fill=heat_color(ctx, i / (n - 1)),
                                outline="")
        _text(cv, gx + n * sw + 2, gy + 5, "more", ctx, "xs", pal["muted"], "w")
    return {"x0": x0, "y0": y0, "cw": cw, "ch": ch}


def heat_cell(layout, x, y):
    """(weekday, hour) under the pointer, or None."""
    if not layout or "cw" not in layout:
        return None
    c = int((x - layout["x0"]) // layout["cw"])
    r = int((y - layout["y0"]) // layout["ch"])
    return (r, c) if 0 <= r < 7 and 0 <= c < 24 else None


def heat_tip(dash, cell):
    if not cell:
        return ""
    r, c = cell
    v = dash["heat"][r][c]
    what = fmt_size(v) if dash["by_bytes"] else f"{v} downloads"
    day = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")[r]
    return f"{day}s {c:02d}:00 - {c + 1:02d}:00   {what if v else 'nothing'}"
