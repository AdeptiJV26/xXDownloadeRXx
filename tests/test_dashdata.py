"""The Dashboard's numbers: ranges, bar sizes, per-site totals, top-N folding, legacy data and comparisons."""
import csv
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta

from dlp import dashdata as D
from dlp.usage import empty_bucket

NOW = datetime(2026, 11, 25, 15, 30)          # a Wednesday
MB = 1024 * 1024


def bucket(sites=None, counts=None, pk=0, k=0, n=None):
    b = empty_bucket()
    b["s"], b["c"] = dict(sites or {}), dict(counts or {})
    b["b"] = sum(b["s"].values())
    b["n"] = sum(b["c"].values()) if n is None else n
    b["pk"], b["k"] = pk, k
    return b


def sample():
    """Known data: 3 sites over 4 days (all inside 'Last 7 days')."""
    return [
        (datetime(2026, 11, 22, 9), bucket({"YouTube": 100 * MB, "Vimeo": 20 * MB}, {"YouTube": 2, "Vimeo": 1}, pk=5 * MB)),
        (datetime(2026, 11, 22, 21), bucket({"YouTube": 50 * MB}, {"YouTube": 1})),
        (datetime(2026, 11, 24, 9), bucket({"X": 80 * MB, "YouTube": 10 * MB}, {"X": 4, "YouTube": 1}, pk=9 * MB, k=2)),
        (datetime(2026, 11, 25, 14), bucket({"X": 40 * MB}, {"X": 2})),
    ]


class Dates(unittest.TestCase):
    def test_parse_date_formats(self):
        for text in ("2026-11-24", "2026/11/24", "24.11.2026", " 2026-11-24 "):
            self.assertEqual(D.parse_date(text), date(2026, 11, 24), text)

    def test_parse_date_rejects_nonsense_with_a_readable_message(self):
        for text in ("", "abc", "2026-13-01", "2026-02-30"):
            with self.assertRaises(ValueError) as cm:
                D.parse_date(text)
            self.assertIn("year-month-day", str(cm.exception))

    def test_add_months_clamps_the_day(self):
        self.assertEqual(D.add_months(datetime(2026, 1, 31), 1), datetime(2026, 2, 28))
        self.assertEqual(D.add_months(datetime(2026, 12, 15), 1), datetime(2027, 1, 15))
        self.assertEqual(D.add_months(datetime(2026, 1, 15), -1), datetime(2025, 12, 15))


class Ranges(unittest.TestCase):
    def test_last_24_hours_ends_with_the_current_hour(self):
        s, e = D.resolve_range("Last 24 hours", NOW)
        self.assertEqual(e, datetime(2026, 11, 25, 16))
        self.assertEqual(e - s, timedelta(hours=24))

    def test_rolling_days_include_today(self):
        s, e = D.resolve_range("Last 7 days", NOW)
        self.assertEqual((s, e), (datetime(2026, 11, 19), datetime(2026, 11, 26)))

    def test_offset_steps_back_by_the_window_length(self):
        s0, e0 = D.resolve_range("Last 7 days", NOW, 0)
        s1, e1 = D.resolve_range("Last 7 days", NOW, 1)
        self.assertEqual(e1, s0)
        self.assertEqual(e1 - s1, timedelta(days=7))

    def test_this_month_and_previous(self):
        self.assertEqual(D.resolve_range("This month", NOW), (datetime(2026, 11, 1), datetime(2026, 12, 1)))
        self.assertEqual(D.resolve_range("This month", NOW, 1), (datetime(2026, 10, 1), datetime(2026, 11, 1)))

    def test_this_year(self):
        self.assertEqual(D.resolve_range("This year", NOW), (datetime(2026, 1, 1), datetime(2027, 1, 1)))

    def test_all_time_starts_at_the_first_data(self):
        s, e = D.resolve_range("All time", NOW, earliest=datetime(2026, 8, 3, 5))
        self.assertEqual((s, e), (datetime(2026, 8, 3), datetime(2026, 11, 26)))

    def test_custom_is_inclusive_of_the_last_day(self):
        s, e = D.resolve_range("Custom", NOW, custom=("2026-11-01", "2026-11-10"))
        self.assertEqual((s, e), (datetime(2026, 11, 1), datetime(2026, 11, 11)))

    def test_custom_dates_in_the_wrong_order_are_swapped(self):
        s, e = D.resolve_range("Custom", NOW, custom=("2026-11-10", "2026-11-01"))
        self.assertEqual(s, datetime(2026, 11, 1))

    def test_custom_range_limit(self):
        with self.assertRaises(ValueError):
            D.resolve_range("Custom", NOW, custom=("2000-01-01", "2026-11-01"))

    def test_previous_range_is_the_window_before(self):
        s, e = D.resolve_range("Last 7 days", NOW)
        self.assertEqual(D.previous_range("Last 7 days", s, e, NOW), (s - timedelta(days=7), s))

    def test_previous_month_is_compared_over_the_same_elapsed_time(self):
        s, e = D.resolve_range("This month", NOW)
        ps, pe = D.previous_range("This month", s, e, NOW)
        self.assertEqual(ps, datetime(2026, 10, 1))
        self.assertEqual(pe - ps, datetime(2026, 11, 25, 16) - s)

    def test_all_time_has_nothing_to_compare_with(self):
        self.assertIsNone(D.previous_range("All time", datetime(2026, 1, 1), NOW, NOW))


class Grain(unittest.TestCase):
    def test_auto_choices(self):
        day = datetime(2026, 11, 1)
        self.assertEqual(D.pick_grain(day, day + timedelta(hours=24))[0], "hour")
        self.assertEqual(D.pick_grain(day, day + timedelta(days=30))[0], "day")
        self.assertEqual(D.pick_grain(day, day + timedelta(days=150))[0], "week")
        self.assertEqual(D.pick_grain(day, day + timedelta(days=365))[0], "month")

    def test_a_too_fine_choice_is_coarsened_and_reported(self):
        day = datetime(2026, 1, 1)
        g, changed = D.pick_grain(day, day + timedelta(days=90), "Hour")
        self.assertEqual(g, "day")
        self.assertTrue(changed)

    def test_an_ok_choice_is_kept(self):
        day = datetime(2026, 11, 1)
        self.assertEqual(D.pick_grain(day, day + timedelta(days=7), "Day"), ("day", False))

    def test_weeks_start_on_monday(self):
        self.assertEqual(D.floor_period(datetime(2026, 11, 25, 15), "week"), datetime(2026, 11, 23))

    def test_periods_cover_the_range_without_gaps(self):
        ps = D.make_periods(datetime(2026, 11, 1), datetime(2026, 12, 1), "day")
        self.assertEqual(len(ps), 30)
        self.assertTrue(all(b - a == timedelta(days=1) for a, b in zip(ps, ps[1:])))
        months = D.make_periods(datetime(2026, 1, 1), datetime(2027, 1, 1), "month")
        self.assertEqual(len(months), 12)


class Scales(unittest.TestCase):
    def test_nice_scale_covers_the_value_with_round_ticks(self):
        for v, is_bytes in ((7, False), (23, False), (500, True), (3 * MB, True), (1.5 * 1024 ** 3, True)):
            top, ticks = D.nice_scale(v, is_bytes)
            self.assertGreaterEqual(top, v)
            self.assertEqual(ticks[0], 0)
            self.assertAlmostEqual(ticks[-1], top)
            steps = {round(b - a, 6) for a, b in zip(ticks, ticks[1:])}
            self.assertEqual(len(steps), 1, (v, ticks))

    def test_empty_scale_is_usable(self):
        for is_bytes in (True, False):
            top, ticks = D.nice_scale(0, is_bytes)
            self.assertGreater(top, 0)
            self.assertGreaterEqual(len(ticks), 2)

    def test_counts_use_whole_numbers(self):
        _top, ticks = D.nice_scale(3, False)
        self.assertTrue(all(float(t).is_integer() for t in ticks))

    def test_axis_labels(self):
        self.assertEqual(D.fmt_axis(0, True), "0")
        self.assertEqual(D.fmt_axis(250 * MB, True), "250 MB")
        self.assertEqual(D.fmt_axis(1024 ** 3, True), "1 GB")
        self.assertEqual(D.fmt_axis(1.5 * 1024 ** 3, True), "1.5 GB")
        self.assertEqual(D.fmt_axis(5, False), "5")

    def test_pct_change(self):
        self.assertEqual(D.pct_change(150, 100), 50.0)
        self.assertEqual(D.pct_change(50, 100), -50.0)
        self.assertIsNone(D.pct_change(5, 0))
        self.assertIsNone(D.pct_change(5, None))


class Build(unittest.TestCase):
    def dash(self, **kw):
        args = dict(mode="Last 7 days", grain="Auto", metric="Data size", top_n=6, now=NOW)
        args.update(kw)
        return D.build_dashboard(sample(), **args)

    def test_totals_match_the_data(self):
        d = self.dash()
        self.assertEqual(d["kpi"]["bytes"], 300 * MB)
        self.assertEqual(d["kpi"]["downloads"], 11)
        self.assertEqual(d["kpi"]["skipped"], 2)
        self.assertEqual(d["total"], 300 * MB)

    def test_period_values_add_up_to_the_total(self):
        for metric in D.METRICS:
            d = self.dash(metric=metric)
            self.assertEqual(sum(p["value"] for p in d["periods"]), d["total"], metric)
            for p in d["periods"]:
                self.assertEqual(sum(v for _n, v in p["seg"]), p["value"], (metric, p["start"]))

    def test_sites_are_ranked_by_the_chosen_metric(self):
        by_data = [s["name"] for s in self.dash()["sites"]]
        by_count = [s["name"] for s in self.dash(metric="Downloads")["sites"]]
        self.assertEqual(by_data, ["YouTube", "X", "Vimeo"])         # 160 / 120 / 20 MB
        self.assertEqual(by_count, ["X", "YouTube", "Vimeo"])        # 6 / 4 / 1 downloads

    def test_shares_add_up_to_one(self):
        d = self.dash()
        self.assertAlmostEqual(sum(s["share"] for s in d["sites"]), 1.0)

    def test_top_n_folds_the_rest_into_other_sites(self):
        d = self.dash(top_n=1)
        self.assertEqual([s["name"] for s in d["sites"]], ["YouTube", D.OTHER])
        other = d["sites"][1]
        self.assertEqual(other["bytes"], 140 * MB)                   # X + Vimeo
        self.assertEqual(other["color"], -1)
        self.assertEqual(sum(p["value"] for p in d["periods"]), d["total"])

    def test_colour_index_follows_the_whole_history_not_the_range(self):
        rank = D.site_rank(sample())
        self.assertEqual(rank, {"YouTube": 0, "X": 1, "Vimeo": 2})
        narrow = D.build_dashboard(sample(), "Custom", "Day", "Data size", 6, NOW, custom=("2026-11-24", "2026-11-25"))
        self.assertEqual({s["name"]: s["color"] for s in narrow["sites"]}["X"], 1)

    def test_daily_bars_and_labels(self):
        d = self.dash()
        self.assertEqual(d["grain"], "day")
        self.assertEqual([p["label"] for p in d["periods"]], ["19", "20", "21", "22", "23", "24", "25"])
        self.assertEqual(d["periods"][3]["value"], 170 * MB)

    def test_future_periods_are_marked(self):
        d = D.build_dashboard(sample(), "This month", "Auto", "Data size", 6, NOW)
        flags = {p["start"].day: p["future"] for p in d["periods"]}
        self.assertFalse(flags[25])
        self.assertTrue(flags[26])

    def test_heat_map_files_hours_under_the_right_weekday(self):
        d = self.dash()
        sunday, tuesday, wednesday = 6, 1, 2                          # 22 Nov = Sunday, 24 = Tuesday, 25 = Wednesday
        self.assertEqual(d["heat"][sunday][9], 120 * MB)
        self.assertEqual(d["heat"][sunday][21], 50 * MB)
        self.assertEqual(d["heat"][tuesday][9], 90 * MB)
        self.assertEqual(d["heat"][wednesday][14], 40 * MB)
        self.assertEqual(d["heat_max"], 120 * MB)

    def test_kpis(self):
        k = self.dash()["kpi"]
        self.assertEqual(k["top_site"], "YouTube")
        self.assertAlmostEqual(k["top_share"], 160 / 300)
        self.assertEqual(k["peak_speed"], 9 * MB)
        self.assertEqual(k["peak_hour"], datetime(2026, 11, 22, 9))
        self.assertEqual(k["active_days"], 3)
        self.assertEqual(k["elapsed_days"], 7)
        self.assertEqual(k["best_day"], (date(2026, 11, 22), 170 * MB))
        self.assertEqual(k["avg_per_active_day"], 100 * MB)

    def test_comparison_with_the_period_before(self):
        snap = sample() + [(datetime(2026, 11, 15, 10), bucket({"YouTube": 150 * MB}, {"YouTube": 5}))]
        d = D.build_dashboard(snap, "Last 7 days", "Auto", "Data size", 6, NOW)
        self.assertAlmostEqual(d["kpi"]["bytes_delta"], 100.0)        # 300 MB now vs 150 MB before
        self.assertAlmostEqual(d["kpi"]["downloads_delta"], (11 - 5) * 100 / 5)
        self.assertTrue(d["prev_window"])

    def test_comparison_can_be_switched_off_and_is_absent_for_all_time(self):
        self.assertIsNone(self.dash(compare=False)["kpi"]["bytes_delta"])
        self.assertIsNone(self.dash(mode="All time")["kpi"]["bytes_delta"])

    def test_nothing_in_range(self):
        d = D.build_dashboard(sample(), "Last 24 hours", "Auto", "Data size", 6, NOW + timedelta(days=60))
        self.assertFalse(d["has_data"])
        self.assertEqual((d["total"], d["sites"], d["kpi"]["top_site"]), (0, [], ""))

    def test_no_history_at_all(self):
        for mode in D.RANGE_MODES:
            d = D.build_dashboard([], mode, "Auto", "Data size", 6, NOW, custom=("2026-11-01", "2026-11-05"))
            self.assertFalse(d["has_data"], mode)
            self.assertTrue(d["periods"], mode)

    def test_offset_window_moves_back(self):
        snap = sample()
        now_view = D.build_dashboard(snap, "Last 7 days", offset=0, now=NOW)
        back = D.build_dashboard(snap, "Last 7 days", offset=1, now=NOW)
        self.assertGreater(now_view["total"], 0)
        self.assertEqual(back["total"], 0)
        self.assertTrue(back["can_shift"])
        self.assertFalse(D.build_dashboard(snap, "All time", now=NOW)["can_shift"])

    def test_every_range_grain_metric_builds(self):
        for mode in D.RANGE_MODES:
            for grain in D.GRAINS:
                for metric in D.METRICS:
                    d = D.build_dashboard(sample(), mode, grain, metric, 6, NOW, custom=("2026-11-01", "2026-11-30"))
                    self.assertLessEqual(len(d["periods"]), D.MAX_BARS, (mode, grain))


class LegacyData(unittest.TestCase):
    """Hours saved before per-site counts existed: only 'n' (finished) and 's' (bytes per site) are there."""

    def test_single_site_hour_is_attributed_to_that_site(self):
        b = bucket({"YouTube": MB}, {}, n=3)
        self.assertEqual(D.site_counts(b), {"YouTube": 3})

    def test_ambiguous_hour_goes_to_unknown(self):
        b = bucket({"YouTube": MB, "Vimeo": MB}, {}, n=3)
        self.assertEqual(D.site_counts(b), {D.UNKNOWN: 3})

    def test_partly_counted_hour_keeps_what_is_known(self):
        b = bucket({"YouTube": MB}, {"YouTube": 1}, n=3)
        self.assertEqual(D.site_counts(b), {"YouTube": 1, D.UNKNOWN: 2})

    def test_downloads_view_shows_unknown_in_grey_and_flags_missing_counts(self):
        legacy = [(datetime(2026, 11, 24, 9), bucket({"A": MB, "B": MB}, {}, n=4))]
        d = D.build_dashboard(legacy, "Last 7 days", "Auto", "Downloads", 6, NOW)
        self.assertEqual([s["name"] for s in d["sites"]], [D.UNKNOWN])
        self.assertEqual(d["sites"][0]["color"], -1)
        self.assertTrue(d["counts_missing"])
        self.assertEqual(d["total"], 4)

    def test_data_view_is_unaffected(self):
        legacy = [(datetime(2026, 11, 24, 9), bucket({"A": MB, "B": 2 * MB}, {}, n=4))]
        d = D.build_dashboard(legacy, "Last 7 days", "Auto", "Data size", 6, NOW)
        self.assertEqual([s["name"] for s in d["sites"]], ["B", "A"])
        self.assertTrue(d["by_bytes"])


class Export(unittest.TestCase):
    def test_csv_has_one_row_per_bar_and_one_column_per_site(self):
        d = D.build_dashboard(sample(), "Last 7 days", "Auto", "Data size", 6, NOW)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "d.csv")
            self.assertEqual(D.export_csv(d, path), 7)
            with open(path, encoding="utf-8-sig") as f:
                rows = list(csv.reader(f))
        self.assertEqual(rows[0][:3], ["period_start", "total_bytes", "total_downloads"])
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0][3:], ["YouTube (bytes)", "X (bytes)", "Vimeo (bytes)"])
        day22 = next(r for r in rows if r[0].startswith("2026-11-22"))
        self.assertEqual(int(day22[3]), 150 * MB)                    # YouTube on the 22nd


if __name__ == "__main__":
    unittest.main()
