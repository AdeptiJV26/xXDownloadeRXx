"""Guards for the installer package: progress window, integrity checker and the manifest that feeds it."""
import hashlib
import importlib.util
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import appupdate as AU  # noqa: E402


def _read(name):
    with open(os.path.join(ROOT, name), "rb") as f:
        return f.read()


def _load_release_tool():
    spec = importlib.util.spec_from_file_location("release_tool", os.path.join(ROOT, "Publisher", "release_tool.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _strip_ps(src):
    """Drop comments, strings and here-strings so only the code structure is left."""
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if src.startswith("@'", i) or src.startswith('@"', i):
            j = src.index(src[i + 1] + "@", i + 2)
            i = j + 2
            continue
        if src.startswith("<#", i):
            i = src.index("#>", i) + 2
            continue
        if c == "#":
            while i < n and src[i] != "\n":
                i += 1
            continue
        if c in "'\"":
            i += 1
            while src[i] != c or (c == "'" and src[i + 1:i + 2] == "'"):
                i += 2 if (c == "'" and src[i] == "'") or src[i] == "`" else 1
            i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


class ManifestTests(unittest.TestCase):
    def test_manifest_is_current(self):
        rt = _load_release_tool()
        fresh = {e["path"]: (e["sha256"], e["size"]) for e in rt.build_integrity_manifest(write=False)["files"]}
        with open(os.path.join(ROOT, "integrity-manifest.json"), encoding="utf-8") as f:
            shipped = {e["path"]: (e["sha256"], e["size"]) for e in json.load(f)["files"]}
        self.assertEqual(
            fresh, shipped,
            "integrity-manifest.json is out of date - run: python Publisher\\release_tool.py manifest")

    def test_manifest_covers_installer_and_checker(self):
        with open(os.path.join(ROOT, "integrity-manifest.json"), encoding="utf-8") as f:
            paths = {e["path"] for e in json.load(f)["files"]}
        for need in ("INSTALL.bat", "install-helpers.ps1", "install-ui.ps1", "components.json", "START.bat",
                     "Verify-Installer.bat", "verify-installer.ps1"):
            self.assertIn(need, paths)
        self.assertNotIn("integrity-manifest.json", paths)
        self.assertNotIn("update-config.json", paths)   # edited on the PC
        for p in paths:
            self.assertTrue(re.fullmatch(r"[A-Za-z0-9_.\- ]+(/[A-Za-z0-9_.\- ]+)*", p), p)
            self.assertFalse(p.startswith("/") or ".." in p.split("/"))

    def test_hashes_are_real(self):
        with open(os.path.join(ROOT, "integrity-manifest.json"), encoding="utf-8") as f:
            for e in json.load(f)["files"]:
                data = _read(e["path"])
                self.assertEqual(hashlib.sha256(data).hexdigest(), e["sha256"], e["path"])
                self.assertEqual(len(data), e["size"], e["path"])

    def test_updater_ships_the_new_files(self):
        for name in ("install-ui.ps1", "Verify-Installer.bat", "verify-installer.ps1", "integrity-manifest.json"):
            self.assertTrue(AU._wanted(name), name)


class BatchTests(unittest.TestCase):
    def _check_bat(self, name):
        raw = _read(name).decode("utf-8")
        self.assertNotIn("\n", raw.replace("\r\n", ""), name + " must use CRLF line endings")
        labels = set()
        for m in re.finditer(r"^:([A-Za-z0-9_]+)\s*$", raw, re.M):
            self.assertNotIn(m.group(1).lower(), labels, "duplicate label " + m.group(1))
            labels.add(m.group(1).lower())
        for line in raw.split("\r\n"):
            if line.lstrip().lower().startswith("rem "):
                continue
            for m in re.finditer(r"\b(?:goto\s+:?|call\s+:)([A-Za-z0-9_]+)", line, re.I):
                t = m.group(1).lower()
                self.assertTrue(t == "eof" or t in labels, name + ": no label " + t)

    def test_install_bat_labels(self):
        self._check_bat("INSTALL.bat")

    def test_install_bat_still_works_without_the_window(self):
        raw = _read("INSTALL.bat").decode()
        # every window call must be a no-op when UIOK is empty, and the console prompt must remain as the fallback
        self.assertIn(":ask_console", raw)
        self.assertIn("choice /c %~1", raw)
        self.assertIn('if not defined UIOK exit /b 0', raw)
        self.assertNotIn("\n:ui_start\r\nset \"UIOK=1\"", raw)   # UIOK only after the window reported alive
        self.assertLess(raw.index('if exist "%UIDIR%\\alive" goto ui_start_ok'), raw.index('set "UIOK=1"'))

    def test_verify_bat_is_a_single_line_launcher(self):
        raw = _read("Verify-Installer.bat").decode()
        code = [l for l in raw.split("\r\n") if l.strip() and not l.lower().startswith("rem ")]
        self.assertEqual(len(code), 2)           # @echo off + the powershell line
        self.assertTrue(code[1].rstrip().endswith("& exit /b"))
        self.assertIn("verify-installer.ps1", code[1])


class PowerShellTests(unittest.TestCase):
    FILES = ("install-helpers.ps1", "install-ui.ps1", "verify-installer.ps1")

    def test_plain_ascii(self):
        for n in self.FILES:   # Windows PowerShell 5.1 reads BOM-less files as ANSI
            bad = sorted({c for c in _read(n).decode("utf-8") if ord(c) > 127})
            self.assertEqual(bad, [], n)

    def test_balanced(self):
        pairs = {")": "(", "]": "[", "}": "{"}
        for n in self.FILES:
            stack = []
            for ch in _strip_ps(_read(n).decode("utf-8")):
                if ch in "([{":
                    stack.append(ch)
                elif ch in ")]}":
                    self.assertTrue(stack and stack.pop() == pairs[ch], n)
            self.assertEqual(stack, [], n)

    def test_no_case_insensitive_variable_clash(self):
        # $S and $s are the same variable in PowerShell
        for n in self.FILES:
            seen = {}
            for m in re.finditer(r"\$([A-Za-z_][A-Za-z0-9_]*)", _strip_ps(_read(n).decode("utf-8"))):
                seen.setdefault(m.group(1).lower(), set()).add(m.group(1))
            self.assertEqual({k: v for k, v in seen.items() if len(v) > 1}, {}, n)

    def test_window_files_are_referenced(self):
        raw = _read("INSTALL.bat").decode()
        self.assertIn("install-ui.ps1", raw)
        self.assertIn("WDLP_UIDIR", raw)
        self.assertIn("WDLP_UIDIR", _read("install-helpers.ps1").decode())


if __name__ == "__main__":
    unittest.main()
