"""Builds and drives the Dashboard page, the tab strip and the archive controls against a fake tkinter.
Run by test_dashboard_widget.py in its own process (so the fake never leaks into other tests)."""
import os, sys, tempfile, types, random
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("WINDLP_ROOT") or os.path.dirname(HERE)      # the test copies the app to a temp folder
sys.path.insert(0, os.path.join(HERE, "fake_tk"))          # the fake 'tkinter' wins over any real one
sys.path.insert(1, ROOT)
sys.dont_write_bytecode = True
from datetime import datetime, timedelta

import tkinter as tk
assert getattr(tk, "__file__", "").startswith(HERE), "the fake tkinter was not used"
from dlp.usage import UsageLog
from dlp import dashdata as D
from dlp.constants import DEFAULT_SETTINGS

tmp = tempfile.mkdtemp()
random.seed(3)
now = datetime.now()
log = UsageLog(path=os.path.join(tmp, "usage.json"))
for h in range(0, 24 * 120, 3):
    t = now - timedelta(hours=h)
    for site, w in (("YouTube", 9), ("X (Twitter)", 4), ("Vimeo", 2), ("TikTok", 1)):
        if random.random() < w / 14:
            log.add(random.randint(5, 900) * 1024 * 1024, site, when=t)
            log.note_done(site, when=t)
    log.note_speed(random.randint(1, 20) * 1024 * 1024, when=t)
log.note_skipped("YouTube", 3, when=now)

from dlp.ui.dashboard import DashboardPage
from dlp.ui import theme as tk_theme
app = types.SimpleNamespace(settings=dict(DEFAULT_SETTINGS), usage=log, open_bandwidth=lambda: None)
master = tk.Frame(None)
page = DashboardPage(master, app)
page.anim_var.set(False)                      # these checks look at the finished picture
page.on_show()
assert page._dash and page._dash["has_data"]
for key, cv in page.cv.items():
    assert cv.items, f"chart '{key}' drew nothing"
assert page.cards["data"].value.cget("text") not in ("-", ""), "data card not filled"
assert page.cards["top"].value.cget("text") in ("YouTube", "X (Twitter)", "Vimeo", "TikTok")

# every range x grain x metric
for mode in D.RANGE_MODES:
    page.range_var.set(mode)
    page.from_var.set((now - timedelta(days=20)).strftime("%Y-%m-%d")); page.to_var.set(now.strftime("%Y-%m-%d"))
    page._range_changed()
    for grain in D.GRAINS:
        for metric in D.METRICS:
            page.grain_var.set(grain); page.metric_var.set(metric); page.refresh(force=True)
            assert page._dash["mode"] == mode and not page.note_var.get().startswith("'"), (mode, grain, metric)
            for key, cv in page.cv.items():
                assert cv.items, (mode, grain, metric, key)

# stepping through time, hover, tips
page.grain_var.set("Auto"); page.metric_var.set("Data size")
page.range_var.set("Last 7 days"); page._range_changed()
assert page.btn_fwd.color == tk_theme.MUTED and page.btn_back.color == tk_theme.CYAN      # nothing newer than now
page._shift(+1); page._shift(+1); assert page.offset == 2
assert page.btn_fwd.color == tk_theme.CYAN
page._shift(-1); page._shift(-1); page._shift(-1); assert page.offset == 0
assert page.btn_fwd.color == tk_theme.MUTED
ev = types.SimpleNamespace
lay = page._layouts["timeline"]
l, t, r, b = lay["plot"]
page._on_timeline_motion(ev(x=l + lay["slot"] * 1.5, y=(t + b) / 2))
assert page._hover_idx == 1 and page.tips["timeline"].cget("text")
page._on_timeline_motion(ev(x=1, y=1)); assert page._hover_idx is None
page._on_heat_motion(ev(x=page._layouts["heat"]["x0"] + 5, y=page._layouts["heat"]["y0"] + 5))
assert "Monday" in page.tips["heat"].cget("text")
page._set_hover(None)

# a bad custom date is reported, the old picture stays
page.range_var.set("Custom"); page._range_changed()
good = page._dash
page.from_var.set("not a date"); page._apply_custom()
assert "not a date" in page.note_var.get() and page._dash is good
page.from_var.set("2026-13-45"); page._apply_custom(); assert "year-month-day" in page.note_var.get()
page.from_var.set("2026-11-01"); page.to_var.set("2026-11-10"); page._apply_custom()
assert page._dash["mode"] == "Custom"

# state round-trips into settings
st = page.get_state()
assert st["dash_range"] == "Custom" and st["dash_from"] == "2026-11-01"

# export
out = os.path.join(tmp, "x.csv")
tk.filedialog.asksaveasfilename = lambda **k: out
page._export()
assert os.path.getsize(out) > 20

# empty history -> empty states, no crash
empty = types.SimpleNamespace(settings=dict(DEFAULT_SETTINGS), usage=UsageLog(path=os.path.join(tmp, "none.json")),
                              open_bandwidth=lambda: None)
p2 = DashboardPage(tk.Frame(None), empty); p2.anim_var.set(False); p2.on_show()
assert not p2._dash["has_data"] and "Nothing downloaded" in p2.note_var.get()
assert any("No downloads" in i["opts"].get("text", "") for i in p2.cv["timeline"].items if i["kind"] == "text")
p2.on_hide()
print("dashboard widget OK")

# ------------------------------------------------------------------ animation, stepped by hand with a fake clock
from dlp.ui import dashboard as DB
from dlp.ui import charts as CH
clock = {"t": 100.0}
anim_app = types.SimpleNamespace(settings=dict(DEFAULT_SETTINGS), usage=log, open_bandwidth=lambda: None)
pg = DashboardPage(tk.Frame(None), anim_app)
pg._clock = lambda: clock["t"]
assert pg.anim_var.get() is True
def bars(page):
    return sum(i["args"][3] - i["args"][1] for i in page.cv["timeline"].items
               if "dyn" in i["tags"] and i["args"][3] - i["args"][1] > 1.5)
def run_frames(page, seconds, step=1 / 60):
    """Advance the clock and run frames like Tk's after() would; returns the bar height after every frame."""
    seen, t0 = [], clock["t"]
    while page._anim is not None and clock["t"] - t0 <= seconds + 0.5:
        clock["t"] += step
        page._anim_job = None
        page._anim_step()
        seen.append(bars(page))
    return seen

# 1) opening the tab: everything grows in from nothing, the cards count up
pg.on_show()
assert pg._anim is not None and pg._anim["prev"] is None and pg._anim["dur"] == DB.ENTER_SECS
assert pg._anim_job is not None                            # a frame is scheduled
assert pg.cards["downloads"].num == 0                      # counting up from zero
target_downloads = pg._dash["kpi"]["downloads"]
clock["t"] += 0.0; pg._anim["t0"] = clock["t"]
heights = run_frames(pg, DB.ENTER_SECS)
assert pg._anim is None, "the animation never finished"
assert heights == sorted(heights) and heights[0] < heights[-1] * 0.5, heights[:5]
assert len(heights) > 20, "too few frames for a smooth animation"
assert pg.cards["downloads"].num == target_downloads
assert pg.cards["downloads"].value.cget("text") == f"{target_downloads:,}"
assert pg.cards["data"].value.cget("text") == DB.fmt_size(pg._dash["kpi"]["bytes"])
final_items = [(i["kind"], i["args"]) for i in pg.cv["timeline"].items]
ref = DashboardPage(tk.Frame(None), types.SimpleNamespace(settings=dict(DEFAULT_SETTINGS, dash_anim=False), usage=log, open_bandwidth=lambda: None))
ref.on_show()
assert final_items == [(i["kind"], i["args"]) for i in ref.cv["timeline"].items], "animation must end on the normal picture"
for key in ("donut", "rank", "heat"):
    assert [(i["kind"], i["args"]) for i in pg.cv[key].items] == [(i["kind"], i["args"]) for i in ref.cv[key].items], key

# 2) a mid-animation card shows a number between zero and the target
pg.on_hide(); pg.on_show(); pg._anim["t0"] = clock["t"]
clock["t"] += DB.ENTER_SECS * 0.4; pg._anim_job = None; pg._anim_step()
mid = pg.cards["downloads"].num
assert 0 < mid < target_downloads, mid
run_frames(pg, DB.ENTER_SECS)

# 3) nothing changed -> nothing moves
pg.refresh(force=True)
assert pg._anim is None, "same numbers must not restart the animation"

# 4) a download adds data -> the pictures glide from the old numbers to the new
before_bars = bars(pg)
log.add(400 * 1024 * 1024, "YouTube"); log.note_done("YouTube")
pg.refresh()
assert pg._anim is not None and pg._anim["prev"] is not None and pg._anim["dur"] == DB.UPDATE_SECS
pg._anim["t0"] = clock["t"]
glide = run_frames(pg, DB.UPDATE_SECS)
assert pg._anim is None and abs(glide[0] - before_bars) < before_bars * 0.35, (before_bars, glide[:3])   # starts at the old height
assert glide == sorted(glide) and glide[-1] > glide[0]
assert pg.cards["downloads"].num == pg._dash["kpi"]["downloads"]

# 5) a different range grows in again (it is not the same picture)
pg.range_var.set("Last 7 days"); pg._range_changed()
assert pg._anim is not None and pg._anim["prev"] is None and pg._anim["dur"] == DB.ENTER_SECS
pg._anim["t0"] = clock["t"]; run_frames(pg, DB.ENTER_SECS)
assert pg._anim is None

# 6) Animations switched off: no motion, the final numbers at once
pg.anim_var.set(False); pg._anim_toggled()
log.add(10 * 1024 * 1024, "Vimeo"); log.note_done("Vimeo")
pg.refresh()
assert pg._anim is None and pg._anim_job is None
assert pg.cards["downloads"].num == pg._dash["kpi"]["downloads"]
assert all(cv.items for cv in pg.cv.values())
pg.anim_var.set(True)

# 7) the hover highlight glides to the new column instead of jumping
pg._set_hover(1)
first = list(pg._hover_box)
assert pg.cv["timeline"].coords("hover") == first
pg._set_hover(5)
goal = list(pg._hover_goal)
assert pg._hover_job is not None and goal[0] > first[0]
xs = []
for _ in range(80):
    if pg._hover_job is None:
        break
    pg._hover_job = None; pg._hover_step(); xs.append(pg._hover_box[0])
assert len(xs) > 4, "the highlight should take several frames"
assert xs == sorted(xs) and abs(pg._hover_box[0] - goal[0]) < 1e-6 and pg._hover_goal is None
assert pg.cv["timeline"].coords("hover") == pg._hover_box
pg._set_hover(None)
assert pg.cv["timeline"].coords("hover") == [] and pg._hover_box is None
pg.anim_var.set(False); pg._set_hover(2); box2 = list(pg._hover_box); pg._set_hover(6)
assert pg._hover_job is None and pg._hover_box != box2          # animations off: it jumps
pg.anim_var.set(True)

# 8) hiding the tab stops every timer; showing it again starts over
pg._set_hover(1); pg.on_hide()
assert pg._anim is None and pg._anim_job is None and pg._hover_job is None and pg._dash is None
pg.on_show(); assert pg._anim is not None
print("dashboard animation OK")


# ------------------------------------------------------------------ tabs
from dlp.ui.window.tabs import TabsMixin
class Host(TabsMixin, tk.Tk):
    def __init__(self):
        tk.Tk.__init__(self)
        self.settings, self.usage, self.open_bandwidth = dict(DEFAULT_SETTINGS), log, (lambda: None)
        self.fit_calls = 0
    def _fit_layout(self): self.fit_calls += 1
h = Host(); h._build_tabs()
assert h.tab == "downloads" and h.dashboard is None
h.show_tab("dashboard"); assert h.tab == "dashboard" and h.dashboard is not None and h.dashboard._visible
first = h.dashboard
h.show_tab("downloads"); assert h.tab == "downloads" and not first._visible
h.show_tab("dashboard"); assert h.dashboard is first            # built once, reused
h.show_tab("nonsense"); assert h.tab == "dashboard"
print("tabs OK")

# ------------------------------------------------------------------ archive controls
import queue as _q
from dlp.ui.window import archive as arch_mod
from dlp.ui.window.archive import ArchiveMixin
arch_mod.ARCHIVE_FILE = os.path.join(tmp, "download-archive.txt")
class AHost(ArchiveMixin, tk.Tk):
    def __init__(self):
        tk.Tk.__init__(self)
        self.settings = {}
        self.archive_var = tk.BooleanVar(value=False)
        self.archive_lbl = tk.Label(self)
        self.events = _q.Queue()
a = AHost()
a._archive_refresh(force=True); assert a.archive_lbl.cget("text") == "list is empty"
open(arch_mod.ARCHIVE_FILE, "w").write("youtube abc\nyoutube def\nvimeo 123\n")
a.archive_var.set(True); a._archive_changed()
assert a.settings["use_archive"] is True and a.archive_lbl.cget("text").startswith("3 remembered") and "Restart" in a.archive_lbl.cget("text")
tk.messagebox.askyesno = lambda *x, **k: False
a._archive_forget(); assert os.path.exists(arch_mod.ARCHIVE_FILE)            # said no: nothing happens
tk.messagebox.askyesno = lambda *x, **k: True
a._archive_forget()
assert not os.path.exists(arch_mod.ARCHIVE_FILE) and os.path.exists(arch_mod.ARCHIVE_FILE + ".bak")
assert a.archive_lbl.cget("text").startswith("list is empty") and a.events.get_nowait()[0] == "flash"
print("archive controls OK")

# ------------------------------------------------------------------ the whole window
import json
from dlp.ui.window.main_window import App
from dlp import constants as K
win = App()
assert win.tab == "downloads" and win.page_dl is not None and win.archive_var.get() is False
for name in ("f5", "setup_wrap", "f4", "detail"):                    # these must live on the Downloads page
    assert getattr(win, name).master is win.page_dl, name
win.show_tab("dashboard"); win._fit_layout(); win.show_tab("downloads")
win.archive_var.set(True); win.dashboard.range_var.set("Last 90 days")
win._persist()
saved = json.load(open(K.SETTINGS_FILE))
assert saved["use_archive"] is True and saved["dash_range"] == "Last 90 days", saved
assert os.path.dirname(K.SETTINGS_FILE) == ROOT
from dlp.job import Job
j = Job("https://youtu.be/x", "MP3", "Best", "-f ba -x --audio-format mp3", tmp, False, "none")
win._start_job.__func__  # exists
j.archive = K.ARCHIVE_FILE if win.archive_var.get() else ""
assert "--download-archive" in j.build_cmd()
print("whole window OK")

# ------------------------------------------------------------------ browser bridge: only what was chosen is queued
queued = []
win.queue_items = lambda items, code, **kw: queued.append([dict(i) for i in items]) or True
YT = "https://www.youtube.com/watch?v=abc123"
def kinds_req(*pairs, source="extension"):
    return {"op": "add", "source": source, "category": "MP4", "code": "", "ts": 1,
            "items": [{"url": u, "kind": k, "referer": YT} for u, k in pairs]}
# the reported case: the page + an HLS and a DASH manifest -> only the page reaches the queue
win._bridge_add(kinds_req((YT, "page"), ("https://cdn.example.com/master.m3u8", "stream"), ("https://cdn.example.com/m.mpd", "stream")))
assert len(queued) == 1 and [i["url"] for i in queued[0]] == [YT], queued
assert all("kind" not in i for i in queued[0]), "the internal 'kind' must not travel on into the queue"
assert queued[0][0].get("single") is True and queued[0][0].get("browser") is True
# manifests that were chosen on their own still go through
queued.clear()
win._bridge_add(kinds_req(("https://cdn.example.com/a.m3u8", "stream")))
assert [i["url"] for i in queued[0]] == ["https://cdn.example.com/a.m3u8"]
# an old popup that sends no kind keeps working exactly as before
queued.clear()
win._bridge_add({"op": "add", "source": "extension", "category": "MP4", "code": "", "ts": 1,
                 "items": [{"url": YT}, {"url": "https://cdn.example.com/b.m3u8"}]})
assert len(queued[0]) == 2
print("bridge OK")
print("WIDGET SMOKE OK")
