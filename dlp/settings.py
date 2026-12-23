"""Loading and saving settings.json, portable (%APP%) paths and the integration-path refresh."""
import json
import os
import shutil
import subprocess

from dlp.constants import APP_DIR, DEFAULT_SETTINGS, NOWIN, QUEUE_FILE, SETTINGS_FILE, upgrade_look
from dlp.util import load_json, save_json


# --------------------------------------------------------------------------
# paths that survive renaming or moving the app folder
# --------------------------------------------------------------------------
# Everything the app saves that lives INSIDE its own folder (the default Downloads folder, partly downloaded files,
# the queue) is stored as %APP%\... and expanded again when the app starts. Older versions saved full paths; those
# are re-pointed once, using the folder name that was recorded the last time the app ran.
APP_TOKEN = "%APP%"


LEGACY_APP_DIRS = []               # earlier locations of this folder (filled in by load_settings)


def _same_or_inside(path, folder):
    p = os.path.normcase(os.path.normpath(str(path)))
    f = os.path.normcase(os.path.normpath(str(folder))).rstrip("\\/")
    return p == f or p.startswith(f + os.sep)


def to_portable(path):
    """A path inside the app folder becomes %APP%\\...; any other path is returned unchanged."""
    if not path:
        return path
    try:
        if _same_or_inside(path, APP_DIR):
            return APP_TOKEN + os.path.normpath(str(path))[len(os.path.normpath(APP_DIR)):]
    except (TypeError, ValueError):
        pass
    return path


def from_portable(path):
    """Undo to_portable, and re-point a full path that still names an earlier location of the app folder."""
    s = str(path or "")
    if s[:len(APP_TOKEN)].upper() == APP_TOKEN and (len(s) == len(APP_TOKEN) or s[len(APP_TOKEN)] in "\\/"):
        return os.path.normpath(APP_DIR + s[len(APP_TOKEN):])
    for old in LEGACY_APP_DIRS:
        if s and _same_or_inside(s, old):
            return os.path.normpath(APP_DIR + os.path.normpath(s)[len(os.path.normpath(old)):])
    return s


def _guess_old_app_dir(saved_out_dir):
    """Versions before 14 did not record where the app lived. When the saved Downloads folder is gone together with
    its parent, and that parent sat right beside this folder, the folder was renamed in place - that parent is it."""
    try:
        p = os.path.normpath(str(saved_out_dir or ""))
        parent = os.path.dirname(p)
        mine = os.path.normcase(os.path.dirname(os.path.normpath(APP_DIR)))
        if (p and os.path.basename(p).lower() == "downloads" and not os.path.exists(p) and not os.path.exists(parent)
                and os.path.normcase(os.path.dirname(parent)) == mine):
            return parent
    except (TypeError, ValueError, OSError):
        pass
    return ""


def load_settings():
    """settings.json with every path expanded for THIS location of the app folder."""
    raw = load_json(SETTINGS_FILE, {})
    raw = upgrade_look(raw)
    old = raw.get("app_dir")
    if not (isinstance(old, str) and old):
        old = _guess_old_app_dir(raw.get("out_dir"))
    if old and os.path.normcase(os.path.normpath(old)) != os.path.normcase(os.path.normpath(APP_DIR)):
        if os.path.normpath(old) not in LEGACY_APP_DIRS:
            LEGACY_APP_DIRS.append(os.path.normpath(old))
        for name in (SETTINGS_FILE, QUEUE_FILE):              # keep a copy of what the old folder had saved
            try:
                if os.path.exists(name) and not os.path.exists(name + ".before-move"):
                    shutil.copy2(name, name + ".before-move")
            except OSError:
                pass
    s = {**DEFAULT_SETTINGS, **raw}
    s["out_dir"] = from_portable(s.get("out_dir")) or DEFAULT_SETTINGS["out_dir"]
    recent = s.get("recent_dirs")
    s["recent_dirs"] = [from_portable(x) for x in recent if isinstance(x, str)] if isinstance(recent, list) else []
    s["app_dir"] = APP_DIR
    return s


def save_settings(settings):
    """Write settings.json with paths inside the app folder stored in the portable %APP% form."""
    out = dict(settings)
    out["out_dir"] = to_portable(out.get("out_dir"))
    out["recent_dirs"] = [to_portable(x) for x in (out.get("recent_dirs") or []) if isinstance(x, str)]
    out["app_dir"] = APP_DIR
    save_json(SETTINGS_FILE, out)


def refresh_integration_paths():
    """Windows remembers full paths for the desktop shortcut, the browser helper and the windlp:// link. After the
    app folder is renamed or moved those point at nothing. This repairs them (current user only, no admin needed).
    Nothing outside the app folder is created: only existing entries are re-pointed. The one exception is the
    Windows-DLP icon shortcut next to START.bat, inside the app folder.
    Returns a short text about what was done ('' = nothing needed)."""
    if os.name != "nt":
        return ""
    done = []
    try:
        import winreg
    except ImportError:
        return ""
    bi = os.path.join(APP_DIR, "Browser-Integration")
    want_manifest = os.path.normcase(os.path.join(bi, "com.windlp.host.json"))
    want_bridge = os.path.normcase(os.path.join(bi, "bridge.py"))
    want_py = os.path.normcase(os.path.join(APP_DIR, "python", "python.exe"))

    def reg_default(sub):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as k:
                return str(winreg.QueryValueEx(k, "")[0])
        except OSError:
            return None

    hosts = [r"Software\Google\Chrome\NativeMessagingHosts\com.windlp.host",
             r"Software\Microsoft\Edge\NativeMessagingHosts\com.windlp.host",
             r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\com.windlp.host"]
    registered = [v for v in (reg_default(h) for h in hosts) if v]
    proto = reg_default(r"Software\Classes\windlp\shell\open\command")
    stale = any(os.path.normcase(os.path.normpath(v)) != want_manifest for v in registered)
    if not stale and registered:                       # the manifest file itself names host.bat by full path
        try:
            with open(want_manifest, "r", encoding="utf-8-sig") as f:
                stale = os.path.normcase(os.path.normpath(json.load(f).get("path", ""))) != \
                    os.path.normcase(os.path.join(bi, "host.bat"))
        except (OSError, ValueError):
            stale = True
    if proto and (want_bridge not in os.path.normcase(proto) or want_py not in os.path.normcase(proto)):
        stale = True
    script = os.path.join(bi, "register.ps1")
    if (registered or proto) and stale and os.path.exists(script):
        try:
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script],
                           capture_output=True, timeout=60, creationflags=NOWIN, stdin=subprocess.DEVNULL)
            done.append("browser helper")
        except (OSError, subprocess.SubprocessError):
            pass
    pyw = os.path.join(APP_DIR, "python", "pythonw.exe")
    if os.path.exists(pyw):
        ps = ("$ErrorActionPreference='SilentlyContinue';"
              "$p=[Environment]::GetFolderPath('Desktop')+'\\Windows-DLP.lnk';"
              "if(Test-Path -LiteralPath $p){$s=(New-Object -ComObject WScript.Shell).CreateShortcut($p);"
              "if($s.Arguments -like '*app.py*' -and ($s.Arguments -ne $env:WDLP_ARGS -or $s.IconLocation -ne ($env:WDLP_ICO+',0'))){"
              "$s.TargetPath=$env:WDLP_PYW;$s.Arguments=$env:WDLP_ARGS;$s.WorkingDirectory=$env:WDLP_ROOT;"
              "$s.IconLocation=$env:WDLP_ICO+',0';$s.Save();'fixed'}};"
              "$f=Join-Path $env:WDLP_ROOT 'Windows-DLP.lnk';"
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($f);"
              "$t=Join-Path $env:WDLP_ROOT 'START.bat';"
              "if($s.TargetPath -ne $t){$s.TargetPath=$t;$s.WorkingDirectory=$env:WDLP_ROOT;$s.WindowStyle=7;"
              "$s.IconLocation=$env:WDLP_ICO+',0';$s.Save()}")
        ico = os.path.join(APP_DIR, "assets", "arc-reactor.ico")
        env = dict(os.environ, WDLP_PYW=pyw, WDLP_ROOT=APP_DIR, WDLP_ICO=ico if os.path.exists(ico) else pyw,
                   WDLP_ARGS='"' + os.path.join(APP_DIR, "app.py") + '"')
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                               capture_output=True, text=True, timeout=60, creationflags=NOWIN,
                               stdin=subprocess.DEVNULL, env=env)
            if "fixed" in (r.stdout or ""):
                done.append("desktop shortcut")
        except (OSError, subprocess.SubprocessError):
            pass
    return " and ".join(done)
