"""Themes (the Tony Stark default and its one-time upgrade) and the banner / column widgets on a bare Tk root."""
import unittest

from dlp.constants import DEFAULT_SETTINGS, LOOK_REV, upgrade_look
from dlp.ui import theme as T


class ThemeTests(unittest.TestCase):
    def test_tony_stark_is_the_default(self):
        self.assertEqual(T.DEFAULT_THEME, "Tony Stark")
        self.assertEqual(DEFAULT_SETTINGS["theme"], "Tony Stark")
        self.assertEqual(list(T.THEMES)[0], "Tony Stark")

    def test_every_theme_is_complete_and_readable(self):
        for name, theme in T.THEMES.items():
            self.assertTrue(set(T._PAL_KEYS) <= set(theme), name)
            p = T.build_palette(name)
            surfaces = [p["BG"], p["PANEL"], p["FIELD"], p["DEEP"], p["HEAD"], p["HEAD_HI"]]
            for key, need in (("TEXT", 4.5), ("CYAN", 4.5), ("MAGENTA", 3.5), ("RED", 3.5)):
                self.assertGreaterEqual(min(T.contrast_ratio(p[key], s) for s in surfaces), need - 0.01, (name, key))

    def test_unknown_theme_falls_back_to_the_default(self):
        self.assertEqual(T.build_palette("nope")["CYAN"], T.build_palette("Tony Stark")["CYAN"])


class UpgradeLookTests(unittest.TestCase):
    def test_old_default_moves_once(self):
        out = upgrade_look({"theme": "Cyberpunk", "ui_size": 12})
        self.assertEqual((out["theme"], out["look_rev"], out["ui_size"]), ("Tony Stark", LOOK_REV, 12))

    def test_missing_theme_gets_the_new_default(self):
        self.assertEqual(upgrade_look({})["theme"], "Tony Stark")

    def test_a_chosen_theme_is_kept(self):
        self.assertEqual(upgrade_look({"theme": "Nord"})["theme"], "Nord")

    def test_after_the_upgrade_cyberpunk_can_be_chosen_again(self):
        self.assertEqual(upgrade_look({"theme": "Cyberpunk", "look_rev": LOOK_REV})["theme"], "Cyberpunk")

    def test_bad_input_is_harmless(self):
        for bad in (None, [], "x", {"look_rev": "?"}):
            self.assertIsInstance(upgrade_look(bad), dict)


class WidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tkinter as tk
        try:
            cls.root = tk.Tk()
        except tk.TclError:
            raise unittest.SkipTest("no display available")
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def test_banner_idles_and_runs_without_errors(self):
        from dlp.ui.banner import Banner
        b = Banner(self.root)
        b.pack(fill="x")
        self.root.update()
        for mbps, focus in ((None, False), (40.0, False), (900.0, True), (None, True)):
            b.mbps, b.focus_mode = mbps, focus
            for _ in range(8):
                b._last -= 0.05
                b.update()
        self.assertEqual(len(b.coils), b.COILS)
        b.destroy()

    def test_columns_fill_the_table_and_follow_a_resize(self):
        from tkinter import ttk
        from dlp.ui.window.columns import Col, FlexColumns
        cols = (Col("a", "A", 30, 30, "center", True), Col("b", "B", 200, 80, "w"), Col("c", "C", 100, 60, "center"))
        tree = ttk.Treeview(self.root, columns=[c.cid for c in cols], show="headings")
        fc = FlexColumns(tree, cols)
        tree.place(x=0, y=0, width=600, height=100)
        self.root.update()
        self.assertEqual(sum(fc.widths()), tree.winfo_width())
        tree.place(x=0, y=0, width=900, height=100)
        self.root.update()
        self.assertEqual(sum(fc.widths()), tree.winfo_width())
        self.assertEqual(fc.widths()[0], 30)
        self.assertEqual(str(tree.column("c", "anchor")), "center")
        tree.destroy()


if __name__ == "__main__":
    unittest.main()
