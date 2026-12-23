"""
Windows-DLP self-update (standard library only; no window code, so it can be tested on its own).

How it stays safe
  * The update is described by a small JSON "manifest" that is SIGNED by the publisher (RSA-3072 / SHA-256).
    The matching public key lives in update-config.json on the person's PC. A manifest with a missing or wrong
    signature is ignored - so a hacked web server cannot push code, and neither can a man in the middle.
  * The signed manifest holds the SHA-256 and size of the update zip. The zip is accepted only if both match.
  * The zip is unpacked into a staging folder first. Entries with ".." / absolute paths, huge files and anything
    outside the allowed list are rejected; every .py file must compile.
  * Only program files are replaced. settings, presets, the queue, usage history, downloads, python\\ and bin\\
    are never touched (and the old files are kept in update-backup\\ for a one-click rollback).
  * Version numbers must go UP (a signed old manifest cannot be replayed to downgrade).
  * After an update the first starts are on "probation": if the new version crashes on three starts in a row it is
    rolled back automatically.

Nothing here runs unless update-config.json holds a manifest_url and a public key (see README, PUBLISHING UPDATES).
"""
import base64
import hashlib
import hmac
import json
import os
import re
import shutil
import time
import urllib.request
import zipfile
from urllib.parse import urljoin, urlparse

CONFIG_NAME = "update-config.json"
STATE_NAME = "update-state.json"            # last check time, last result
PROBATION_NAME = "update-probation.json"
ROLLED_BACK_NAME = "update-rolledback.json"
INSTALLED_NAME = "update-installed.json"    # one-time "you were updated" note for the next start
BACKUP_DIR = "update-backup"
STAGE_DIR = "_update"
MAX_MANIFEST = 64 * 1024
MAX_ZIP = 120 * 1024 * 1024
MAX_UNPACKED = 300 * 1024 * 1024
MAX_FILE = 150 * 1024 * 1024
MAX_ENTRIES = 3000
KEEP_BACKUPS = 2
PROBATION_STARTS = 3

# What an update may replace. Everything else in the zip is ignored.
ALLOWED_FILES = {
    "app.py", "plus_ultra.py", "urlpolicy.py", "appupdate.py", "components.json", "INSTALL.bat", "START.bat",
    "PLUS-ULTRA-RESTORE.bat", "Pin-Components.bat", "install-helpers.ps1", "README.txt",
    "install-ui.ps1", "Verify-Installer.bat", "verify-installer.ps1", "integrity-manifest.json",
    "Update Logs.txt",
}
ALLOWED_DIRS = ("dlp/", "assets/", "Browser-Integration/", "Chrome-Extension/")
NEVER = {"Browser-Integration/com.windlp.host.json", "Browser-Integration/__pycache__", "dlp/__pycache__",
         "dlp/ui/__pycache__", "dlp/ui/dialogs/__pycache__", "dlp/ui/window/__pycache__"}   # made on the PC itself


class UpdateError(Exception):
    """A problem that can be explained to the person in one sentence."""


# --------------------------------------------------------------------------------------------------------------
# versions
# --------------------------------------------------------------------------------------------------------------
def parse_version(v):
    parts = re.findall(r"\d+", str(v or ""))
    return tuple(int(p) for p in parts[:4]) if parts else (0,)


def is_newer(candidate, current):
    a, b = parse_version(candidate), parse_version(current)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


# --------------------------------------------------------------------------------------------------------------
# RSA PKCS#1 v1.5 + SHA-256 (verification here; signing and key generation are in Publisher\release_tool.py)
# --------------------------------------------------------------------------------------------------------------
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def _emsa(message, k):
    digest = hashlib.sha256(message).digest()
    t = _SHA256_PREFIX + digest
    if k < len(t) + 11:
        raise UpdateError("The signing key is too small.")
    return b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t


def rsa_verify(message, signature, pub):
    """True only for a valid signature of `message` made with the private key that belongs to pub = {n: hex, e: int}."""
    try:
        n, e = int(str(pub["n"]), 16), int(pub["e"])
    except (KeyError, TypeError, ValueError):
        return False
    if n.bit_length() < 2040 or e != 65537 or not isinstance(signature, (bytes, bytearray)):
        return False
    k = (n.bit_length() + 7) // 8
    if len(signature) != k:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, "big")
    try:
        want = _emsa(message, k)
    except UpdateError:
        return False
    return hmac.compare_digest(em, want)


# --------------------------------------------------------------------------------------------------------------
# config + small file helpers
# --------------------------------------------------------------------------------------------------------------
def _read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def load_config(app_dir):
    """(manifest_url, public_key) from update-config.json, or ('', None) when updates are not set up."""
    cfg = _read_json(os.path.join(app_dir, CONFIG_NAME), {})
    if not isinstance(cfg, dict):
        return "", None
    url = str(cfg.get("manifest_url") or "").strip()
    pub = cfg.get("public_key")
    if not url or not isinstance(pub, dict) or not pub.get("n"):
        return "", None
    return url, pub


def _https_only(url, allow_http=False):
    p = urlparse(url)
    ok = p.scheme == "https" or (allow_http and p.scheme in ("http", "https"))
    if not ok or not p.hostname or p.username or p.password:
        raise UpdateError("The update address must be a plain https link.")


def _get(url, max_bytes, timeout=30, allow_http=False, progress=None, cancel=None):
    _https_only(url, allow_http)
    req = urllib.request.Request(url, headers={"User-Agent": "Windows-DLP-updater"})
    out = bytearray()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            total = int(r.headers.get("Content-Length") or 0)
            if total and total > max_bytes:
                raise UpdateError("The update is larger than allowed - refused.")
            while True:
                if cancel is not None and cancel():
                    raise UpdateError("Cancelled.")
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                out += chunk
                if len(out) > max_bytes:
                    raise UpdateError("The update is larger than allowed - refused.")
                if progress:
                    progress(len(out), total)
    except UpdateError:
        raise
    except Exception as e:                                   # noqa: BLE001 - network errors come in many kinds
        raise UpdateError(f"Could not reach the update server ({e.__class__.__name__}: {e}).") from None
    return bytes(out)


# --------------------------------------------------------------------------------------------------------------
# checking for an update
# --------------------------------------------------------------------------------------------------------------
def check(app_dir, current_version, allow_http=False):
    """Returns (status, info). status: 'not_configured', 'up_to_date' or 'available'; raises UpdateError otherwise.
    For 'available', info is the verified manifest with the zip address resolved."""
    url, pub = load_config(app_dir)
    if not url:
        return "not_configured", {}
    raw = _get(url, MAX_MANIFEST, allow_http=allow_http)
    sig_b64 = _get(url + ".sig", 4096, allow_http=allow_http)
    try:
        sig = base64.b64decode(sig_b64.strip(), validate=True)
    except ValueError:
        raise UpdateError("The update signature is not readable - ignored.") from None
    if not rsa_verify(raw, sig, pub):
        raise UpdateError("The update's signature does not match your key - it was NOT used. "
                          "(Wrong server, a tampered file, or the publisher changed keys.)")
    try:
        m = json.loads(raw.decode("utf-8"))
        version = str(m["version"])
        zip_url = urljoin(url, str(m["url"]))
        sha = str(m["sha256"]).lower()
        size = int(m["size"])
    except (KeyError, TypeError, ValueError):
        raise UpdateError("The update description is incomplete - ignored.") from None
    if not re.fullmatch(r"[0-9a-f]{64}", sha) or not (0 < size <= MAX_ZIP):
        raise UpdateError("The update description has an invalid checksum or size - ignored.")
    state = {"checked": time.time(), "seen": version}
    try:
        _write_json(os.path.join(app_dir, STATE_NAME), state)
    except OSError:
        pass
    if not is_newer(version, current_version):
        return "up_to_date", {"version": version}
    return "available", {"version": version, "url": zip_url, "sha256": sha, "size": size,
                         "notes": str(m.get("notes") or "")[:2000], "needs_install": bool(m.get("needs_install"))}


def last_check_age(app_dir):
    """Seconds since the last successful check (a huge number when never checked)."""
    st = _read_json(os.path.join(app_dir, STATE_NAME), {})
    try:
        return max(0.0, time.time() - float(st.get("checked", 0)))
    except (AttributeError, TypeError, ValueError):
        return 1e12


# --------------------------------------------------------------------------------------------------------------
# download + stage
# --------------------------------------------------------------------------------------------------------------
def _clean_member(name):
    """The safe relative path of a zip entry, or None when it must not be unpacked."""
    n = name.replace("\\", "/")
    if not n or n.endswith("/") or n.startswith("/") or re.match(r"^[A-Za-z]:", n) or "\x00" in n:
        return None
    parts = n.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None
    return "/".join(parts)


def _wanted(rel):
    if rel in NEVER or any(rel.startswith(x + "/") for x in NEVER):
        return False
    return rel in ALLOWED_FILES or any(rel.startswith(d) for d in ALLOWED_DIRS)


def download_and_stage(app_dir, info, progress=None, cancel=None, allow_http=False):
    """Download the zip, verify it and unpack the allowed files into _update\\stage. Returns the stage folder."""
    data = _get(info["url"], MAX_ZIP, timeout=60, allow_http=allow_http, progress=progress, cancel=cancel)
    if len(data) != int(info["size"]):
        raise UpdateError("The download has the wrong size - it was NOT used.")
    if hashlib.sha256(data).hexdigest() != info["sha256"]:
        raise UpdateError("The download does not match the signed checksum - it was NOT used.")
    work = os.path.join(app_dir, STAGE_DIR)
    shutil.rmtree(work, ignore_errors=True)
    stage = os.path.join(work, "stage")
    os.makedirs(stage)
    zpath = os.path.join(work, "update.zip")
    with open(zpath, "wb") as f:
        f.write(data)
    try:
        with zipfile.ZipFile(zpath) as z:
            infos = z.infolist()
            if len(infos) > MAX_ENTRIES:
                raise UpdateError("The update archive has too many files - refused.")
            names = [_clean_member(i.filename) for i in infos if not i.is_dir()]
            if any(n is None for n in names):
                raise UpdateError("The update archive contains an unsafe path - refused.")
            tops = {n.split("/", 1)[0] for n in names}
            strip = ""
            if len(tops) == 1 and not any("/" not in n for n in names):      # one wrapper folder: look inside it
                strip = next(iter(tops)) + "/"
            total, count = 0, 0
            for i in infos:
                if i.is_dir():
                    continue
                if (i.external_attr >> 16) & 0o170000 == 0o120000:
                    raise UpdateError("The update archive contains a link - refused.")
                rel = _clean_member(i.filename)
                rel = rel[len(strip):] if strip and rel.startswith(strip) else rel
                if not _wanted(rel):
                    continue
                if i.file_size > MAX_FILE:
                    raise UpdateError("A file in the update is too large - refused.")
                total += i.file_size
                count += 1
                if total > MAX_UNPACKED:
                    raise UpdateError("The update is too large when unpacked - refused.")
                dest = os.path.join(stage, *rel.split("/"))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with z.open(i) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out, 1024 * 1024)
            if not count:
                raise UpdateError("The update archive holds no program files - refused.")
    except zipfile.BadZipFile:
        raise UpdateError("The download is not a valid zip file - it was NOT used.") from None
    if not os.path.isfile(os.path.join(stage, "app.py")):
        raise UpdateError("The update does not contain app.py - refused.")
    for dirpath, _dirs, files in os.walk(stage):                        # every Python file must at least compile
        for fn in files:
            if fn.endswith(".py"):
                path = os.path.join(dirpath, fn)
                try:
                    with open(path, "rb") as f:
                        compile(f.read(), path, "exec")
                except (SyntaxError, ValueError) as e:
                    raise UpdateError(f"{fn} in the update is damaged ({e.__class__.__name__}) - refused.") from None
    return stage


# --------------------------------------------------------------------------------------------------------------
# apply + rollback
# --------------------------------------------------------------------------------------------------------------
def _walk(stage):
    for dirpath, _d, files in os.walk(stage):
        for fn in files:
            full = os.path.join(dirpath, fn)
            yield os.path.relpath(full, stage).replace(os.sep, "/"), full


def apply_stage(app_dir, stage, old_version, new_version):
    """Replace the program files with the staged ones. Old files go to update-backup\\<old version>\\.
    On any error everything is put back. Returns (backup_dir, changed_relative_paths)."""
    backup = os.path.join(app_dir, BACKUP_DIR, f"{re.sub(r'[^0-9A-Za-z._-]', '_', str(old_version))}-{int(time.time())}")
    os.makedirs(backup)
    done, created = [], []
    try:
        for rel, src in sorted(_walk(stage)):
            dest = os.path.join(app_dir, *rel.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            if os.path.isfile(dest):
                with open(dest, "rb") as a, open(src, "rb") as b:
                    if a.read() == b.read():
                        continue                                        # identical: leave it alone
                keep = os.path.join(backup, *rel.split("/"))
                os.makedirs(os.path.dirname(keep), exist_ok=True)
                shutil.copy2(dest, keep)
            else:
                created.append(rel)
            tmp = dest + ".new"
            shutil.copy2(src, tmp)
            os.replace(tmp, dest)
            done.append(rel)
    except Exception as e:                                               # noqa: BLE001 - undo, then report
        _restore(app_dir, backup, done, created)
        raise UpdateError(f"Could not install the update ({e.__class__.__name__}: {e}). Nothing was changed.") from None
    _write_json(os.path.join(backup, "backup.json"), {"from": str(old_version), "to": str(new_version),
                                                      "files": done, "created": created, "time": time.time()})
    _prune_backups(app_dir)
    return backup, done


def _restore(app_dir, backup, done, created):
    for rel in reversed(done):
        dest = os.path.join(app_dir, *rel.split("/"))
        saved = os.path.join(backup, *rel.split("/"))
        try:
            if rel in created:
                os.remove(dest)
            elif os.path.isfile(saved):
                shutil.copy2(saved, dest + ".old")
                os.replace(dest + ".old", dest)
        except OSError:
            pass


def _prune_backups(app_dir):
    root = os.path.join(app_dir, BACKUP_DIR)
    try:
        dirs = sorted((d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))),
                      key=lambda d: os.path.getmtime(os.path.join(root, d)), reverse=True)
    except OSError:
        return
    for d in dirs[KEEP_BACKUPS:]:
        shutil.rmtree(os.path.join(root, d), ignore_errors=True)


def latest_backup(app_dir):
    """The newest backup folder that can be rolled back to, or ''."""
    root = os.path.join(app_dir, BACKUP_DIR)
    try:
        dirs = [os.path.join(root, d) for d in os.listdir(root) if os.path.isfile(os.path.join(root, d, "backup.json"))]
    except OSError:
        return ""
    return max(dirs, key=os.path.getmtime) if dirs else ""


def rollback(app_dir, backup=None):
    """Put the files of the newest (or the given) backup back. Returns the version restored, or '' if none."""
    backup = backup or latest_backup(app_dir)
    meta = _read_json(os.path.join(backup, "backup.json")) if backup else None
    if not isinstance(meta, dict):
        return ""
    for rel in meta.get("files", []):
        dest = os.path.join(app_dir, *rel.split("/"))
        saved = os.path.join(backup, *rel.split("/"))
        try:
            if rel in meta.get("created", []):
                if os.path.exists(dest):
                    os.remove(dest)
            elif os.path.isfile(saved):
                shutil.copy2(saved, dest + ".old")
                os.replace(dest + ".old", dest)
        except OSError:
            pass
    shutil.rmtree(backup, ignore_errors=True)
    return str(meta.get("from", ""))


# --------------------------------------------------------------------------------------------------------------
# probation: an update that cannot even start is rolled back by itself
# --------------------------------------------------------------------------------------------------------------
def begin_probation(app_dir, old_version, new_version, backup):
    _write_json(os.path.join(app_dir, PROBATION_NAME),
                {"from": str(old_version), "to": str(new_version), "backup": backup, "starts": 0, "time": time.time()})


def clear_probation(app_dir):
    try:
        os.remove(os.path.join(app_dir, PROBATION_NAME))
    except OSError:
        pass


def startup_guard(app_dir):
    """Call at the very top of app.py. Counts this start; on the third start in a row that never reached a stable
    window the update is rolled back. Returns the restored version when a rollback happened (the caller must then
    start the app again), else ''."""
    path = os.path.join(app_dir, PROBATION_NAME)
    p = _read_json(path)
    if not isinstance(p, dict):
        return ""
    p["starts"] = int(p.get("starts", 0)) + 1
    if p["starts"] < PROBATION_STARTS:
        try:
            _write_json(path, p)
        except OSError:
            pass
        return ""
    restored = rollback(app_dir, p.get("backup") or None)
    clear_probation(app_dir)
    try:
        _write_json(os.path.join(app_dir, ROLLED_BACK_NAME), {"bad": p.get("to"), "restored": restored, "time": time.time()})
    except OSError:
        pass
    return restored or ""


def take_rollback_notice(app_dir):
    """The one-time message about an automatic rollback (and forget it)."""
    path = os.path.join(app_dir, ROLLED_BACK_NAME)
    n = _read_json(path)
    if isinstance(n, dict):
        try:
            os.remove(path)
        except OSError:
            pass
        return n
    return None


def file_digest(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return ""
