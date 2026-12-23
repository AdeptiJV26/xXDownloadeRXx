"""Dashboard maths - no windows, no drawing, so every number can be tested.

Input is a snapshot of the usage history ([(hour start, bucket)], see UsageLog.snapshot) plus the choices made on
the Dashboard tab: time range, grouping, metric (data size or number of downloads), how many sites to show.
Output is one plain dict (build_dashboard) that the charts draw from.

Terms
  range    the time window, e.g. "Last 7 days"; 'offset' steps the window back in time (0 = now)
  grain    what one bar is: hour / day / week / month
  metric   "Data size" (bytes) or "Downloads" (number of finished downloads)
"""
import calendar
import math
from datetime import date, datetime, timedelta

RANGE_MODES = ("Last 24 hours", "Last 7 days", "Last 30 days", "Last 90 days", "This month", "This year",
               "All time", "Custom")
GRAINS = ("Auto", "Hour", "Day", "Week", "Month")
METRICS = ("Data size", "Downloads")
OTHER = "Other sites"                 # every site outside the top N, added together
UNKNOWN = "Unknown (older data)"      # downloads recorded before per-site counting existed
MAX_BARS = 366
MAX_CUSTOM_DAYS = 366 * 5
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

_ORDER = ("hour", "day", "week", "month")


# ---------------------------------------------------------------- dates
def hour_floor(t):
    return t.replace(minute=0, second=0, microsecond=0)


def day_floor(t):
    return t.replace(hour=0, minute=0, second=0, microsecond=0)


def month_floor(t):
    return day_floor(t).replace(day=1)


def add_months(t, n):
    """t moved by n whole months (the day is clamped, e.g. 31 Jan + 1 month = 28/29 Feb)."""
    m = t.month - 1 + n
    y, m = t.year + m // 12, m % 12 + 1
    return t.replace(year=y, month=m, day=min(t.day, calendar.monthrange(y, m)[1]))


def parse_date(text):
    """'2026-11-24' (also 2026/11/24 and 24.11.2026) -> date. Raises ValueError with a message fit for the screen."""
    s = str(text or "").strip().replace("/", "-").replace(".", "-")
    for fmt in ("%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"'{text}' is not a date. Use year-month-day, for example 2026-11-24.")


def _as_day(d):
    if isinstance(d, datetime):
        return day_floor(d)
    if isinstance(d, date):
        return datetime(d.year, d.month, d.day)
    return day_floor(datetime.combine(parse_date(d), datetime.min.time()))


def resolve_range(mode, now, offset=0, custom=None, earliest=None):
    """(start, end) of the window: start is included, end is not. Both fall on an hour (usually on midnight).
    offset = how many whole windows back from the current one (rolling windows move by their own length;
    'This month' / 'This year' go to the previous month / year). 'All time' and 'Custom' ignore it."""
    now_h = hour_floor(now)
    today = day_floor(now)
    k = max(0, int(offset or 0))
    if mode == "Last 24 hours":
        end = now_h + timedelta(hours=1) - timedelta(hours=24 * k)
        return end - timedelta(hours=24), end
    for label, days in (("Last 7 days", 7), ("Last 30 days", 30), ("Last 90 days", 90)):
        if mode == label:
            end = today + timedelta(days=1) - timedelta(days=days * k)
            return end - timedelta(days=days), end
    if mode == "This month":
        start = add_months(month_floor(now), -k)
        return start, add_months(start, 1)
    if mode == "This year":
        start = datetime(now.year - k, 1, 1)
        return start, datetime(now.year - k + 1, 1, 1)
    if mode == "All time":
        first = day_floor(earliest) if earliest else today - timedelta(days=29)
        return first, today + timedelta(days=1)
    if mode == "Custom":
        a, b = custom if custom else (today - timedelta(days=29), today)
        a, b = _as_day(a), _as_day(b)
        if b < a:
            a, b = b, a
        if (b - a).days + 1 > MAX_CUSTOM_DAYS:
            raise ValueError("That range is longer than 5 years. Pick a shorter one.")
        return a, b + timedelta(days=1)
    return resolve_range("Last 30 days", now, offset, custom, earliest)


def previous_range(mode, start, end, now):
    """The window to compare with (same length / same elapsed part of the previous month or year), or None."""
    if mode == "All time":
        return None
    now_h = hour_floor(now)
    if mode == "This month":
        ps = add_months(start, -1)
        eff = min(end, now_h + timedelta(hours=1))
        return ps, min(ps + (eff - start), start)
    if mode == "This year":
        ps = start.replace(year=start.year - 1)
        eff = min(end, now_h + timedelta(hours=1))
        try:
            pe = ps + (eff - start)
        except OverflowError:
            return None
        return ps, min(pe, start)
    length = end - start
    return start - length, start


# ---------------------------------------------------------------- grain / periods
def floor_period(t, grain):
    if grain == "hour":
        return hour_floor(t)
    if grain == "day":
        return day_floor(t)
    if grain == "week":
        return day_floor(t) - timedelta(days=t.weekday())
    return month_floor(t)


def next_period(t, grain):
    if grain == "hour":
        return t + timedelta(hours=1)
    if grain == "day":
        return t + timedelta(days=1)
    if grain == "week":
        return t + timedelta(days=7)
    return add_months(t, 1)


def make_periods(start, end, grain):
    out, t = [], floor_period(start, grain)
    while t < end:
        out.append(t)
        t = next_period(t, grain)
    return out


def pick_grain(start, end, requested="Auto"):
    """(grain, changed): the bar size to use. 'changed' is True when the requested size would have made more than
    MAX_BARS bars and a coarser one was used instead."""
    days = (end - start).total_seconds() / 86400.0
    req = str(requested or "Auto").lower()
    if req not in _ORDER:
        if days <= 2.01:
            return "hour", False
        if days <= 100:
            return "day", False
        if days <= 200:
            return "week", False
        return "month", False
    g, changed = req, False
    while len(make_periods(start, end, g)) > MAX_BARS and g != "month":
        g, changed = _ORDER[_ORDER.index(g) + 1], True
    return g, changed


def period_label(t, grain):
    if grain == "hour":
        return f"{t:%H}"
    if grain == "day":
        return f"{t.day}"
    if grain == "week":
        return f"{t.day} {t:%b}"
    return f"{t:%b %y}"


def period_title(t, grain):
    """Long form for tooltips."""
    if grain == "hour":
        return f"{t:%a %d %b %Y}, {t:%H}:00 - {(t + timedelta(hours=1)):%H}:00"
    if grain == "day":
        return f"{t:%A %d %B %Y}"
    if grain == "week":
        e = t + timedelta(days=6)
        return f"Week of {t:%d %b} - {e:%d %b %Y}"
    return f"{t:%B %Y}"


def window_label(start, end, grain="day"):
    last = end - timedelta(seconds=1)
    if (end - start) <= timedelta(hours=48):
        return f"{start:%a %d %b %H:%M} - {end:%a %d %b %H:%M}"
    if start.year == last.year:
        return f"{start:%d %b} - {last:%d %b %Y}"
    return f"{start:%d %b %Y} - {last:%d %b %Y}"


# ---------------------------------------------------------------- per-site counting
def site_counts(bucket):
    """{site: finished downloads} for one hour. Hours saved before per-site counting existed are attributed to
    the only site that moved data, or to UNKNOWN when that is not clear."""
    c = dict(bucket.get("c") or {})
    rest = int(bucket.get("n") or 0) - sum(c.values())
    if rest > 0:
        sites = list((bucket.get("s") or {}).keys())
        if not c and len(sites) == 1:
            c[sites[0]] = rest
        else:
            c[UNKNOWN] = c.get(UNKNOWN, 0) + rest
    return c


def site_rank(snapshot):
    """{site: colour index} - the biggest site over the WHOLE history is 0, the next 1 ... Using the whole history
    (not the visible range) keeps every site's colour the same when the range changes."""
    tot = {}
    for _t, b in snapshot:
        for s, n in (b.get("s") or {}).items():
            tot[s] = tot.get(s, 0) + n
        for s in site_counts(b):
            tot.setdefault(s, 0)                  # a site that only has counts still gets a colour
    ordered = sorted((s for s in tot if s not in (UNKNOWN, OTHER)), key=lambda s: (-tot[s], s.lower()))
    return {s: i for i, s in enumerate(ordered)}


# ---------------------------------------------------------------- scales and text
def _unit_index(v):
    """0 = B, 1 = KB, 2 = MB, 3 = GB, 4 = TB: the biggest unit that v reaches (exact, no float logarithms)."""
    i = 0
    while i < 4 and v >= 1024.0 ** (i + 1):
        i += 1
    return i


def nice_scale(vmax, is_bytes, target=4):
    """(top, [tick values]) - a round top for the axis and evenly spaced ticks from 0."""
    if vmax <= 0:
        vmax = 1024 * 1024 if is_bytes else 4
    unit = 1024.0 ** _unit_index(vmax) if is_bytes else 1.0
    x = vmax / unit
    raw = x / target
    if not is_bytes and raw < 1:
        step = 1.0
    else:
        mag = 10 ** math.floor(math.log10(raw))
        step = next(m * mag for m in (1, 2, 2.5, 5, 10) if raw <= m * mag + 1e-12)
        if not is_bytes:
            step = max(1.0, step)
    n = max(1, int(math.ceil(x / step - 1e-9)))
    top = n * step * unit
    return top, [i * step * unit for i in range(n + 1)]


def fmt_axis(v, is_bytes):
    """Compact axis label, the unit chosen per tick: 0, 250 MB, 1 GB, 1.5 GB / 0, 5, 10."""
    if not is_bytes:
        return f"{int(round(v))}"
    if v <= 0:
        return "0"
    unit_i = _unit_index(v)
    unit = 1024.0 ** unit_i
    x = v / unit
    txt = f"{x:.0f}" if abs(x - round(x)) < 0.05 else f"{x:.1f}"
    return f"{txt} {('B', 'KB', 'MB', 'GB', 'TB')[unit_i]}"


def pct_change(cur, prev):
    """+12.5 / -40.0, or None when there is nothing to compare with."""
    if prev is None or prev <= 0:
        return None
    return (cur - prev) * 100.0 / prev


# ---------------------------------------------------------------- the dashboard
def _in_range(snapshot, start, end):
    return [(t, b) for t, b in snapshot if start <= t < end]


def _totals(items):
    tot = {"bytes": 0, "count": 0, "skipped": 0, "days": set()}
    for t, b in items:
        tot["bytes"] += b["b"]
        tot["count"] += b["n"]
        tot["skipped"] += int(b.get("k") or 0)
        if b["b"] > 0:
            tot["days"].add(t.date())
    return tot


def build_dashboard(snapshot, mode="Last 30 days", grain="Auto", metric="Data size", top_n=6, now=None, offset=0,
                    custom=None, compare=True, rank=None):
    """Everything the Dashboard tab draws, for one set of choices. Raises ValueError for an unusable custom range."""
    now = now or datetime.now()
    now_h = hour_floor(now)
    by_bytes = metric != "Downloads"
    top_n = max(1, min(12, int(top_n or 6)))
    earliest = snapshot[0][0] if snapshot else None
    start, end = resolve_range(mode, now, offset, custom, earliest)
    g, changed = pick_grain(start, end, grain)
    items = _in_range(snapshot, start, end)
    rank = rank if rank is not None else site_rank(snapshot)

    # --- per-site totals for the range, then who is in the top N
    site_b, site_c = {}, {}
    for _t, b in items:
        for s, n in (b.get("s") or {}).items():
            site_b[s] = site_b.get(s, 0) + n
        for s, n in site_counts(b).items():
            site_c[s] = site_c.get(s, 0) + n
    val = site_b if by_bytes else site_c
    names = [s for s in set(site_b) | set(site_c) if s != UNKNOWN]
    names.sort(key=lambda s: (-val.get(s, 0), s.lower()))
    names = [s for s in names if val.get(s, 0) > 0]          # a site with nothing to show is left out
    shown = names[:top_n]
    folded = names[top_n:]
    total_val = sum(val.values()) or 0
    has_unknown = val.get(UNKNOWN, 0) > 0 and not by_bytes
    other_val = sum(val.get(s, 0) for s in folded)

    def info(name, color=None):
        return {"name": name, "bytes": site_b.get(name, 0), "count": site_c.get(name, 0),
                "value": val.get(name, 0), "share": (val.get(name, 0) / total_val) if total_val else 0.0,
                "color": rank.get(name, -1) if color is None else color}

    sites = [info(s) for s in shown]
    if has_unknown:
        sites.append(info(UNKNOWN, -1))
    if folded:
        sites.append({"name": OTHER, "bytes": sum(site_b.get(s, 0) for s in folded),
                      "count": sum(site_c.get(s, 0) for s in folded), "value": other_val,
                      "share": (other_val / total_val) if total_val else 0.0, "color": -1,
                      "members": len(folded)})
    order = [s["name"] for s in sites]
    shown_set = set(shown)

    # --- periods
    starts = make_periods(start, end, g)
    index = {t: i for i, t in enumerate(starts)}
    periods = [{"start": t, "label": period_label(t, g), "title": period_title(t, g), "value": 0, "bytes": 0,
                "count": 0, "seg": {n: 0 for n in order}, "future": t > now_h} for t in starts]
    heat_v = [[0] * 24 for _ in range(7)]
    peak_hour, peak_hour_bytes = None, 0
    peak_speed, peak_speed_at = 0, None
    for t, b in items:
        i = index.get(floor_period(t, g))
        if i is None:
            continue
        p = periods[i]
        p["bytes"] += b["b"]
        p["count"] += b["n"]
        per_site = (b.get("s") or {}) if by_bytes else site_counts(b)
        for s, n in per_site.items():
            key = s if s in shown_set else (UNKNOWN if (s == UNKNOWN and has_unknown) else OTHER)
            if key in p["seg"]:
                p["seg"][key] += n
        hv = b["b"] if by_bytes else b["n"]
        p["value"] += hv
        heat_v[t.weekday()][t.hour] += hv
        if b["b"] > peak_hour_bytes:
            peak_hour_bytes, peak_hour = b["b"], t
        if b["pk"] > peak_speed:
            peak_speed, peak_speed_at = b["pk"], t
    for p in periods:
        p["seg"] = [(n, p["seg"][n]) for n in order]
    vmax = max((p["value"] for p in periods), default=0)

    # --- KPIs
    tot = _totals(items)
    elapsed_days = max(1, int(math.ceil((min(end, now_h + timedelta(hours=1)) - start).total_seconds() / 86400.0)))
    active = len(tot["days"])
    best_day = None
    if items:
        per_day = {}
        for t, b in items:
            per_day[t.date()] = per_day.get(t.date(), 0) + b["b"]
        d, v = max(per_day.items(), key=lambda kv: kv[1])
        best_day = (d, v) if v > 0 else None
    prev_tot = None
    prev = previous_range(mode, start, end, now) if compare else None
    if prev:
        prev_tot = _totals(_in_range(snapshot, prev[0], prev[1]))
    top = sites[0] if sites and sites[0]["value"] > 0 else None
    kpi = {
        "bytes": tot["bytes"], "downloads": tot["count"], "skipped": tot["skipped"],
        "active_days": active, "elapsed_days": elapsed_days,
        "avg_per_active_day": (tot["bytes"] / active) if active else 0,
        "peak_speed": peak_speed, "peak_speed_at": peak_speed_at,
        "peak_hour": peak_hour, "peak_hour_bytes": peak_hour_bytes, "best_day": best_day,
        "top_site": top["name"] if top else "", "top_share": top["share"] if top else 0.0,
        "top_color": top["color"] if top else -1,
        "bytes_delta": pct_change(tot["bytes"], prev_tot["bytes"]) if prev_tot else None,
        "downloads_delta": pct_change(tot["count"], prev_tot["count"]) if prev_tot else None,
        "active_delta": pct_change(active, len(prev_tot["days"])) if prev_tot else None,
    }
    counts_missing = bool(tot["bytes"] > 0 and not any((b.get("c") or {}) for _t, b in items))
    return {
        "mode": mode, "metric": "Data size" if by_bytes else "Downloads", "by_bytes": by_bytes,
        "start": start, "end": end, "grain": g, "grain_changed": changed,
        "window": window_label(start, end, g), "offset": int(offset or 0),
        "prev_window": window_label(*prev, g) if prev else "",
        "periods": periods, "vmax": vmax, "sites": sites, "total": total_val, "kpi": kpi,
        "heat": heat_v, "heat_max": max((v for row in heat_v for v in row), default=0),
        "has_data": bool(items) and (tot["bytes"] > 0 or tot["count"] > 0),
        "counts_missing": counts_missing,
        "can_shift": mode not in ("All time", "Custom"),
    }


def export_csv(dash, path):
    """The visible chart as a CSV (opens in Excel): one row per bar, one column per site. Returns the row count."""
    import csv
    names = [s["name"] for s in dash["sites"]]
    unit = "bytes" if dash["by_bytes"] else "downloads"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["period_start", "total_bytes", "total_downloads"] + [f"{n} ({unit})" for n in names])
        for p in dash["periods"]:
            seg = dict(p["seg"])
            w.writerow([p["start"].strftime("%Y-%m-%d %H:%M"), p["bytes"], p["count"]] + [seg.get(n, 0) for n in names])
    return len(dash["periods"])
