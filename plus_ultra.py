#!/usr/bin/env python3
"""
Plus Ultra - give one download every bit of the PC's bandwidth.

While a focused download runs, other network-hungry programs are silenced, then put back EXACTLY as they were.
Nothing here ever touches the download itself or any file on disk: the download program, its output and its
partial files are never opened, paused, locked or moved.

Three methods (the settings page picks which one goes first; the others are the fallbacks):
  suspend   freeze the other programs (NtSuspendProcess). No admin rights, leaves nothing behind, resumes exactly.
  firewall  add temporary Windows Firewall block rules for those programs. Needs administrator.
  services  stop Windows Update / BITS / Delivery Optimization for a while. Needs administrator.

Safety nets (any ONE of them is enough to put everything back):
  1. Write-ahead state file: every change is written to plus_ultra_state.json BEFORE it is made.
  2. Release when the focus ends (finished / failed / cancelled / stalled / removed), when the app closes,
     and when the maximum time is up.
  3. atexit hook inside the app.
  4. A tiny detached watchdog process that restores everything if the app is killed or crashes.
  5. Automatic recovery the next time the app starts.
  6. PLUS-ULTRA-RESTORE.bat (or:  python plus_ultra.py --restore).
Protected programs (Windows itself, security software, VPNs, remote-access tools, shells, this app and its own
download tools) are never touched, whatever the settings say.
"""
import atexit
import json
import os
import re
import subprocess
import sys
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(APP_DIR, "plus_ultra_state.json")
LOG_FILE = os.path.join(APP_DIR, "plus_ultra.log")
NOWIN = 0x08000000 if os.name == "nt" else 0           # CREATE_NO_WINDOW
DETACHED = 0x00000008 if os.name == "nt" else 0        # DETACHED_PROCESS
RULE_PREFIX = "WindowsDLP-PlusUltra"

METHODS = ("suspend", "firewall", "services")
METHOD_INFO = {
    "suspend": ("Suspend", "Freeze the other programs. They resume exactly where they stopped. "
                           "No administrator rights needed, nothing left behind."),
    "firewall": ("Firewall block", "Temporary Windows Firewall rules block those programs. Rules are "
                                   "deleted when done. Needs administrator."),
    "services": ("Stop Windows services", "Stop Windows Update, BITS and Delivery Optimization (they restart "
                                          "afterwards). Needs administrator."),
}

# --------------------------------------------------------------------------
# who may be silenced, and who may NEVER be touched
# --------------------------------------------------------------------------
KNOWN_GROUPS = {
    "chat": ("Chat & meetings", [
        "ms-teams.exe", "teams.exe", "msteams.exe", "messenger.exe", "whatsapp.exe", "whatsapp.root.exe",
        "telegram.exe", "signal.exe", "discord.exe", "slack.exe", "zoom.exe", "skype.exe", "viber.exe",
        "line.exe", "wechat.exe", "webex.exe", "ciscowebex.exe", "lync.exe", "kakaotalk.exe"]),
    "ai": ("Assistants & widgets", [
        "copilot.exe", "m365copilot.exe", "chatgpt.exe", "widgets.exe", "widgetservice.exe",
        "phoneexperiencehost.exe", "yourphone.exe", "searchapp.exe"]),
    "cloud": ("Cloud sync", [
        "onedrive.exe", "dropbox.exe", "googledrivefs.exe", "icloudservices.exe", "iclouddrive.exe",
        "megasync.exe", "nextcloud.exe", "syncthing.exe", "box.exe"]),
    "launchers": ("Game launchers & stores", [
        "steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe", "galaxyclient.exe", "battle.net.exe",
        "origin.exe", "eadesktop.exe", "riotclientservices.exe", "upc.exe", "xboxpcapp.exe"]),
    "media": ("Music & streaming", [
        "spotify.exe", "itunes.exe", "applemusic.exe", "tidal.exe", "deezer.exe"]),
    "torrent": ("Torrent clients", [
        "qbittorrent.exe", "utorrent.exe", "bittorrent.exe", "transmission-qt.exe", "deluge.exe"]),
    "browsers": ("Web browsers (off by default - you may be reading in one)", [
        "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"]),
}
DEFAULT_GROUPS = {"chat": True, "ai": True, "cloud": True, "launchers": True, "media": True,
                  "torrent": True, "browsers": False}

PROTECTED = {n.lower() for n in (
    # Windows itself
    "system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe",
    "lsaiso.exe", "svchost.exe", "dwm.exe", "explorer.exe", "sihost.exe", "taskhostw.exe", "ctfmon.exe",
    "fontdrvhost.exe", "audiodg.exe", "memcompression.exe", "spoolsv.exe", "wudfhost.exe", "dllhost.exe",
    "runtimebroker.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe", "searchhost.exe",
    "textinputhost.exe", "applicationframehost.exe", "securityhealthservice.exe", "securityhealthsystray.exe",
    "trustedinstaller.exe", "tiworker.exe", "msiexec.exe", "wmiprvse.exe", "conhost.exe", "backgroundtaskhost.exe",
    "lockapp.exe", "logonui.exe", "userinit.exe", "dasHost.exe", "unsecapp.exe", "mousocoreworker.exe",
    # shells and tools you may be using right now
    "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "openconsole.exe", "taskmgr.exe",
    "mmc.exe", "regedit.exe", "procexp.exe", "procexp64.exe",
    # this app and its download tools
    "python.exe", "pythonw.exe", "py.exe", "yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe", "deno.exe", "aria2c.exe",
    # security software
    "msmpeng.exe", "nissrv.exe", "msseces.exe", "avastsvc.exe", "avastui.exe", "avgsvc.exe", "avgui.exe",
    "bdagent.exe", "vsserv.exe", "mcshield.exe", "mfemms.exe", "nortonsecurity.exe", "nsbu.exe", "ekrn.exe",
    "egui.exe", "avp.exe", "kavfs.exe", "sophosui.exe", "savservice.exe", "cylancesvc.exe", "csfalconservice.exe",
    # VPN / proxy (freezing them would cut the download itself)
    "openvpn.exe", "openvpnserv.exe", "openvpn-gui.exe", "wireguard.exe", "wg.exe", "nordvpn.exe",
    "nordvpn-service.exe", "expressvpn.exe", "expressvpnd.exe", "protonvpn.exe", "protonvpnservice.exe",
    "tailscale.exe", "tailscaled.exe", "tailscale-ipn.exe", "warp-svc.exe", "warp-cli.exe", "mullvad-vpn.exe",
    "mullvad-daemon.exe", "windscribe.exe", "windscribeservice.exe", "surfshark.exe", "cyberghost.exe",
    "privateinternetaccess.exe", "pia-service.exe", "hamachi-2.exe", "zerotier-one_x64.exe", "v2rayn.exe",
    "clash.exe", "clash-verge.exe", "shadowsocks.exe",
    # remote access (never lock yourself out)
    "teamviewer.exe", "teamviewer_service.exe", "anydesk.exe", "rustdesk.exe", "mstsc.exe", "rdpclip.exe",
    "parsecd.exe", "vncserver.exe", "tv_w32.exe", "tv_x64.exe",
)}


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def log(text):
    try:
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 400_000:
            os.replace(LOG_FILE, LOG_FILE + ".old")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + str(text) + "\n")
    except OSError:
        pass


def _atomic_write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    os.replace(tmp, path)


def _run(cmd, timeout=20):
    """Run a console command silently. Returns (returncode, text). Never raises."""
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NOWIN,
                           stdin=subprocess.DEVNULL)
        out = (p.stdout or b"") + (p.stderr or b"")
        return p.returncode, out.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return -1, "timed out"
    except Exception as e:                                                  # noqa: BLE001 - must never raise
        return -1, str(e)


def merged_settings(raw):
    """Fill in anything missing so an old or damaged settings entry can never break Plus Ultra."""
    s = {"method": "suspend", "fallback": True, "also_services": False, "confirm": True, "auto": False,
         "max_minutes": 240, "include_other": False, "groups": dict(DEFAULT_GROUPS),
         "custom": [], "never": [], "services": ["wuauserv", "BITS", "DoSvc"]}
    if isinstance(raw, dict):
        for k in ("fallback", "also_services", "confirm", "auto", "include_other"):
            if isinstance(raw.get(k), bool):
                s[k] = raw[k]
        if raw.get("method") in METHODS:
            s["method"] = raw["method"]
        try:
            s["max_minutes"] = max(5, min(1440, int(raw.get("max_minutes", 240))))
        except (TypeError, ValueError):
            pass
        if isinstance(raw.get("groups"), dict):
            for g in DEFAULT_GROUPS:
                if isinstance(raw["groups"].get(g), bool):
                    s["groups"][g] = raw["groups"][g]
        for k in ("custom", "never"):
            if isinstance(raw.get(k), list):
                s[k] = [n for n in (clean_name(x) for x in raw[k]) if n]
        if isinstance(raw.get("services"), list):
            s["services"] = [x for x in raw["services"] if isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", x)] \
                            or s["services"]
    return s


def clean_name(x):
    x = os.path.basename(str(x or "").strip().strip('"')).lower()
    if not x or not re.fullmatch(r"[a-z0-9 _.()+\-]{1,100}", x):
        return ""
    return x if x.endswith(".exe") else x + ".exe"


# --------------------------------------------------------------------------
# Windows backend (everything that talks to the operating system lives here)
# --------------------------------------------------------------------------
class WinBackend:
    PROCESS_QUERY_LIMITED = 0x1000
    PROCESS_SUSPEND_RESUME = 0x0800
    SYNCHRONIZE = 0x100000

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k = k
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.nt = ctypes.WinDLL("ntdll")
        self.nt.NtSuspendProcess.argtypes = [wintypes.HANDLE]
        self.nt.NtResumeProcess.argtypes = [wintypes.HANDLE]
        self.nt.NtSuspendProcess.restype = ctypes.c_long
        self.nt.NtResumeProcess.restype = ctypes.c_long

    # ---- processes ----
    def list_processes(self):
        ct, wt = self.ct, self.wt

        class PE(ct.Structure):
            _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                        ("th32DefaultHeapID", ct.c_void_p), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                        ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ct.c_long), ("dwFlags", wt.DWORD),
                        ("szExeFile", ct.c_wchar * 260)]
        k = self.k
        k.Process32FirstW.argtypes = [wt.HANDLE, ct.POINTER(PE)]
        k.Process32NextW.argtypes = [wt.HANDLE, ct.POINTER(PE)]
        snap = k.CreateToolhelp32Snapshot(0x2, 0)
        out = []
        if not snap or snap == wt.HANDLE(-1).value:
            return out
        try:
            pe = PE()
            pe.dwSize = ct.sizeof(PE)
            ok = k.Process32FirstW(snap, ct.byref(pe))
            while ok:
                out.append({"pid": int(pe.th32ProcessID), "ppid": int(pe.th32ParentProcessID),
                            "name": pe.szExeFile})
                ok = k.Process32NextW(snap, ct.byref(pe))
        finally:
            k.CloseHandle(snap)
        return out

    def proc_info(self, pid):
        """(full path, start time as an int) - (None, None) when the process is gone."""
        ct, wt = self.ct, self.wt
        h = self.k.OpenProcess(self.PROCESS_QUERY_LIMITED, False, pid)
        if not h:
            return None, None
        try:
            ft = [wt.FILETIME() for _ in range(4)]
            start = None
            if self.k.GetProcessTimes(h, *[ct.byref(x) for x in ft]):
                start = (ft[0].dwHighDateTime << 32) | ft[0].dwLowDateTime
            buf = ct.create_unicode_buffer(1024)
            n = wt.DWORD(1024)
            path = buf.value if self.k.QueryFullProcessImageNameW(h, 0, buf, ct.byref(n)) else ""
            return path, start
        finally:
            self.k.CloseHandle(h)

    def pid_alive(self, pid):
        h = self.k.OpenProcess(self.SYNCHRONIZE, False, pid)
        if not h:
            return False
        try:
            return self.k.WaitForSingleObject(h, 0) == 0x102          # WAIT_TIMEOUT = still running
        finally:
            self.k.CloseHandle(h)

    def _suspend_resume(self, pid, fn):
        h = self.k.OpenProcess(self.PROCESS_SUSPEND_RESUME, False, pid)
        if not h:
            return False, f"access denied (error {self.ct.get_last_error()})"
        try:
            st = fn(h)
            return (st == 0), ("" if st == 0 else f"NTSTATUS 0x{st & 0xFFFFFFFF:08X}")
        finally:
            self.k.CloseHandle(h)

    def suspend(self, pid):
        return self._suspend_resume(pid, self.nt.NtSuspendProcess)

    def resume(self, pid):
        return self._suspend_resume(pid, self.nt.NtResumeProcess)

    def net_pids(self):
        """PIDs that hold an established, non-local TCP connection right now."""
        rc, text = _run(["netstat", "-ano", "-p", "tcp"], timeout=15)
        pids = set()
        for line in text.splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[0].upper() == "TCP" and parts[3].upper() == "ESTABLISHED":
                remote = parts[2]
                if remote.startswith(("127.", "[::1]", "0.0.0.0", "[::]")):
                    continue
                if parts[4].isdigit():
                    pids.add(int(parts[4]))
        return pids

    def is_admin(self):
        try:
            return bool(self.ct.windll.shell32.IsUserAnAdmin())
        except Exception:                                                  # noqa: BLE001
            return False

    # ---- firewall ----
    def fw_block(self, rule, path):
        ok_all, msg = True, ""
        for d in ("out", "in"):
            rc, text = _run(["netsh", "advfirewall", "firewall", "add", "rule", f"name={rule}", f"dir={d}",
                             "action=block", f"program={path}", "enable=yes", "profile=any"])
            if rc != 0:
                ok_all, msg = False, text.strip()[:160]
        return ok_all, msg

    def fw_orphans(self):
        """Names of our own firewall rules that exist right now (read-only; works without administrator rights)."""
        rc, text = _run(["netsh", "advfirewall", "firewall", "show", "rule", "name=all", "dir=out"], timeout=25)
        names = set()
        for line in text.splitlines():
            m = re.match(r"\s*(?:Rule Name|Regelname|Nom de la r\S+gle)\s*:\s*(\S.*)$", line)
            if m and m.group(1).strip().startswith(RULE_PREFIX):
                names.add(m.group(1).strip())
        return sorted(names)

    def fw_delete(self, rule):
        rc, text = _run(["netsh", "advfirewall", "firewall", "delete", "rule", f"name={rule}"])
        gone = rc == 0 or "no rules match" in text.lower()
        return gone, text.strip()[:160]

    # ---- services ----
    def svc_running(self, name):
        rc, text = _run(["sc", "query", name], timeout=10)
        if rc != 0:
            return None                                                    # does not exist / no permission
        return "RUNNING" in text

    def svc_stop(self, name):
        rc, text = _run(["sc", "stop", name], timeout=15)
        for _ in range(20):
            time.sleep(0.4)
            if self.svc_running(name) is False:
                return True, ""
        return False, text.strip()[:160]

    def svc_start(self, name):
        if self.svc_running(name):
            return True, ""
        rc, text = _run(["sc", "start", name], timeout=15)
        for _ in range(15):
            if self.svc_running(name):
                return True, ""
            time.sleep(0.4)
        return False, text.strip()[:160]


# --------------------------------------------------------------------------
# the controller
# --------------------------------------------------------------------------
class PlusUltra:
    def __init__(self, get_settings, backend=None, state_file=STATE_FILE, spawn_watchdog=True):
        self.get_settings = get_settings
        self.state_file = state_file
        self.spawn_watchdog = spawn_watchdog
        self.lock = threading.RLock()
        self.state = None                 # live state while active
        self.t0 = 0.0
        self.last_report = None
        try:
            self.b = backend or WinBackend()
            self.supported = True
        except Exception as e:                                             # noqa: BLE001 - not Windows, etc.
            self.b, self.supported = None, False
            log(f"Plus Ultra unavailable: {e}")
        atexit.register(self._atexit)

    # ---- settings / info ----
    def cfg(self):
        try:
            return merged_settings(self.get_settings())
        except Exception:                                                  # noqa: BLE001
            return merged_settings(None)

    @property
    def active(self):
        return self.state is not None

    def elapsed(self):
        return (time.time() - self.t0) if self.active else 0.0

    def is_admin(self):
        return bool(self.supported and self.b.is_admin())

    # ---- scanning ----
    def _protected_pids(self, procs):
        me = os.getpid()
        by = {p["pid"]: p for p in procs}
        prot = {me}
        x, guard = me, 0                                   # everything this app was launched from
        while x in by and guard < 30:
            x, guard = by[x]["ppid"], guard + 1
            if x in by and x not in prot:
                prot.add(x)
        kids = {}
        for p in procs:
            kids.setdefault(p["ppid"], []).append(p["pid"])
        stack = [me]                                       # everything this app started (yt-dlp, ffmpeg, ...)
        while stack:
            for c in kids.get(stack.pop(), []):
                if c not in prot:
                    prot.add(c)
                    stack.append(c)
        return prot

    def scan(self, cfg=None):
        """Programs that Plus Ultra WOULD silence: [{name, pids, path, group, net, checked}].
        cfg lets the settings page try out choices that are not saved yet."""
        if not self.supported:
            return []
        cfg = merged_settings(cfg) if cfg is not None else self.cfg()
        procs = self.b.list_processes()
        prot_pids = self._protected_pids(procs)
        never = set(cfg["never"])
        try:
            netp = self.b.net_pids()
        except Exception:                                                  # noqa: BLE001
            netp = set()
        want = {}
        for g, (label, names) in KNOWN_GROUPS.items():
            if cfg["groups"].get(g):
                for n in names:
                    want[n] = label
        for n in cfg["custom"]:
            want[n] = "Your own list"
        sysroot = os.environ.get("SystemRoot", r"C:\Windows").lower()
        kids = {}
        for p in procs:
            kids.setdefault(p["ppid"], []).append(p)
        rows = {}

        def ok(p):
            n = p["name"].lower()
            return p["pid"] not in prot_pids and n not in PROTECTED and n not in never

        for p in procs:
            n = p["name"].lower()
            if not ok(p):
                continue
            label = want.get(n)
            if label is None and not (cfg["include_other"] and p["pid"] in netp):
                continue
            path, start = self.b.proc_info(p["pid"])
            if path and path.lower().startswith(sysroot + os.sep):
                continue                                   # anything that lives inside Windows is off limits
            r = rows.setdefault(n, {"name": n, "pids": {}, "path": path or "", "group": label or "Using the network",
                                    "net": False, "checked": True})
            r["pids"][p["pid"]] = start
            r["net"] = r["net"] or p["pid"] in netp
            r["path"] = r["path"] or (path or "")
        for r in rows.values():                            # helper processes started by a target (WebView2 etc.)
            stack = list(r["pids"])
            while stack:
                for c in kids.get(stack.pop(), []):
                    if c["pid"] in r["pids"] or not ok(c):
                        continue
                    path, start = self.b.proc_info(c["pid"])
                    if path and path.lower().startswith(sysroot + os.sep):
                        continue
                    r["pids"][c["pid"]] = start
                    r["net"] = r["net"] or c["pid"] in netp
                    stack.append(c["pid"])
        out = sorted(rows.values(), key=lambda r: (not r["net"], r["group"], r["name"]))
        for r in out:
            r["pids"] = dict(r["pids"])
        return out

    # ---- state file ----
    def _save(self):
        try:
            self.state["updated"] = time.time()
            _atomic_write(self.state_file, self.state)
        except OSError as e:
            log(f"could not write state: {e}")

    # ---- engage ----
    def engage(self, names=None):
        """Silence the other programs. Never raises. Returns a report dict."""
        rep = {"ok": False, "suspended": [], "blocked": [], "stopped": [], "failed": [], "notes": []}
        with self.lock:
            if self.active:
                rep.update(ok=True, notes=["already active"])
                return rep
            if not self.supported:
                rep["notes"].append("Plus Ultra needs Windows.")
                return rep
            try:
                cfg = self.cfg()
                admin = self.b.is_admin()
                rows = self.scan()
                if names is not None:
                    keep = {n.lower() for n in names}
                    rows = [r for r in rows if r["name"] in keep]
                self.state = {"version": 1, "app_pid": os.getpid(), "started": time.time(),
                              "suspended": [], "rules": [], "services": []}
                self.t0 = time.time()
                self._save()                                # the file exists BEFORE anything is changed
                if self.spawn_watchdog:
                    self._start_watchdog()
                log(f"engage: method={cfg['method']} fallback={cfg['fallback']} admin={admin} "
                    f"targets={[r['name'] for r in rows]}")

                first = cfg["method"] if cfg["method"] in ("suspend", "firewall") else "suspend"
                chain = [first] + ([m for m in ("suspend", "firewall") if m != first] if cfg["fallback"] else [])
                for r in rows:
                    self._silence(r, chain, admin, rep)
                if cfg["method"] == "services" or cfg["also_services"]:
                    self._stop_services(cfg, admin, rep)
                rep["ok"] = bool(rep["suspended"] or rep["blocked"] or rep["stopped"])
                if not rows:
                    rep["notes"].append("No other network programs were found - nothing to silence.")
            except Exception as e:                           # noqa: BLE001 - whatever happens, put things back
                log(f"engage crashed: {e!r}")
                rep["notes"].append(f"Unexpected problem ({e}); everything was put back.")
                self.release()
                rep["ok"] = False
            self.last_report = rep
            if self.state is not None and not (self.state["suspended"] or self.state["rules"]
                                               or self.state["services"]):
                self._finish_state()                         # nothing changed: leave no state / watchdog behind
            return rep

    def _silence(self, r, chain, admin, rep):
        name = r["name"]
        for m in chain:
            if m == "suspend":
                n_ok, err = 0, ""
                for pid, start in r["pids"].items():
                    self.state["suspended"].append({"pid": pid, "name": name, "start": start})
                    self._save()                              # write-ahead: recorded before it is frozen
                    ok, e = self.b.suspend(pid)
                    if ok:
                        n_ok += 1
                    else:
                        err = e
                        self.state["suspended"] = [x for x in self.state["suspended"] if x["pid"] != pid]
                        self._save()
                if n_ok:
                    rep["suspended"].append(name)
                    if n_ok < len(r["pids"]):
                        rep["notes"].append(f"{name}: {len(r['pids']) - n_ok} helper process(es) could not be frozen")
                    return
                rep["notes"].append(f"{name}: suspend failed ({err or 'unknown'})")
            elif m == "firewall":
                if not admin:
                    rep["notes"].append(f"{name}: firewall needs administrator - skipped")
                    continue
                if not r["path"]:
                    rep["notes"].append(f"{name}: program path unknown - cannot block")
                    continue
                rule = f"{RULE_PREFIX}-{name}-{os.getpid()}"
                self.state["rules"].append(rule)
                self._save()
                ok, e = self.b.fw_block(rule, r["path"])
                if ok:
                    rep["blocked"].append(name)
                    return
                self.b.fw_delete(rule)
                self.state["rules"] = [x for x in self.state["rules"] if x != rule]
                self._save()
                rep["notes"].append(f"{name}: firewall rule failed ({e})")
        rep["failed"].append(name)

    def _stop_services(self, cfg, admin, rep):
        if not admin:
            rep["notes"].append("Windows services: needs administrator - skipped")
            return
        busy = {p["name"].lower() for p in self.b.list_processes()} & {"tiworker.exe", "trustedinstaller.exe",
                                                                         "msiexec.exe", "wusa.exe"}
        if busy:
            rep["notes"].append("Windows services left alone: an update/installer is running (stopping it "
                                "mid-way could damage the install)")
            return
        for svc in cfg["services"]:
            was = self.b.svc_running(svc)
            if not was:
                continue
            self.state["services"].append(svc)
            self._save()
            ok, e = self.b.svc_stop(svc)
            if ok:
                rep["stopped"].append(svc)
            else:
                self.b.svc_start(svc)
                self.state["services"] = [x for x in self.state["services"] if x != svc]
                self._save()
                rep["notes"].append(f"{svc}: could not be stopped ({e})")

    # ---- release ----
    def release(self):
        """Put EVERYTHING back. Safe to call any time, any number of times. Never raises."""
        rep = {"resumed": 0, "unblocked": 0, "restarted": 0, "left": 0, "notes": []}
        with self.lock:
            try:
                st = self.state
                if st is None:
                    st = self._read_state()
                if st:
                    self._undo(st, rep)
            except Exception as e:                           # noqa: BLE001
                log(f"release crashed: {e!r}")
                rep["notes"].append(str(e))
            return rep

    def recover(self):
        """Startup / emergency: undo whatever an earlier run left behind (even after a crash)."""
        rep = {"resumed": 0, "unblocked": 0, "restarted": 0, "left": 0, "notes": []}
        with self.lock:
            st = self._read_state()
            if st:
                self._undo(st, rep)
        return rep

    def sweep_orphans(self):
        """Plus Ultra is OFF but one of its firewall block rules is still there (the app was killed and the state file
        was lost): that rule keeps a program off the network for good. Remove rules that carry our name and that no
        live state file owns. Does nothing while Plus Ultra is active, or when nothing is left over."""
        rep = {"removed": 0, "left": 0, "notes": []}
        with self.lock:
            if not self.supported or self.active:
                return rep
            st = self._read_state() or {}
            owned = set(st.get("rules", []))
            try:
                found = self.b.fw_orphans()
            except Exception as e:                                         # noqa: BLE001
                rep["notes"].append(str(e))
                return rep
            for rule in found:
                if rule in owned:
                    continue                                               # recover() handles those
                ok, _e = self.b.fw_delete(rule)
                rep["removed" if ok else "left"] += 1
            if found:
                log(f"sweep: {rep}")
        return rep

    def _read_state(self):
        try:
            with open(self.state_file, "r", encoding="utf-8") as f:
                st = json.load(f)
            return st if isinstance(st, dict) else None
        except (OSError, ValueError):
            return None

    def _undo(self, st, rep):
        if not self.supported:
            return
        self.state = st
        # 1) network back first (rules), 2) programs next, 3) services last
        for rule in list(st.get("rules", [])):
            ok = False
            for _ in range(3):
                ok, _e = self.b.fw_delete(rule)
                if ok:
                    break
                time.sleep(0.4)
            if ok:
                st["rules"].remove(rule)
                rep["unblocked"] += 1
            self._save()
        try:
            alive = {p["pid"] for p in self.b.list_processes()}
        except Exception:                                                  # noqa: BLE001
            alive = None                                   # cannot tell: try to resume everything
        for item in list(st.get("suspended", [])):
            pid = item.get("pid")
            path, start = self.b.proc_info(pid)
            gone = alive is not None and pid not in alive
            reused = (not gone) and item.get("start") and start and item["start"] != start
            if gone or reused:
                st["suspended"].remove(item)               # already closed (or the number was reused): nothing to do
                continue
            ok = False
            for _ in range(3):
                ok, _e = self.b.resume(pid)
                if ok:
                    break
                time.sleep(0.3)
            if ok:
                st["suspended"].remove(item)
                rep["resumed"] += 1
            self._save()
        for svc in list(st.get("services", [])):
            ok = False
            for _ in range(3):
                ok, _e = self.b.svc_start(svc)
                if ok:
                    break
                time.sleep(0.5)
            if ok:
                st["services"].remove(svc)
                rep["restarted"] += 1
            self._save()
        left = len(st.get("rules", [])) + len(st.get("suspended", [])) + len(st.get("services", []))
        rep["left"] = left
        log(f"undo: {rep}")
        if left == 0:
            self._finish_state()
        else:
            rep["notes"].append(f"{left} item(s) could not be restored yet - will retry (see plus_ultra.log)")

    def _finish_state(self):
        self.state = None
        self.t0 = 0.0
        try:
            os.remove(self.state_file)
        except OSError:
            pass

    def _atexit(self):
        try:
            if self.active:
                self.release()
        except Exception:                                                  # noqa: BLE001
            pass

    # ---- watchdog ----
    def _start_watchdog(self):
        try:
            exe = sys.executable
            if os.name == "nt" and exe.lower().endswith("python.exe"):
                w = exe[:-len("python.exe")] + "pythonw.exe"
                exe = w if os.path.exists(w) else exe
            subprocess.Popen([exe, os.path.abspath(__file__), "--watchdog", str(os.getpid()), self.state_file],
                             creationflags=NOWIN | DETACHED, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, close_fds=True, cwd=APP_DIR)
        except Exception as e:                                             # noqa: BLE001
            log(f"watchdog not started: {e}")


def describe(rep):
    """One short sentence for the status bar."""
    bits = []
    if rep.get("suspended"):
        bits.append(f"froze {len(rep['suspended'])}")
    if rep.get("blocked"):
        bits.append(f"blocked {len(rep['blocked'])}")
    if rep.get("stopped"):
        bits.append(f"paused {len(rep['stopped'])} service(s)")
    head = "PLUS ULTRA - " + (", ".join(bits) if bits else "nothing needed silencing")
    if rep.get("failed"):
        head += f"; {len(rep['failed'])} could not be silenced"
    return head


# --------------------------------------------------------------------------
# stand-alone use:  --restore   /   --watchdog <app pid> <state file>
# --------------------------------------------------------------------------
def _watchdog(app_pid, state_file):
    b = WinBackend()
    pu = PlusUltra(lambda: {}, backend=b, state_file=state_file, spawn_watchdog=False)
    atexit.unregister(pu._atexit)
    while True:
        time.sleep(2.0)
        if not os.path.exists(state_file):
            return                                         # released normally
        if not b.pid_alive(app_pid):
            log("watchdog: the app is gone - restoring everything")
            for _ in range(5):
                pu.recover()
                if not os.path.exists(state_file):
                    return
                time.sleep(2.0)
            return


def main(argv):
    if len(argv) >= 2 and argv[1] == "--watchdog" and len(argv) >= 4:
        _watchdog(int(argv[2]), argv[3])
        return 0
    if len(argv) >= 2 and argv[1] == "--restore":
        pu = PlusUltra(lambda: {}, spawn_watchdog=False)
        rep = pu.recover()
        try:
            rep["unblocked"] += pu.sweep_orphans().get("removed", 0)       # stray rules that no state file owns
        except Exception:                                                  # noqa: BLE001
            pass
        print(f"Restored: {rep['resumed']} program(s) resumed, {rep['unblocked']} firewall rule(s) removed, "
              f"{rep['restarted']} service(s) restarted. Still pending: {rep['left']}.")
        for n in rep["notes"]:
            print(" -", n)
        return 0 if rep["left"] == 0 else 1
    print("Usage: plus_ultra.py --restore")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
