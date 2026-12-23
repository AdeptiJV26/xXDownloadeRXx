"""The bandwidth history: counting, saving, loading old files, and the report maths."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta

from dlp import usage as U

MB = 1024 * 1024


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "usage.json")
        self.log = U.UsageLog(path=self.path)

    def tearDown(self):
        self.dir.cleanup()


class Counting(Base):
    def test_add_files_bytes_under_the_hour_and_site(self):
        t = datetime(2026, 11, 20, 14, 35)
        self.log.add(5 * MB, "YouTube", when=t)
        self.log.add(3 * MB, "Vimeo", when=t)
        b = self.log.hour(t)
        self.assertEqual(b["b"], 8 * MB)
        self.assertEqual(b["s"], {"YouTube": 5 * MB, "Vimeo": 3 * MB})
        self.assertEqual(self.log.total, 8 * MB)

    def test_zero_and_negative_are_ignored(self):
        self.log.add(0, "X")
        self.log.add(-5, "X")
        self.assertEqual(self.log.total, 0)
        self.assertEqual(self.log.snapshot(), [])

    def test_finished_downloads_are_counted_per_site(self):
        t = datetime(2026, 11, 20, 9)
        self.log.note_done("YouTube", when=t)
        self.log.note_done("YouTube", when=t)
        self.log.note_done("Vimeo", when=t)
        b = self.log.hour(t)
        self.assertEqual((b["n"], b["c"]), (3, {"YouTube": 2, "Vimeo": 1}))

    def test_skipped_duplicates(self):
        t = datetime(2026, 11, 20, 9)
        self.log.note_skipped("YouTube", 4, when=t)
        self.log.note_skipped("YouTube", 0, when=t)
        self.assertEqual(self.log.hour(t)["k"], 4)

    def test_peak_speed_keeps_the_highest(self):
        t = datetime(2026, 11, 20, 9)
        for v in (100, 900, 400):
            self.log.note_speed(v, when=t)
        self.assertEqual(self.log.hour(t)["pk"], 900)

    def test_rev_moves_on_every_change(self):
        r = self.log.rev
        self.log.add(10, "X")
        self.assertGreater(self.log.rev, r)

    def test_hour_returns_a_copy(self):
        t = datetime(2026, 11, 20, 9)
        self.log.add(10, "X", when=t)
        self.log.hour(t)["s"]["X"] = 999
        self.assertEqual(self.log.hour(t)["s"]["X"], 10)


class Snapshot(Base):
    def test_sorted_oldest_first_and_independent(self):
        late, early = datetime(2026, 11, 20, 18), datetime(2026, 11, 2, 3)
        self.log.add(1, "A", when=late)
        self.log.add(2, "B", when=early)
        snap = self.log.snapshot()
        self.assertEqual([t for t, _ in snap], [early, late])
        snap[0][1]["s"]["B"] = 12345
        self.assertEqual(self.log.hour(early)["s"]["B"], 2)


class SaveAndLoad(Base):
    def test_round_trip_keeps_every_field(self):
        t = datetime.now().replace(minute=0, second=0, microsecond=0)
        self.log.add(7 * MB, "YouTube", when=t)
        self.log.note_done("YouTube", when=t)
        self.log.note_skipped("YouTube", 2, when=t)
        self.log.note_speed(3 * MB, when=t)
        self.log.save(force=True)
        again = U.UsageLog(path=self.path)
        self.assertEqual(again.hour(t), self.log.hour(t))
        self.assertEqual(again.total, 7 * MB)

    def test_a_file_from_before_per_site_counts_still_loads(self):
        key = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%dT10")
        with open(self.path, "w") as f:
            json.dump({"version": 1, "since": "2026-01-01", "total": 500,
                       "hours": {key: {"b": 500, "pk": 9, "n": 2, "s": {"YouTube": 500}}}}, f)
        log = U.UsageLog(path=self.path)
        (t, b), = log.snapshot()
        self.assertEqual((b["b"], b["n"], b["c"], b["k"]), (500, 2, {}, 0))

    def test_a_damaged_file_is_set_aside_not_fatal(self):
        with open(self.path, "w") as f:
            f.write("{ this is not json")
        log = U.UsageLog(path=self.path)
        self.assertEqual(log.snapshot(), [])
        self.assertTrue(os.path.exists(self.path + ".bad"))

    def test_bad_hour_keys_are_dropped(self):
        with open(self.path, "w") as f:
            json.dump({"hours": {"garbage": {"b": 1}, "2026-11-01T05": {"b": 4}}}, f)
        self.assertEqual(len(U.UsageLog(path=self.path).snapshot()), 1)

    def test_old_hours_are_pruned_on_save(self):
        log = U.UsageLog(path=self.path, keep_days=30)
        log.add(5, "X", when=datetime.now() - timedelta(days=90))
        log.add(5, "X")
        log.save(force=True)
        self.assertEqual(len(log.snapshot()), 1)
        self.assertEqual(log.total, 10)                       # the all-time total survives the pruning

    def test_reset(self):
        self.log.add(5, "X")
        self.log.reset()
        self.assertEqual((self.log.total, self.log.snapshot()), (0, []))

    def test_csv_export_has_the_new_columns(self):
        t = datetime(2026, 11, 20, 9)
        self.log.add(2 * MB, "YouTube", when=t)
        self.log.note_done("YouTube", when=t)
        out = os.path.join(self.dir.name, "x.csv")
        self.assertEqual(self.log.export_csv(out), 1)
        with open(out, encoding="utf-8-sig") as f:
            text = f.read()
        self.assertIn("downloads_per_site", text)
        self.assertIn("YouTube=1", text)


class Report(Base):
    NOW = datetime(2026, 11, 20, 15, 30)

    def test_last_24_hours_lists_24_hours_and_sums(self):
        self.log.add(10 * MB, "A", when=self.NOW - timedelta(hours=3))
        self.log.add(5 * MB, "B", when=self.NOW - timedelta(hours=30))      # outside the window
        rep = U.build_report(self.log, "Last 24 hours", self.NOW)
        self.assertEqual(len(rep["bars"]), 24)
        self.assertEqual(rep["total"], 10 * MB)

    def test_last_7_days_has_one_row_per_day(self):
        rep = U.build_report(self.log, "Last 7 days", self.NOW)
        self.assertEqual(len(rep["rows"]), 7)

    def test_merge_buckets_adds_everything(self):
        a = U.empty_bucket(); a.update(b=1, n=1, s={"X": 1}, c={"X": 1}, k=1, pk=5)
        b = U.empty_bucket(); b.update(b=2, n=2, s={"X": 1, "Y": 1}, c={"Y": 2}, k=3, pk=9)
        m = U.merge_buckets([a, b])
        self.assertEqual((m["b"], m["n"], m["k"], m["pk"]), (3, 3, 4, 9))
        self.assertEqual((m["s"], m["c"]), ({"X": 2, "Y": 1}, {"X": 1, "Y": 2}))


class Scale(unittest.TestCase):
    def test_nice_max_is_a_round_number_above(self):
        for v in (1, 17, 999, 12345, 5 * MB, 3 * 1024 ** 3):
            top = U.nice_max(v)
            self.assertGreaterEqual(top, v)
            self.assertLess(top, v * 10 + 1024)

    def test_chart_layout_bars_stay_inside_the_plot(self):
        bars = [{"b": n * MB} for n in (0, 3, 9, 1)]
        lay = U.chart_layout(bars, 600, 240)
        l, t, r, b = lay["plot"]
        for x0, y0, x1, y1 in lay["rects"]:
            self.assertGreaterEqual(x0, l - 1)
            self.assertLessEqual(x1, r + 1)
            self.assertGreaterEqual(y0, t - 1)
            self.assertLessEqual(y1, b + 1)


if __name__ == "__main__":
    unittest.main()
