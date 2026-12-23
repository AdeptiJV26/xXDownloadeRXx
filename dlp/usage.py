"""Bandwidth history (UsageLog) and the report / chart-layout maths behind the bandwidth window."""
import csv
import json
import math
import os
import re
import threading
import time
from datetime import datetime
from datetime import timedelta

from dlp.constants import HISTORY_DAYS, USAGE_FILE
from dlp.util import fmt_rate, fmt_size


# --------------------------------------------------------------------------
# one download
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# bandwidth history: how much media data was downloaded, hour by hour
# --------------------------------------------------------------------------
def hour_floor(t):
    return t.replace(minute=0, second=0, microsecond=0)


def empty_bucket():
    # bytes, peak speed (bytes/s), finished downloads, bytes per site, finished downloads per site, skipped duplicates
    return {"b": 0, "pk": 0, "n": 0, "s": {}, "c": {}, "k": 0}


def copy_bucket(b):
    """An independent copy (older saved buckets without 'c' / 'k' are completed)."""
    return {"b": b["b"], "pk": b["pk"], "n": b["n"], "s": dict(b["s"]), "c": dict(b.get("c") or {}),
            "k": int(b.get("k") or 0)}


def merge_buckets(buckets):
    """Add several hour buckets together. 'bh' = index of the busiest one (-1 when nothing was downloaded)."""
    out = empty_bucket()
    out["bh"], best = -1, 0
    for i, b in enumerate(buckets):
        out["b"] += b["b"]
        out["n"] += b["n"]
        out["k"] += int(b.get("k") or 0)
        out["pk"] = max(out["pk"], b["pk"])
        for site, n in b["s"].items():
            out["s"][site] = out["s"].get(site, 0) + n
        for site, n in (b.get("c") or {}).items():
            out["c"][site] = out["c"].get(site, 0) + n
        if b["b"] > best:
            best, out["bh"] = b["b"], i
    return out


def top_site(bucket):
    sites = bucket.get("s") or {}
    return max(sites.items(), key=lambda kv: kv[1])[0] if sites else ""


class UsageLog:
    """Counts every byte of media the app downloads and files it under the hour it arrived in.
    Saved to usage.json (compact, written atomically). Only the media data yt-dlp reports is counted:
    page look-ups, thumbnails, tool updates and other programs are not."""

    def __init__(self, path=USAGE_FILE, keep_days=HISTORY_DAYS):
        self.path, self.keep_days = path, keep_days
        self.lock = threading.RLock()
        self.rev = 0                              # goes up on every change; the bandwidth window redraws when it moves
        self.dirty, self._saved = False, 0.0
        self.session_start = datetime.now()
        self.session = 0                          # bytes since the app opened
        self.hours = {}                           # "2026-11-10T14" -> bucket
        self.total = 0                            # all-time bytes (survives the hourly pruning)
        self.since = self.session_start.strftime("%Y-%m-%d")
        self._load()

    @staticmethod
    def key(when):
        return when.strftime("%Y-%m-%dT%H")

    def _load(self):
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw = data.get("hours", {})
            if not isinstance(raw, dict):
                raise ValueError("hours is not a table")
            clean = {}
            for k, v in raw.items():
                if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d", str(k)) and isinstance(v, dict):
                    clean[k] = {"b": int(v.get("b") or 0), "pk": int(v.get("pk") or 0), "n": int(v.get("n") or 0),
                                "s": {str(a): int(b) for a, b in (v.get("s") or {}).items()},
                                "c": {str(a): int(b) for a, b in (v.get("c") or {}).items()},
                                "k": int(v.get("k") or 0)}
            self.hours = clean
            self.total = int(data.get("total") or sum(h["b"] for h in clean.values()))
            self.since = str(data.get("since") or self.since)
        except Exception:                         # damaged file: keep it for diagnosis and start a fresh history
            self.hours, self.total = {}, 0
            try:
                os.replace(self.path, self.path + ".bad")
            except OSError:
                pass

    def _bucket(self, when):
        k = self.key(when)
        b = self.hours.get(k)
        if b is None:
            b = self.hours[k] = empty_bucket()
        return b

    def add(self, nbytes, site="Other", when=None):
        n = int(nbytes)
        if n <= 0:
            return
        with self.lock:
            b = self._bucket(when or datetime.now())
            b["b"] += n
            b["s"][site] = b["s"].get(site, 0) + n
            self.total += n
            self.session += n
            self.dirty = True
            self.rev += 1

    def note_speed(self, bps, when=None):
        """Remember the fastest combined speed seen during an hour."""
        v = int(bps or 0)
        if v <= 0:
            return
        with self.lock:
            b = self._bucket(when or datetime.now())
            if v > b["pk"]:
                b["pk"] = v
                self.dirty = True
                self.rev += 1

    def note_done(self, site="Other", when=None):
        with self.lock:
            b = self._bucket(when or datetime.now())
            b["n"] += 1
            b["c"][site] = b["c"].get(site, 0) + 1
            self.dirty = True
            self.rev += 1

    def note_skipped(self, site="Other", count=1, when=None):
        """yt-dlp passed over videos that were already in the download archive."""
        if count <= 0:
            return
        with self.lock:
            self._bucket(when or datetime.now())["k"] += int(count)
            self.dirty = True
            self.rev += 1

    # ---- reading ----
    def hour(self, when):
        """A copy of the bucket for the hour that contains 'when' (all zero when nothing happened)."""
        with self.lock:
            b = self.hours.get(self.key(when))
            return copy_bucket(b) if b else empty_bucket()

    def snapshot(self):
        """[(hour start, bucket copy)] for every stored hour, oldest first - one consistent copy for the dashboard."""
        with self.lock:
            items = [(k, copy_bucket(b)) for k, b in self.hours.items()]
        out = []
        for k, b in items:
            try:                                  # keys are checked when loaded; this is a fast manual parse
                out.append((datetime(int(k[0:4]), int(k[5:7]), int(k[8:10]), int(k[11:13])), b))
            except ValueError:
                continue
        out.sort(key=lambda kb: kb[0])
        return out

    def hours_from(self, start, count):
        """[(hour start, bucket)] for 'count' consecutive hours, oldest first."""
        out = []
        for i in range(count):
            t = start + timedelta(hours=i)
            out.append((t, self.hour(t)))
        return out

    def bytes_between(self, start, count):
        return sum(b["b"] for _, b in self.hours_from(start, count))

    def today_bytes(self, now=None):
        return self.bytes_between(hour_floor(now or datetime.now()).replace(hour=0), 24)

    # ---- saving ----
    def _prune(self):
        cutoff = (datetime.now() - timedelta(days=self.keep_days)).strftime("%Y-%m-%dT00")
        for k in [k for k in self.hours if k < cutoff]:
            del self.hours[k]

    def save(self, force=False):
        with self.lock:
            if not (self.dirty or force):
                return
            self._prune()
            data = {"version": 1, "since": self.since, "total": self.total, "hours": self.hours}
            try:
                tmp = self.path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, separators=(",", ":"))
                os.replace(tmp, self.path)
                self.dirty = False
            except OSError:
                pass
            self._saved = time.monotonic()

    def save_if_due(self, every=20.0):
        if self.dirty and time.monotonic() - self._saved >= every:
            self.save()

    def reset(self):
        with self.lock:
            self.hours, self.total, self.session = {}, 0, 0
            self.since = datetime.now().strftime("%Y-%m-%d")
            self.dirty = True
            self.rev += 1
        self.save(force=True)

    def export_csv(self, path):
        """Every retained hour as one CSV row (opens in Excel). Returns the number of rows."""
        with self.lock:
            items = sorted(self.hours.items())
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["hour_start", "bytes", "megabytes", "peak_speed_bytes_per_sec", "downloads_finished",
                        "top_site", "bytes_per_site", "downloads_per_site", "skipped_duplicates"])
            for k, b in items:
                w.writerow([k.replace("T", " ") + ":00", b["b"], round(b["b"] / 1048576.0, 2), b["pk"], b["n"],
                            top_site(b), ";".join(f"{a}={n}" for a, n in sorted(b["s"].items())),
                            ";".join(f"{a}={n}" for a, n in sorted((b.get("c") or {}).items())), b.get("k", 0)])
        return len(items)


USAGE = UsageLog()


BW_MODES = ("Last 24 hours", "Today", "Yesterday", "Last 7 days", "Last 30 days")


def _site_rows(sites):
    total = sum(sites.values()) or 1
    return [(n, b, b / total) for n, b in sorted(sites.items(), key=lambda kv: -kv[1])]


def _tip(t0, t1, b):
    text = f"{t0:%A %d %b %Y}, {t0:%H}:00 - {t1:%H}:00   {fmt_size(b['b']) if b['b'] else 'no data'}"
    if b["pk"]:
        text += f"   peak {fmt_rate(b['pk'])}"
    if b["n"]:
        text += f"   {b['n']} finished"
    if b["s"]:
        text += f"   mostly {top_site(b)}"
    return text


def build_report(log, mode, now=None):
    """Everything the bandwidth window shows for one time range: chart bars, table rows and the summary.
    24-hour views list every hour; 'Last 7 days' charts every hour but tabulates days; 'Last 30 days' is per day."""
    now = now or datetime.now()
    now_h = hour_floor(now)
    midnight = now_h.replace(hour=0)
    if mode == "Last 7 days":
        return _report(log, now_h, midnight - timedelta(days=6), 7, mode, daily=True, hourly_chart=True)
    if mode == "Last 30 days":
        return _report(log, now_h, midnight - timedelta(days=29), 30, mode, daily=True, hourly_chart=False)
    if mode == "Today":
        start = midnight
    elif mode == "Yesterday":
        start = midnight - timedelta(days=1)
    else:
        mode, start = "Last 24 hours", now_h - timedelta(hours=23)
    return _report(log, now_h, start, 1, mode, daily=False, hourly_chart=True)


def _report(log, now_h, start, days, mode, daily, hourly_chart):
    hours = log.hours_from(start, 24 * days)
    rows, bars, cum = [], [], 0
    one_day_view = not daily
    if daily:
        for d in range(days):
            chunk = hours[d * 24:(d + 1) * 24]
            t0 = chunk[0][0]
            m = merge_buckets([b for _, b in chunk])
            cum += m["b"]
            busiest = chunk[m["bh"]][0] if m["bh"] >= 0 else None
            rows.append({"period": f"{t0:%a %d %b %Y}", "b": m["b"], "cum": cum, "pk": m["pk"], "n": m["n"],
                         "top": top_site(m), "future": t0 > now_h, "current": t0.date() == now_h.date(),
                         "busiest": busiest})
            if not hourly_chart:
                tip = f"{t0:%A %d %b %Y}   {fmt_size(m['b']) if m['b'] else 'no data'}"
                if busiest is not None:
                    tip += f"   busiest hour {busiest:%H}:00 ({fmt_size(chunk[m['bh']][1]['b'])})"
                if m["n"]:
                    tip += f"   {m['n']} finished"
                bars.append({"label": f"{t0:%d}", "date": f"{t0:%b}" if (t0.day == 1 or d == 0) else "", "b": m["b"],
                             "future": t0 > now_h, "current": t0.date() == now_h.date(),
                             "boundary": t0.day == 1 and d > 0, "tip": tip})
    if hourly_chart:
        for i, (t0, b) in enumerate(hours):
            t1 = t0 + timedelta(hours=1)
            midnight_bar = t0.hour == 0
            bars.append({"label": f"{t0:%H}" if one_day_view else (f"{t0:%a %d}" if midnight_bar else ""),
                         "date": f"{t0:%a %d %b}" if (one_day_view and (midnight_bar or i == 0)) else "",
                         "b": b["b"], "future": t0 > now_h, "current": t0 == now_h,
                         "boundary": midnight_bar and i > 0, "tip": _tip(t0, t1, b)})
            if one_day_view:
                cum += b["b"]
                rows.append({"period": f"{t0:%a %d %b}   {t0:%H}:00 - {t1:%H}:00", "b": b["b"], "cum": cum,
                             "pk": b["pk"], "n": b["n"], "top": top_site(b), "future": t0 > now_h,
                             "current": t0 == now_h, "busiest": None})
    merged = merge_buckets([b for _, b in hours])
    active = sum(1 for _, b in hours if b["b"] > 0)
    elapsed_h = sum(1 for t0, _ in hours if t0 <= now_h)
    elapsed_d = sum(1 for r in rows if daily and not r["future"]) or 1
    peak_t = hours[merged["bh"]][0] if merged["bh"] >= 0 else None
    return {"mode": mode, "daily": daily, "rows": rows, "bars": bars,
            "total": merged["b"], "downloads": merged["n"], "peak_speed": merged["pk"],
            "active_hours": active, "elapsed_hours": elapsed_h, "days": elapsed_d if daily else None,
            "peak_hour": peak_t, "peak_bytes": hours[merged["bh"]][1]["b"] if merged["bh"] >= 0 else 0,
            "sites": _site_rows(merged["s"]), "start": hours[0][0], "end": hours[-1][0] + timedelta(hours=1)}


def nice_max(v):
    """A round number just above v (1, 2 or 5 x 10^k of B/KB/MB/GB) so the chart scale reads cleanly."""
    if v <= 0:
        return 1024 * 1024
    unit = 1024 ** max(0, min(4, int(math.log(v, 1024))))
    x = v / unit
    for m in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000):
        if x <= m:
            return m * unit
    return 1000 * unit


def chart_layout(bars, w, h, left=66, right=12, top=14, bottom=40):
    """Pixel geometry of the bar chart (kept apart from drawing so it can be tested)."""
    plot_w, plot_h = max(10, w - left - right), max(10, h - top - bottom)
    n = max(1, len(bars))
    vmax = nice_max(max((b["b"] for b in bars), default=0))
    slot = plot_w / n
    gap = 0.0 if slot < 4 else max(1.0, slot * 0.18)
    base = top + plot_h
    rects = []
    for i, b in enumerate(bars):
        x0 = left + i * slot + gap / 2
        x1 = max(left + (i + 1) * slot - gap / 2, x0 + 1)
        bh = plot_h * b["b"] / vmax
        if b["b"] > 0:
            bh = max(bh, 2.0)
        rects.append((x0, base - bh, x1, base))
    ticks = [(base - plot_h * k / 4.0, vmax * k / 4.0) for k in range(5)]
    return {"plot": (left, top, left + plot_w, base), "rects": rects, "ticks": ticks, "vmax": vmax, "slot": slot}
