"""Builds and drives the real Dashboard / tab / archive widget code against a fake tkinter (no screen needed).
It runs in its own process on a temporary copy of the app so nothing leaks and no files are written next to app.py."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class WidgetSmoke(unittest.TestCase):
    def test_dashboard_tabs_archive_and_whole_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(os.path.join(ROOT, "dlp"), os.path.join(tmp, "dlp"),
                            ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copy(os.path.join(ROOT, "urlpolicy.py"), tmp)          # the app's link rules (the bridge needs them)
            env = dict(os.environ, WINDLP_ROOT=tmp, PYTHONDONTWRITEBYTECODE="1")
            r = subprocess.run([sys.executable, os.path.join(ROOT, "tests", "widget_smoke.py")], env=env,
                               capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-800:] + "\n" + r.stderr[-1500:])
        for marker in ("dashboard widget OK", "dashboard animation OK", "tabs OK", "archive controls OK", "whole window OK", "bridge OK", "WIDGET SMOKE OK"):
            self.assertIn(marker, r.stdout)


if __name__ == "__main__":
    unittest.main()
