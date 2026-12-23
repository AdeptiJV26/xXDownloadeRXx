"""The browser-extension bridge (inbox, lookups, status publishing)."""
import json
import os
import re
import threading
import time

import tkinter as tk
from tkinter import messagebox

from dlp.optional import urlpolicy
from dlp.constants import APP_DIR, BRIDGE_BIG_BATCH, INBOX_DIR, INFO_FILE, LOOKUP_DIR, STATUS_FILE, YTDLP
from dlp.bridgefilter import drop_redundant_streams
from dlp.formats import parse_info
from dlp.probe import fetch_info
from dlp.sites import SITES, STREAM_RX
from dlp.util import fmt_dur, save_json

from dlp.log import get_logger

log = get_logger(__name__)


class BridgeMixin:
    """The browser-extension bridge (inbox, lookups, status publishing)."""

    # ---------------- browser extension bridge ----------------
    # Requests arrive as small files in browser-queue/inbox (one file each, written atomically by the helper),
    # so no network port is ever opened. The app answers through status.json, info.json and lookups/<id>.json.
    def _bridge_init(self):
        self._bridge_busy = False
        self._bridge_last_status = ""
        self._bridge_last_info = ""
        self._bridge_status_at = 0.0
        self._bridge_lookups = threading.Semaphore(2)
        try:
            os.makedirs(INBOX_DIR, exist_ok=True)
            os.makedirs(LOOKUP_DIR, exist_ok=True)
        except OSError:
            return                                   # no folder = no bridge; the rest of the app is unaffected
        self.after(1000, self._bridge_tick)

    def _bridge_tick(self):
        # The heartbeat (status.json) is written FIRST and on every tick - even while a question window is open.
        # Before, it stopped during such a window; after 8 s the extension decided the app was not running and
        # started a second copy, and the link it sent failed or was lost.
        try:
            self._bridge_publish()
        except Exception:
            pass
        if not self._bridge_busy:
            self._bridge_busy = True
            try:
                self._bridge_inbox()
            except Exception:
                pass                                 # the bridge must never be able to break the app
            finally:
                self._bridge_busy = False
        self.after(1000, self._bridge_tick)

    def _bridge_clean_url(self, u):
        """A link that came from a browser: http(s) only, no credentials, and (unless allowed in the settings) no
        address on this PC or the local network. Without urlpolicy.py nothing is accepted."""
        if urlpolicy is None:
            return ""
        return urlpolicy.clean_link(u, bool(self.settings.get("allow_local_links")))

    def _bridge_inbox(self):
        try:
            names = sorted(n for n in os.listdir(INBOX_DIR) if n.endswith(".json"))
        except OSError:
            return
        for name in names[:10]:
            path = os.path.join(INBOX_DIR, name)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    req = json.load(f)
            except (OSError, ValueError):
                req = None
            try:
                os.remove(path)
            except OSError:
                pass
            if not isinstance(req, dict) or time.time() - float(req.get("ts") or 0) > 1800:
                continue                             # unreadable, or left over from long ago
            if req.get("op") == "lookup":
                self._bridge_lookup(req)
            elif req.get("op") == "add":
                self._bridge_add(req)

    def _bridge_add(self, req):
        log.info("browser extension sent %d link(s)", len(req.get("items") or []))
        items, seen = [], set()
        for it in (req.get("items") or [])[:200]:
            if not isinstance(it, dict):
                continue
            url = self._bridge_clean_url(it.get("url"))
            if not url or url in seen:
                continue
            seen.add(url)
            ref = self._bridge_clean_url(it.get("referer"))
            title = str(it.get("title") or "").strip()[:200] or None
            item = {"url": url, "referer": ref, "title": title, "kind": str(it.get("kind") or "")}
            item["browser"] = True                   # stricter rules also apply when the download starts
            if it.get("playlist"):
                item["playlist"] = True
            else:
                item["single"] = True                # the extension asked for just this one video
            items.append(item)
        items, dropped = drop_redundant_streams(items)       # a manifest of a video that is also being sent
        if dropped:
            log.info("left out %d stream manifest(s): the video itself was sent as well", len(dropped))
        for item in items:
            item.pop("kind", None)                   # only needed for the check above
        if not items:
            return
        link = req.get("source") != "extension"      # a windlp:// link can be fired by any web page: always ask
        if link or len(items) > BRIDGE_BIG_BATCH:
            # A web page can fire many windlp:// links. Never stack questions: one at a time, and after a "No" the
            # app stays quiet for 30 s (5 minutes after three refusals in a row) so a page cannot nag.
            now = time.monotonic()
            if self.bridge_prompt_open or now < self.bridge_quiet_until:
                return
            try:
                self.deiconify()
                self.lift()
            except tk.TclError:
                pass
            shown = "\n".join("  " + (i["url"] if len(i["url"]) < 90 else i["url"][:87] + "...") for i in items[:5])
            more = f"\n  ...and {len(items) - 5} more" if len(items) > 5 else ""
            who = "a link on a web page" if link else "your browser extension"
            self.bridge_prompt_open = True
            try:
                ok = messagebox.askyesno("Add from browser?",
                                         f"Add {len(items)} link(s) from {who} to the queue?\n\n{shown}{more}\n\n"
                                         "Only say Yes if YOU clicked something just now.", parent=self)
            finally:
                self.bridge_prompt_open = False
            if not ok:
                self.bridge_denied += 1
                self.bridge_quiet_until = time.monotonic() + (300 if self.bridge_denied >= 3 else 30)
                return
            self.bridge_denied = 0
        cat = req.get("category") if req.get("category") in self.presets else self.cat_var.get()
        codes = self.presets.get(cat, [])
        code = next((c for c in codes if c["name"] == req.get("code")), None) or (codes[0] if codes else None)
        if not code:
            return
        self.queue_items(items, code, category=cat, quiet=True, clear=False)

    def _bridge_lookup(self, req):
        rid = re.sub(r"[^0-9a-f]", "", str(req.get("id") or ""))[:32]
        url = self._bridge_clean_url(req.get("url"))
        if not rid:
            return
        out = os.path.join(LOOKUP_DIR, rid + ".json")
        if not url or not os.path.exists(YTDLP):
            save_json(out, {"id": rid, "ok": False, "error": "Link not accepted, or yt-dlp is missing."})
            return
        playlist, cookies = bool(req.get("playlist")), self.cookie_var.get()
        kind = "audio" if req.get("category") == "MP3" else "video"

        def work():
            with self._bridge_lookups:
                data, err = fetch_info(url, playlist, cookies, [], timeout=90)
            rows = parse_info(url, data, kind) if data is not None else []
            if not rows:
                res = {"id": rid, "ok": False, "error": (err or "yt-dlp found nothing to download here.")[:600]}
            else:
                res = {"id": rid, "ok": True, "count": len(rows),
                       "entries": [{"title": r["title"], "duration": fmt_dur(r["duration"]), "source": r["source"],
                                    "error": r["error"]} for r in rows[:30]],
                       "qualities": [o["label"] for o in rows[0]["opts"]][:12]}
            try:
                save_json(out, res)
            except OSError:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _bridge_publish(self):
        info = {"version": 1, "category": self.cat_var.get(), "code": self.code_var.get(),
                "presets": {c: [x["name"] for x in codes] for c, codes in self.presets.items()},
                "sites": [{"name": s["name"], "host": s["host"]} for s in SITES],
                "stream": STREAM_RX.pattern}
        txt = json.dumps(info, sort_keys=True)
        if txt != self._bridge_last_info:
            try:
                save_json(INFO_FILE, info)
                self._bridge_last_info = txt
            except OSError:
                pass
        jobs = []
        for j in list(self.jobs.values())[-40:]:
            jobs.append({"id": j.id, "url": j.url, "title": j.title, "state": j.state, "status": j.status,
                         "pct": j.pct, "speed": j.speed, "eta": j.eta})
        txt = json.dumps(jobs)
        now = time.time()
        if txt != self._bridge_last_status or now - self._bridge_status_at > 3:     # also a heartbeat
            try:
                save_json(STATUS_FILE, {"ts": now, "pid": os.getpid(), "jobs": jobs})
                self._bridge_last_status, self._bridge_status_at = txt, now
            except OSError:
                pass
        try:                                                                         # tidy old answers
            for n in os.listdir(LOOKUP_DIR):
                p = os.path.join(LOOKUP_DIR, n)
                if now - os.path.getmtime(p) > 600:
                    os.remove(p)
        except OSError:
            pass

    def open_browser_setup(self):
        ext = os.path.join(APP_DIR, "Chrome-Extension")
        reg = os.path.join(APP_DIR, "Browser-Integration", "Setup-Browser-Extension.bat")
        if not os.path.isdir(ext) or not os.path.exists(reg):
            messagebox.showinfo("Browser extension", "The Chrome-Extension and Browser-Integration folders are missing. "
                                "Extract the whole zip again.", parent=self)
            return
        if messagebox.askyesno("Browser extension",
                               "Step 1 - connect the helper (this PC, current user only):\n"
                               "   run Setup-Browser-Extension.bat\n\n"
                               "Step 2 - in Chrome, Edge or Brave open chrome://extensions, turn on Developer mode, "
                               "choose 'Load unpacked' and pick the Chrome-Extension folder.\n\n"
                               "Run step 1 now and open the extension folder?", parent=self):
            try:
                os.startfile(reg)
                os.startfile(ext)
            except Exception as e:
                messagebox.showerror("Could not start", str(e), parent=self)
