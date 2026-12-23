"""The table's flexible column widths: the arithmetic (no screen needed)."""
import unittest

from dlp.ui.window.columns import drag_widths, fit_widths

MINS = [34, 30, 90, 72, 90, 62, 120, 74, 54]
BASE = [34, 30, 240, 104, 220, 84, 230, 78, 56]
FIXED = [0, 1]


class FitWidthsTests(unittest.TestCase):
    def test_always_fills_the_table_exactly(self):
        for total in (700, 878, 958, 1228, 1444, 1594, 2400):
            w = fit_widths(total, BASE, MINS, FIXED)
            self.assertEqual(sum(w), total, total)

    def test_fixed_columns_keep_their_pixels(self):
        w = fit_widths(1600, BASE, MINS, FIXED)
        self.assertEqual(w[:2], [34, 30])

    def test_nobody_goes_below_the_minimum(self):
        for total in (640, 700, 900):
            w = fit_widths(total, BASE, MINS, FIXED)
            self.assertTrue(all(a >= m for a, m in zip(w, MINS)), (total, w))

    def test_grows_in_proportion(self):
        small, big = fit_widths(1000, BASE, MINS, FIXED), fit_widths(2000, BASE, MINS, FIXED)
        self.assertTrue(all(b > s for b, s in zip(big[2:], small[2:])))

    def test_too_narrow_gives_every_column_its_minimum(self):
        self.assertEqual(fit_widths(300, BASE, MINS, FIXED), MINS)


class DragWidthsTests(unittest.TestCase):
    def setUp(self):
        self.before = fit_widths(1228, BASE, MINS, FIXED)

    def _drag(self, col, delta):
        after = list(self.before)
        after[col] += delta
        return drag_widths(self.before, after, MINS, FIXED)

    def test_widening_takes_from_the_right_and_keeps_the_total(self):
        out = self._drag(2, 60)
        self.assertEqual(sum(out), sum(self.before))
        self.assertEqual(out[2], self.before[2] + 60)
        self.assertTrue(all(o <= b for o, b in zip(out[3:], self.before[3:])))
        self.assertEqual(out[:2], self.before[:2])

    def test_narrowing_gives_to_the_right(self):
        out = self._drag(2, -50)
        self.assertEqual(sum(out), sum(self.before))
        self.assertEqual(out[2], self.before[2] - 50)

    def test_cannot_squeeze_neighbours_below_their_minimum(self):
        out = self._drag(2, 5000)
        self.assertEqual(sum(out), sum(self.before))
        self.assertTrue(all(o >= m for o, m in zip(out, MINS)))

    def test_last_column_borrows_from_the_left(self):
        out = self._drag(8, 20)
        self.assertEqual(sum(out), sum(self.before))
        self.assertGreater(out[8], self.before[8])

    def test_no_change_is_no_change(self):
        self.assertEqual(drag_widths(self.before, list(self.before), MINS, FIXED), self.before)


if __name__ == "__main__":
    unittest.main()
