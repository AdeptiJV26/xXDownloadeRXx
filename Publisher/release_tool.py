r"""
Windows-DLP release tool - for the person who PUBLISHES updates (you), not for people who only use the app.

  python release_tool.py keygen
      Makes your private signing key (kept OUTSIDE the app folder, in your user profile) and writes the matching
      public key into ..\update-config.json. Do this once. Never share or upload the private key.

  python release_tool.py manifest
      Rewrites integrity-manifest.json: the SHA-256 of every program file. Verify-Installer.bat compares the files on a PC
      with it. "release" does this by itself; run it by hand after you edit any program file (Pin-Components.bat does).

  python release_tool.py release 14.1 https://example.com/windlp/ [--notes "What changed"] [--needs-install]
      Checks that app.py says it is version 14.1, packs the program files into dist\Windows-DLP-14.1.zip, and writes
      dist\manifest.json plus dist\manifest.json.sig (the signature). Upload those three files to the address you gave.
      People using this app need  update-config.json  to contain  manifest_url = <that address>manifest.json
      and your public key (step 1 does the key; you set manifest_url once, then give them that file or the folder).

Standard library only. Run it with the app's private Python:  ..\python\python.exe release_tool.py ...
"""
import base64
import json
import math
import os
import re
import secrets
import sys
import zipfile
import hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
sys.path.insert(0, APP_DIR)
import appupdate as AU                                   # same allow-list and RSA encoding as the app uses

KEY_DIR = os.path.join(os.path.expanduser("~"), ".windlp-signing")
KEY_FILE = os.path.join(KEY_DIR, "key.json")
BITS = 3072

_SMALL = [p for p in range(3, 2000, 2) if all(p % q for q in range(3, int(p ** 0.5) + 1, 2))]


def _is_prime(n, rounds=40):
    if n < 2:
        return False
    for p in [2] + _SMALL:
        if n == p:
            return True
        if n % p == 0:
            return False
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for _ in range(rounds):
        a = secrets.randbelow(n - 3) + 2
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits):
    while True:
        c = secrets.randbits(bits) | (1 << (bits - 1)) | (1 << (bits - 2)) | 1
        if _is_prime(c):
            return c


def keygen():
    if os.path.exists(KEY_FILE):
        raise SystemExit(f"A signing key already exists: {KEY_FILE}\nDelete it only if you really want new keys "
                         "(everyone would then need the new public key).")
    print(f"Making a {BITS}-bit signing key - this can take a minute...")
    e = 65537
    while True:
        p, q = _prime(BITS // 2), _prime(BITS // 2)
        if p == q or math.gcd(e, p - 1) != 1 or math.gcd(e, q - 1) != 1:
            continue
        n = p * q
        if n.bit_length() == BITS:
            break
    d = pow(e, -1, (p - 1) * (q - 1) // math.gcd(p - 1, q - 1))
    os.makedirs(KEY_DIR, exist_ok=True)
    with open(KEY_FILE, "w", encoding="utf-8") as f:
        json.dump({"n": format(n, "x"), "e": e, "d": format(d, "x")}, f)
    try:
        os.chmod(KEY_FILE, 0o600)
    except OSError:
        pass
    cfg_path = os.path.join(APP_DIR, AU.CONFIG_NAME)
    cfg = AU._read_json(cfg_path, {}) or {}
    cfg["public_key"] = {"n": format(n, "x"), "e": e}
    cfg.setdefault("manifest_url", "")
    AU._write_json(cfg_path, cfg)
    print(f"Private key saved to {KEY_FILE}  (back it up; never upload it).")
    print(f"Public key written to {cfg_path}.")


def _load_key():
    k = AU._read_json(KEY_FILE)
    if not isinstance(k, dict):
        raise SystemExit("No signing key yet. Run:  release_tool.py keygen")
    return int(k["n"], 16), int(k["e"]), int(k["d"], 16)


def sign(message, key):
    n, _e, d = key
    k = (n.bit_length() + 7) // 8
    em = int.from_bytes(AU._emsa(message, k), "big")
    return pow(em, d, n).to_bytes(k, "big")


def app_version():
    with open(os.path.join(APP_DIR, "dlp", "constants.py"), "r", encoding="utf-8") as f:
        m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', f.read(), re.M)
    return m.group(1) if m else ""


INTEGRITY_NAME = "integrity-manifest.json"


def build_integrity_manifest(app_dir=APP_DIR, write=True):
    """The list Verify-Installer.bat checks: every file the updater manages (AU._wanted), with size and SHA-256.
    Files made on the PC itself (update-config.json, settings, caches, the manifest) are not in it."""
    files = []
    for dirpath, dirs, names in os.walk(app_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for fn in sorted(names):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, app_dir).replace(os.sep, "/")
            if rel == INTEGRITY_NAME or not AU._wanted(rel):
                continue
            with open(full, "rb") as f:
                data = f.read()
            files.append({"path": rel, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
    files.sort(key=lambda e: e["path"])
    path = os.path.join(app_dir, INTEGRITY_NAME)
    old = AU._read_json(path, {}) or {}
    manifest = {"schema": 1, "app_version": app_version(), "source_url": old.get("source_url", ""),
                "files": files}
    if write:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(manifest, f, indent=2)
            f.write("\n")
    return manifest


def release(version, base_url, notes="", needs_install=False):
    if app_version() != version:
        raise SystemExit(f"dlp/constants.py says version {app_version() or '?'} but you asked for {version}.\n"
                         "Change APP_VERSION in dlp\\constants.py first, so the update does not offer itself again and again.")
    if not base_url.startswith("https://"):
        raise SystemExit("The address must start with https://")
    if not base_url.endswith("/"):
        base_url += "/"
    n = len(build_integrity_manifest()["files"])
    print(f"integrity-manifest.json refreshed ({n} files).")
    key = _load_key()
    out = os.path.join(HERE, "dist")
    os.makedirs(out, exist_ok=True)
    name = f"Windows-DLP-{version}.zip"
    zpath = os.path.join(out, name)
    count = 0
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for dirpath, dirs, files in os.walk(APP_DIR):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "python", "bin", "Downloads", "browser-queue",
                                                    "Publisher", AU.BACKUP_DIR, AU.STAGE_DIR, "_tmp", "_stage")]
            for fn in files:
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, APP_DIR).replace(os.sep, "/")
                if AU._wanted(rel):
                    z.write(full, "Windows-DLP/" + rel)
                    count += 1
    data = open(zpath, "rb").read()
    manifest = {"version": version, "url": name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
                "notes": notes, "needs_install": bool(needs_install)}
    raw = json.dumps(manifest, indent=2).encode("utf-8")
    with open(os.path.join(out, "manifest.json"), "wb") as f:
        f.write(raw)
    with open(os.path.join(out, "manifest.json.sig"), "wb") as f:
        f.write(base64.b64encode(sign(raw, key)))
    pub = {"n": format(key[0], "x"), "e": key[1]}
    assert AU.rsa_verify(raw, base64.b64decode(open(os.path.join(out, "manifest.json.sig"), "rb").read()), pub)
    print(f"Packed {count} files -> {zpath}")
    print("Upload these three files to " + base_url + " :")
    print("   Windows-DLP-%s.zip, manifest.json, manifest.json.sig" % version)
    print(f'Users need manifest_url = "{base_url}manifest.json" in their update-config.json.')


def main(argv):
    if len(argv) >= 2 and argv[1] == "keygen":
        keygen()
    elif len(argv) >= 2 and argv[1] == "manifest":
        m = build_integrity_manifest()
        print(f"{INTEGRITY_NAME} written: {len(m['files'])} files, version {m['app_version']}.")
    elif len(argv) >= 4 and argv[1] == "release":
        notes, needs = "", False
        rest = argv[4:]
        while rest:
            if rest[0] == "--notes" and len(rest) > 1:
                notes, rest = rest[1], rest[2:]
            elif rest[0] == "--needs-install":
                needs, rest = True, rest[1:]
            else:
                raise SystemExit("Unknown option: " + rest[0])
        release(argv[2], argv[3], notes, needs)
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv)
