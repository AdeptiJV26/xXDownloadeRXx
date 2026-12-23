"""Housekeeping: the package structure, the layering rule (logic never needs tkinter) and the self-updater."""
import glob
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGIC = ["dlp.constants", "dlp.util", "dlp.args", "dlp.process", "dlp.folders", "dlp.settings", "dlp.disk",
         "dlp.sites", "dlp.formats", "dlp.probe", "dlp.diagnostics", "dlp.usage", "dlp.job", "dlp.archive", "dlp.log",
         "dlp.dashdata", "dlp.ui.charts"]


def run_py(code, **env):
    e = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **env)
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=e, capture_output=True, text=True, timeout=60)


class Layering(unittest.TestCase):
    def test_every_python_file_compiles(self):
        files = glob.glob(os.path.join(ROOT, "dlp", "**", "*.py"), recursive=True) + [os.path.join(ROOT, "app.py")]
        self.assertGreater(len(files), 40)
        for f in files:
            with open(f, encoding="utf-8") as fh:
                compile(fh.read(), f, "exec")

    def test_logic_modules_import_without_tkinter(self):
        code = ("import sys, importlib\n"
                "sys.modules['tkinter'] = None\n"            # makes 'import tkinter' fail
                f"[importlib.import_module(m) for m in {LOGIC!r}]\n"
                "print('ok')")
        r = run_py(code)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "ok"), r.stderr[-600:])

    def test_the_launcher_stays_small(self):
        with open(os.path.join(ROOT, "app.py"), encoding="utf-8") as f:
            self.assertLess(len(f.read().splitlines()), 60)

    def test_no_module_is_huge(self):
        for f in glob.glob(os.path.join(ROOT, "dlp", "**", "*.py"), recursive=True):
            with open(f, encoding="utf-8") as fh:
                n = len(fh.read().splitlines())
            self.assertLess(n, 700, f"{os.path.relpath(f, ROOT)} has {n} lines - split it")

    def test_every_package_folder_has_an_init(self):
        for d, _dirs, files in os.walk(os.path.join(ROOT, "dlp")):
            if "__pycache__" in d:
                continue
            if any(f.endswith(".py") for f in files):
                self.assertIn("__init__.py", files, d)

    def test_app_version_is_defined_once_in_constants(self):
        from dlp.constants import APP_VERSION
        self.assertRegex(APP_VERSION, r"^\d+(\.\d+)*$")


class Updater(unittest.TestCase):
    """A self-update replaces only files its allow-list names. If dlp/ is missing from it, an update would skip the
    program code and break the app - so every shipped file must be covered."""

    def setUp(self):
        sys.path.insert(0, ROOT)
        import appupdate
        self.AU = appupdate

    def test_all_package_files_are_updatable(self):
        for f in glob.glob(os.path.join(ROOT, "dlp", "**", "*.py"), recursive=True):
            rel = os.path.relpath(f, ROOT).replace(os.sep, "/")
            self.assertTrue(self.AU._wanted(rel), rel)

    def test_caches_and_user_data_are_never_updated(self):
        for rel in ("dlp/__pycache__/x.pyc", "dlp/ui/__pycache__/y.pyc", "settings.json", "queue.json",
                    "download-archive.txt", "usage.json", "app.log"):
            self.assertFalse(self.AU._wanted(rel), rel)

    def test_release_tool_reads_the_version_from_constants(self):
        sys.path.insert(0, os.path.join(ROOT, "Publisher"))
        import release_tool
        from dlp.constants import APP_VERSION
        self.assertEqual(release_tool.app_version(), APP_VERSION)


if __name__ == "__main__":
    unittest.main()
