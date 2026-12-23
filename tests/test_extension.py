"""The browser extension's selection logic, run with Node (skipped when Node is not installed), plus a syntax check
of every extension script and the manifest."""
import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(ROOT, "Chrome-Extension")
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node.js is not installed - the extension logic tests are skipped")
class ExtensionLogic(unittest.TestCase):
    def test_selection_logic(self):
        r = subprocess.run([NODE, os.path.join(ROOT, "tests", "ext_logic.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("extension tests passed", r.stdout)

    def test_every_script_has_valid_syntax(self):
        for name in ("common.js", "background.js", "content.js", "popup.js"):
            r = subprocess.run([NODE, "--check", os.path.join(EXT, name)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, f"{name}: {r.stderr}")


class Manifest(unittest.TestCase):
    def test_manifest_is_valid_and_versioned(self):
        with open(os.path.join(EXT, "manifest.json"), encoding="utf-8") as f:
            m = json.load(f)
        self.assertEqual(m["manifest_version"], 3)
        self.assertEqual(m["version"], "1.2.0")                 # bumped so the browser reloads the new popup

    def test_popup_loads_the_shared_logic_before_its_own_script(self):
        with open(os.path.join(EXT, "popup.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertLess(html.index("common.js"), html.index("popup.js"))
        self.assertIn('id="multi"', html)


if __name__ == "__main__":
    unittest.main()
