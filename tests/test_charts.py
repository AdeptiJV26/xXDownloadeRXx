"""The Dashboard charts, drawn onto a recording canvas: nothing outside the canvas, every site visible in its own
colour, sensible text, and no crash on empty or extreme data."""
import unittest
from datetime import datetime, timedelta

from dlp import dashdata as D
from dlp.ui import charts as C
from dlp.usage import empty_bucket
from tests.fake_canvas import FakeCanvas

NOW = datetime(2026, 11, 25, 15, 30)
MB = 1024 * 1024
SITES = ["YouTube", "X", "Vimeo", "TikTok", "Instagram", "Reddit", "Twitch", "SoundCloud", "Dailymotion",
         "Bilibili", "Rumble", "Odysee", "Kick", "Bandcamp"]


def snapshot(sites=SITES, days=40):
    out = []
    for d in range(days):
        for i, name in enumerate(sites):
            if (d + i) % 3 == 0:
                b = empty_bucket()
                b["s"], b["c"] = {name: (i + 1) * 7 * MB}, {name: 1 + i % 3}
                b["b"], b["n"], b["pk"] = (i + 1) * 7 * MB, 1 + i % 3, 2 * MB
                out.append((datetime(2026, 11, 25) - timedelta(days=d, hours=-(8 + i)), b))
    out.sort(key=lambda tb: tb[0])
    return out


def dash(snap=None, **kw):
    a = dict(mode="Last 30 days", grain="Auto", metric="Data size", top_n=6, now=NOW)
    a.update(kw)
    return D.build_dashboard(snap if snap is not None else snapshot(), **a)


class Colours(unittest.TestCase):
    def test_displayed_sites_never_share_a_colour(self):
        for light in (False, True):
            ctx = C.default_ctx(light)
            d = dash(top_n=12)
            colors = C.assign_colors(ctx, d["sites"])
            real = [colors[s["name"]] for s in d["sites"] if s["color"] >= 0]
            self.assertEqual(len(real), len(set(real)), light)

    def test_other_sites_are_neutral(self):
        ctx = C.default_ctx()
        d = dash(top_n=2)
        colors = C.assign_colors(ctx, d["sites"])
        self.assertEqual(colors[D.OTHER], ctx.pal["other"])
        self.assertNotIn(ctx.pal["other"], [colors[s["name"]] for s in d["sites"] if s["name"] != D.OTHER])

    def test_a_site_far_down_the_ranking_still_gets_a_free_colour(self):
        ctx = C.default_ctx()
        sites = [{"name": f"s{i}", "color": 30 + i, "value": 1, "share": 0.1, "bytes": 1, "count": 1} for i in range(5)]
        colors = C.assign_colors(ctx, sites)
        self.assertEqual(len(set(colors.values())), 5)

    def test_palettes_are_distinct_hex_colours(self):
        for pal in (C.SERIES_DARK, C.SERIES_LIGHT):
            self.assertEqual(len(pal), len(set(pal)))
            for c in pal:
                self.assertRegex(c, r"^#[0-9a-f]{6}$")

    def test_mix(self):
        self.assertEqual(C.mix("#000000", "#ffffff", 0.0), "#000000")
        self.assertEqual(C.mix("#000000", "#ffffff", 1.0), "#ffffff")
        self.assertEqual(C.mix("#000000", "#ffffff", 5), "#ffffff")        # clamped


class Drawing(unittest.TestCase):
    SIZES = ((700, 250), (380, 200), (260, 150), (900, 420))

    def draw_all(self, d, w, h, light=False):
        ctx = C.default_ctx(light)
        colors = C.assign_colors(ctx, d["sites"])
        out = {}
        for name, fn in (("timeline", lambda cv: C.draw_timeline(cv, w, h, ctx, d, colors)),
                         ("donut", lambda cv: C.draw_donut(cv, w, h, ctx, d, colors)),
                         ("rank", lambda cv: C.draw_ranking(cv, w, h, ctx, d, colors)),
                         ("heat", lambda cv: C.draw_heatmap(cv, w, h, ctx, d))):
            cv = FakeCanvas(w, h)
            fn(cv)
            out[name] = cv
        return out

    def test_everything_stays_inside_the_canvas(self):
        for mode in D.RANGE_MODES[:-1]:
            for metric in D.METRICS:
                d = dash(mode=mode, metric=metric)
                for w, h in self.SIZES:
                    for name, cv in self.draw_all(d, w, h).items():
                        self.assertEqual(cv.within_bounds(), [], (mode, metric, w, h, name))

    def test_light_and_dark_both_draw(self):
        d = dash()
        for light in (False, True):
            for name, cv in self.draw_all(d, 600, 260, light).items():
                self.assertTrue(cv.items, (light, name))

    def test_timeline_has_one_bar_group_per_period_with_the_site_colours(self):
        d = dash(mode="Last 7 days")
        ctx = C.default_ctx()
        colors = C.assign_colors(ctx, d["sites"])
        cv = FakeCanvas(700, 250)
        lay = C.draw_timeline(cv, 700, 250, ctx, d, colors)
        self.assertEqual(lay["n"], 7)
        fills = {i["opts"].get("fill") for i in cv.of("rect")}
        for s in d["sites"]:
            if s["value"] > 0:
                self.assertIn(colors[s["name"]], fills, s["name"])

    def test_timeline_bar_heights_are_proportional(self):
        d = dash(mode="Last 7 days")
        ctx = C.default_ctx()
        cv = FakeCanvas(700, 250)
        lay = C.draw_timeline(cv, 700, 250, ctx, d, C.assign_colors(ctx, d["sites"]))
        l, t, r, b = lay["plot"]
        top_v = lay["top_v"]
        slot = lay["slot"]
        for i, p in enumerate(d["periods"]):
            if p["value"] <= 0:
                continue
            x0, x1 = l + i * slot, l + (i + 1) * slot
            col = [r_ for r_ in cv.of("rect") if x0 <= r_["args"][0] < x1 and r_["opts"].get("fill") != ctx.pal["grid"]
                   and r_["args"][3] <= b + 0.5 and r_["args"][1] >= t - 0.5 and r_["opts"].get("fill") != ctx.pal["hover"]]
            height = sum(r_["args"][3] - r_["args"][1] for r_ in col)
            self.assertAlmostEqual(height, max(2.0, (b - t) * p["value"] / top_v), delta=1.5, msg=str(p["start"]))

    def test_donut_legend_names_the_sites(self):
        d = dash(mode="Last 7 days")
        texts = " ".join(self.draw_all(d, 380, 220)["donut"].texts())
        for s in d["sites"][:3]:
            self.assertIn(s["name"][:5], texts)

    def test_donut_with_a_single_site_is_a_full_ring(self):
        d = dash(snap=snapshot(["YouTube"]), mode="Last 7 days")
        cv = self.draw_all(d, 380, 220)["donut"]
        self.assertTrue(any(i["kind"] == "oval" for i in cv.items))
        self.assertFalse(cv.of("arc"))

    def test_donut_arcs_sweep_the_whole_circle(self):
        d = dash(mode="Last 30 days")
        cv = self.draw_all(d, 380, 220)["donut"]
        total = sum(-i["opts"]["extent"] for i in cv.of("arc"))
        self.assertAlmostEqual(total, 360.0, delta=3.0)

    def test_ranking_lists_the_biggest_first_and_scales_bars(self):
        d = dash(snap=snapshot(SITES[:5]))                      # no folded "Other sites" bar (it can exceed any site)
        cv = self.draw_all(d, 520, 260)["rank"]
        texts = cv.texts()
        self.assertTrue(texts[0].startswith("1. " + d["sites"][0]["name"][:4]))
        pal = C.default_ctx().pal
        widths = [i["args"][2] - i["args"][0] for i in cv.of("rect") if i["opts"].get("fill") not in (pal["track"],)]
        self.assertEqual(widths, sorted(widths, reverse=True))

    def test_ranking_says_how_many_do_not_fit(self):
        d = dash(top_n=12)
        cv = self.draw_all(d, 520, 90)["rank"]
        self.assertTrue(any(t.startswith("+ ") for t in cv.texts()))

    def test_heatmap_has_every_cell(self):
        d = dash()
        cv = self.draw_all(d, 560, 230)["heat"]
        cells = [i for i in cv.of("rect") if abs((i["args"][2] - i["args"][0]) - (cv.of("rect")[0]["args"][2] - cv.of("rect")[0]["args"][0])) < 0.01]
        self.assertGreaterEqual(len(cells), 168)
        self.assertIn("Mon", cv.texts())
        self.assertIn("21", cv.texts())

    def test_heat_cell_lookup_and_tip(self):
        d = dash()
        ctx = C.default_ctx()
        lay = C.draw_heatmap(FakeCanvas(560, 230), 560, 230, ctx, d)
        self.assertEqual(C.heat_cell(lay, lay["x0"] + 1, lay["y0"] + 1), (0, 0))
        self.assertEqual(C.heat_cell(lay, lay["x0"] + lay["cw"] * 23.5, lay["y0"] + lay["ch"] * 6.5), (6, 23))
        self.assertIsNone(C.heat_cell(lay, 1, 1))
        self.assertIsNone(C.heat_cell(None, 5, 5))
        self.assertIn("Monday", C.heat_tip(d, (0, 9)))
        self.assertEqual(C.heat_tip(d, None), "")


class Hover(unittest.TestCase):
    def test_tip_lists_the_sites_of_a_bar(self):
        d = dash(mode="Last 7 days")
        idx = max(range(len(d["periods"])), key=lambda i: d["periods"][i]["value"])
        tip = C.timeline_tip(d, idx)
        self.assertIn(d["periods"][idx]["title"], tip)
        self.assertIn("MB", tip)

    def test_tip_for_an_empty_and_a_missing_bar(self):
        d = dash(snap=[], mode="Last 7 days")
        self.assertIn("nothing downloaded", C.timeline_tip(d, 0))
        self.assertEqual(C.timeline_tip(d, None), "")
        self.assertEqual(C.timeline_tip(d, 999), "")

    def test_future_bar(self):
        d = dash(mode="This month")
        idx = next(i for i, p in enumerate(d["periods"]) if p["future"])
        self.assertIn("not yet", C.timeline_tip(d, idx))

    def test_highlight_goes_behind_the_bars_and_can_be_cleared(self):
        d = dash(mode="Last 7 days")
        ctx = C.default_ctx()
        cv = FakeCanvas(700, 250)
        lay = C.draw_timeline(cv, 700, 250, ctx, d, C.assign_colors(ctx, d["sites"]))
        C.timeline_hover(cv, ctx, lay, 2)
        self.assertEqual(cv.items[0]["tags"], ("hover",))
        C.timeline_hover(cv, ctx, lay, 3)
        self.assertEqual(len([i for i in cv.items if "hover" in i["tags"]]), 1)
        C.timeline_hover(cv, ctx, lay, None)
        self.assertFalse([i for i in cv.items if "hover" in i["tags"]])


class EdgeCases(unittest.TestCase):
    def test_empty_state(self):
        cv = FakeCanvas(400, 200)
        C.draw_empty(cv, 400, 200, C.default_ctx(), "No downloads in this period", "Pick another range")
        self.assertEqual(cv.texts(), ["No downloads in this period", "Pick another range"])

    def test_charts_survive_no_data(self):
        d = dash(snap=[])
        ctx = C.default_ctx()
        colors = C.assign_colors(ctx, d["sites"])
        for fn in (C.draw_timeline, C.draw_donut, C.draw_ranking):
            fn(FakeCanvas(400, 200), 400, 200, ctx, d, colors)
        C.draw_heatmap(FakeCanvas(400, 200), 400, 200, ctx, d)

    def test_charts_survive_a_tiny_canvas(self):
        d = dash()
        ctx = C.default_ctx()
        colors = C.assign_colors(ctx, d["sites"])
        for w, h in ((50, 40), (120, 60)):
            C.draw_timeline(FakeCanvas(w, h), w, h, ctx, d, colors)
            C.draw_donut(FakeCanvas(w, h), w, h, ctx, d, colors)
            C.draw_ranking(FakeCanvas(w, h), w, h, ctx, d, colors)
            C.draw_heatmap(FakeCanvas(w, h), w, h, ctx, d)

    def test_very_long_site_names_are_shortened(self):
        long = "A" * 80 + ".example.com"
        d = dash(snap=snapshot([long, "YouTube"]), mode="Last 30 days")
        ctx = C.default_ctx()
        cv = FakeCanvas(380, 200)
        C.draw_donut(cv, 380, 200, ctx, d, C.assign_colors(ctx, d["sites"]))
        self.assertTrue(any("\u2026" in t for t in cv.texts()))
        self.assertFalse(any(long in t for t in cv.texts()))

    def test_fit(self):
        ctx = C.default_ctx()
        self.assertEqual(C.fit(ctx, "short", ctx.fonts["s"], 500), "short")
        self.assertEqual(C.fit(ctx, "anything", ctx.fonts["s"], 0), "")
        cut = C.fit(ctx, "a long piece of text", ctx.fonts["s"], 60)
        self.assertTrue(cut.endswith("\u2026"))
        self.assertLessEqual(ctx.measure(cut, ctx.fonts["s"]), 60)

    def test_huge_numbers(self):
        snap = snapshot(["YouTube"], 3)
        snap = [(t, dict(b, b=b["b"] * 10 ** 7, s={"YouTube": b["b"] * 10 ** 7})) for t, b in snap]
        d = dash(snap=snap, mode="Last 7 days")
        cv = FakeCanvas(700, 250)
        ctx = C.default_ctx()
        C.draw_timeline(cv, 700, 250, ctx, d, C.assign_colors(ctx, d["sites"]))
        self.assertEqual(cv.within_bounds(), [])


if __name__ == "__main__":
    unittest.main()


# ====================================================================================== animation
class Easing(unittest.TestCase):
    def test_easing_runs_from_zero_to_one_without_overshoot(self):
        for fn in (C.ease_out, C.ease_in_out):
            self.assertEqual(fn(0), 0)
            self.assertEqual(fn(1), 1)
            vals = [fn(i / 50) for i in range(51)]
            self.assertEqual(vals, sorted(vals))                      # never goes backwards
            self.assertTrue(all(0 <= v <= 1 for v in vals))
            self.assertEqual((fn(-3), fn(7)), (0, 1))                 # clamped

    def test_ease_out_starts_fast_and_ease_in_out_starts_slow(self):
        self.assertGreater(C.ease_out(0.2), 0.4)
        self.assertLess(C.ease_in_out(0.2), 0.1)

    def test_stagger_starts_items_one_after_another_and_all_finish_together(self):
        n = 10
        self.assertEqual(C.stagger(0.0, 0, n), 0)
        first = [C.stagger(0.2, i, n) for i in range(n)]
        self.assertEqual(first, sorted(first, reverse=True))          # earlier items are further along
        self.assertEqual(first[-1], 0)                                # the last one has not started yet
        self.assertTrue(all(C.stagger(1.0, i, n) == 1 for i in range(n)))
        self.assertEqual(C.stagger(0.5, 0, 1), C.ease_out(0.5))       # a single item just eases

    def test_lerp(self):
        self.assertEqual((C.lerp(10, 20, 0), C.lerp(10, 20, 1), C.lerp(10, 20, 0.5)), (10, 20, 15))


class Structure(unittest.TestCase):
    def test_same_structure_ignores_numbers_but_not_shape(self):
        a = dash(mode="Last 7 days")
        self.assertTrue(C.same_structure(a, dash(mode="Last 7 days")))
        self.assertFalse(C.same_structure(a, dash(mode="Last 30 days")))
        self.assertFalse(C.same_structure(a, dash(mode="Last 7 days", metric="Downloads")))
        self.assertFalse(C.same_structure(a, dash(mode="Last 7 days", top_n=2)))
        self.assertFalse(C.same_structure(a, None))
        self.assertFalse(C.same_structure(None, a))

    def test_same_numbers(self):
        a = dash(mode="Last 7 days")
        self.assertTrue(C.same_numbers(a, dash(mode="Last 7 days")))
        more = [(t, dict(b, b=b["b"] * 2, s={k: v * 2 for k, v in b["s"].items()})) for t, b in snapshot()]
        self.assertFalse(C.same_numbers(a, dash(snap=more, mode="Last 7 days")))


def bar_height(cv):
    """Total height of all drawn bar rectangles (the dynamic layer)."""
    return sum(i["args"][3] - i["args"][1] for i in cv.items if "dyn" in i["tags"] and i["opts"].get("outline") == ""
               and (i["args"][3] - i["args"][1]) > 1.5)


class TimelineMotion(unittest.TestCase):
    W, H = 700, 250

    def draw(self, d, prog, prev=None, layers="all", cv=None):
        ctx = C.default_ctx()
        cv = cv or FakeCanvas(self.W, self.H)
        lay = C.draw_timeline(cv, self.W, self.H, ctx, d, C.assign_colors(ctx, d["sites"]), prog, prev, layers)
        return cv, lay

    def test_the_finished_frame_is_the_normal_picture(self):
        d = dash(mode="Last 7 days")
        ctx = C.default_ctx()
        plain = FakeCanvas(self.W, self.H)
        C.draw_timeline(plain, self.W, self.H, ctx, d, C.assign_colors(ctx, d["sites"]))
        done, _ = self.draw(d, 1.0)
        self.assertEqual([(i["kind"], i["args"]) for i in done.items], [(i["kind"], i["args"]) for i in plain.items])

    def test_bars_start_flat_and_grow_to_full_height(self):
        d = dash(mode="Last 7 days")
        heights = [bar_height(self.draw(d, p)[0]) for p in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)]
        self.assertEqual(heights[0], 0)
        self.assertEqual(heights, sorted(heights))
        self.assertGreater(heights[-1], heights[1] * 1.5)

    def test_bars_rise_one_after_another(self):
        d = dash(mode="Last 7 days")
        cv, lay = self.draw(d, 0.25)
        l, _t, _r, _b = lay["plot"]
        per_bar = {}
        for i in cv.items:
            if "dyn" in i["tags"] and (i["args"][3] - i["args"][1]) > 1.5:
                col = int((i["args"][0] - l) // lay["slot"])
                per_bar[col] = per_bar.get(col, 0) + (i["args"][3] - i["args"][1])
        hs = [per_bar.get(c, 0) for c in range(lay["n"])]
        self.assertGreater(hs[0], hs[-1])                                # the first bars lead

    def test_everything_stays_inside_the_canvas_at_every_step(self):
        d = dash(mode="Last 30 days")
        for p in [i / 20 for i in range(21)]:
            self.assertEqual(self.draw(d, p)[0].within_bounds(), [], p)

    def test_update_glides_between_old_and_new_values(self):
        old = dash(mode="Last 7 days")
        bigger = [(t, dict(b, b=b["b"] * 2, s={k: v * 2 for k, v in b["s"].items()},
                           c=dict(b["c"]), k=0)) for t, b in snapshot()]
        new = dash(snap=bigger, mode="Last 7 days")
        self.assertTrue(C.same_structure(old, new))
        # compare in the NEW axis scale: bars should move monotonically from the old height to the new one
        hs = [bar_height(self.draw(new, p, prev=old)[0]) for p in (0.0, 0.25, 0.5, 0.75, 1.0)]
        self.assertEqual(hs, sorted(hs))
        self.assertGreater(hs[0], 0)                                     # starts from the old bars, not from nothing
        self.assertLess(hs[0], hs[-1])
        half = bar_height(self.draw(new, 0.5, prev=old)[0])
        self.assertTrue(hs[0] < half < hs[-1])

    def test_update_to_the_same_numbers_does_not_move(self):
        d = dash(mode="Last 7 days")
        a, b = self.draw(d, 0.0, prev=d)[0], self.draw(d, 1.0, prev=d)[0]
        self.assertAlmostEqual(bar_height(a), bar_height(b), places=6)

    def test_different_structure_ignores_prev_and_grows_in(self):
        a, b = dash(mode="Last 7 days"), dash(mode="Last 30 days")
        cv, _ = self.draw(b, 0.0, prev=a)
        self.assertEqual(bar_height(cv), 0)

    def test_dyn_layer_only_redraws_the_bars(self):
        d = dash(mode="Last 7 days")
        cv, _ = self.draw(d, 0.0)
        static_before = [(i["kind"], i["args"], i["opts"].get("text")) for i in cv.items if "static" in i["tags"]]
        self.assertTrue(static_before)
        for p in (0.3, 0.6):
            self.draw(d, p, layers="dyn", cv=cv)
        static_after = [(i["kind"], i["args"], i["opts"].get("text")) for i in cv.items if "static" in i["tags"]]
        self.assertEqual(static_before, static_after)                    # grid and labels were left alone
        self.assertEqual(len([i for i in cv.items if "dyn" in i["tags"]]),
                         len([i for i in self.draw(d, 0.6)[0].items if "dyn" in i["tags"]]))

    def test_dyn_frame_matches_a_full_frame(self):
        d = dash(mode="Last 7 days")
        cv, _ = self.draw(d, 0.0)
        self.draw(d, 0.5, layers="dyn", cv=cv)
        full, _ = self.draw(d, 0.5)
        key = lambda c: sorted((i["kind"], tuple(round(v, 3) for v in i["args"][:4]), i["opts"].get("fill")) for i in c.items
                               if "dyn" in i["tags"])
        self.assertEqual(key(cv), key(full))

    def test_tiny_values_keep_their_minimum_height_only_when_settled(self):
        snap = [(datetime(2026, 11, 25, 9), dict(empty_bucket(), b=1, n=1, s={"A": 1}, c={"A": 1}))]
        snap.append((datetime(2026, 11, 24, 9), dict(empty_bucket(), b=900 * MB, n=1, s={"A": 900 * MB}, c={"A": 1})))
        d = dash(snap=snap, mode="Last 7 days")
        settled, lay = self.draw(d, 1.0)
        slot = lay["slot"]
        last = [i for i in settled.items if "dyn" in i["tags"] and i["args"][0] >= lay["plot"][0] + 6 * slot]
        self.assertTrue(any(i["args"][3] - i["args"][1] >= 2.0 for i in last))


class OtherChartMotion(unittest.TestCase):
    def pieces(self, fn, d, prog, prev=None, w=420, h=240):
        ctx = C.default_ctx()
        cv = FakeCanvas(w, h)
        fn(cv, w, h, ctx, d, C.assign_colors(ctx, d["sites"]), prog, prev) if fn is not C.draw_heatmap else fn(cv, w, h, ctx, d, prog, prev)
        return cv

    def test_donut_sweeps_round_as_progress_rises(self):
        d = dash(mode="Last 30 days")
        sweeps = [sum(-i["opts"]["extent"] for i in self.pieces(C.draw_donut, d, p).of("arc")) for p in (0, 0.25, 0.5, 0.75, 1)]
        self.assertEqual(sweeps[0], 0)
        self.assertEqual(sweeps, sorted(sweeps))
        self.assertAlmostEqual(sweeps[-1], 360, delta=3)

    def test_donut_total_counts_up(self):
        d = dash(mode="Last 30 days")
        first = self.pieces(C.draw_donut, d, 0.0).texts()
        mid = self.pieces(C.draw_donut, d, 0.5).texts()
        last = self.pieces(C.draw_donut, d, 1.0).texts()
        self.assertIn("0 B", " ".join(first))
        self.assertIn(fmt_size_text(d["total"]), " ".join(last))
        self.assertNotEqual(mid, last)

    def test_donut_update_keeps_a_whole_ring(self):
        old = dash(mode="Last 30 days")
        newer = dash(snap=[(t, dict(b, s={k: v * (3 if k == "YouTube" else 1) for k, v in b["s"].items()},
                                    b=sum(v * (3 if k == "YouTube" else 1) for k, v in b["s"].items())))
                           for t, b in snapshot()], mode="Last 30 days")
        self.assertTrue(C.same_structure(old, newer))
        for p in (0.0, 0.5, 1.0):
            sweep = sum(-i["opts"]["extent"] for i in self.pieces(C.draw_donut, newer, p, prev=old).of("arc"))
            self.assertAlmostEqual(sweep, 360, delta=4, msg=str(p))

    def test_ranking_bars_slide_out_in_order(self):
        d = dash(snap=snapshot(SITES[:5]))
        pal = C.default_ctx().pal

        def widths(p):
            cv = self.pieces(C.draw_ranking, d, p, w=520, h=260)
            return [i["args"][2] - i["args"][0] for i in cv.of("rect") if i["opts"].get("fill") != pal["track"]]
        self.assertEqual(widths(0.0), [])
        w3 = widths(0.3)
        self.assertEqual(w3, sorted(w3, reverse=True))
        self.assertEqual(sum(widths(1.0)) > sum(w3) > 0, True)

    def test_ranking_update_stretches_between_lengths(self):
        old = dash(snap=snapshot(SITES[:5]))
        # YouTube is the smallest site here; 1.5x keeps it the smallest, so the ranking keeps its order
        bump = lambda k, v: int(v * 1.5) if k == "YouTube" else v
        bigger = dash(snap=[(t, dict(b, s={k: bump(k, v) for k, v in b["s"].items()},
                                     b=sum(bump(k, v) for k, v in b["s"].items()))) for t, b in snapshot(SITES[:5])])
        self.assertTrue(C.same_structure(old, bigger))                   # the precondition for a glide
        pal = C.default_ctx().pal

        def widths(p):
            cv = self.pieces(C.draw_ranking, bigger, p, prev=old, w=520, h=260)
            return [i["args"][2] - i["args"][0] for i in cv.of("rect") if i["opts"].get("fill") != pal["track"]]
        start, mid, end = widths(0.0), widths(0.5), widths(1.0)
        self.assertTrue(sum(start) > 0)                                  # begins from the old lengths, not from nothing
        self.assertNotEqual(start, end)
        self.assertNotEqual(start, mid)

    def test_heat_map_lights_up_from_the_left(self):
        d = dash()
        pal = C.default_ctx().pal

        def lit(p):
            cv = self.pieces(C.draw_heatmap, d, p, w=560, h=230)
            cells = [i for i in cv.of("rect") if i["opts"].get("fill") not in (None, "") and
                     abs((i["args"][2] - i["args"][0]) - (cv.of("rect")[0]["args"][2] - cv.of("rect")[0]["args"][0])) < 0.01]
            return [i for i in cells if i["opts"]["fill"] != pal["track"]]
        self.assertEqual(len(lit(0.0)), 0)
        counts = [len(lit(p)) for p in (0.2, 0.5, 0.8, 1.0)]
        self.assertEqual(counts, sorted(counts))
        self.assertGreater(counts[-1], 0)

    def test_every_chart_stays_inside_the_canvas_at_every_step(self):
        d = dash(mode="Last 30 days")
        for fn in (C.draw_donut, C.draw_ranking, C.draw_heatmap):
            for p in [i / 10 for i in range(11)]:
                self.assertEqual(self.pieces(fn, d, p).within_bounds(), [], (fn.__name__, p))

    def test_finished_frame_equals_the_normal_picture(self):
        d = dash(mode="Last 30 days")
        ctx = C.default_ctx()
        colors = C.assign_colors(ctx, d["sites"])
        for fn in (C.draw_donut, C.draw_ranking):
            a, b = FakeCanvas(420, 240), FakeCanvas(420, 240)
            fn(a, 420, 240, ctx, d, colors)
            fn(b, 420, 240, ctx, d, colors, 1.0, None)
            self.assertEqual([(i["kind"], i["args"]) for i in a.items], [(i["kind"], i["args"]) for i in b.items])


def fmt_size_text(n):
    from dlp.util import fmt_size
    return fmt_size(n)


class HoverBox(unittest.TestCase):
    def test_box_covers_one_column(self):
        lay = {"plot": (40, 10, 440, 200), "slot": 20.0, "n": 20}
        self.assertEqual(C.hover_box(lay, 3), (100.0, 10, 120.0, 200))
        self.assertIsNone(C.hover_box(lay, None))
        self.assertIsNone(C.hover_box(lay, 20))
        self.assertIsNone(C.hover_box(None, 1))


class Polish(unittest.TestCase):
    def test_date_markers_under_the_axis_never_overlap(self):
        ctx = C.default_ctx()
        for w in (260, 360, 520, 700, 1000):
            for mode in ("Last 7 days", "Last 30 days", "Last 90 days", "Last 24 hours"):
                d = dash(mode=mode)
                cv = FakeCanvas(w, 200)
                C.draw_timeline(cv, w, 200, ctx, d, C.assign_colors(ctx, d["sites"]))
                row_y = max(i["args"][1] for i in cv.of("text"))
                boxes = sorted((i["args"][0] - ctx.measure(i["opts"]["text"], ctx.fonts["xs"]) / 2,
                                i["args"][0] + ctx.measure(i["opts"]["text"], ctx.fonts["xs"]) / 2)
                               for i in cv.of("text") if i["args"][1] == row_y and i["opts"]["fill"] == ctx.pal["text"])
                for (a0, a1), (b0, b1) in zip(boxes, boxes[1:]):
                    self.assertLessEqual(a1, b0, (w, mode, boxes))

    def test_the_newest_marker_wins_a_collision(self):
        ctx = C.default_ctx()
        d = dash(mode="Last 30 days")
        cv = FakeCanvas(300, 200)
        C.draw_timeline(cv, 300, 200, ctx, d, C.assign_colors(ctx, d["sites"]))
        row_y = max(i["args"][1] for i in cv.of("text"))
        shown = [i["opts"]["text"] for i in cv.of("text") if i["args"][1] == row_y]
        self.assertTrue(shown)
        self.assertIn("Nov 2026", shown)                                  # the month that just started stays

    def test_fit_font_shrinks_instead_of_cutting(self):
        ctx = C.default_ctx()
        base = ("Consolas", 16, "bold")
        self.assertEqual(C.fit_font(ctx, "9 GB", base, 500), base)         # fits: unchanged
        small = C.fit_font(ctx, "111.6 GB", base, 80)
        self.assertLess(small[1], 16)
        self.assertEqual((small[0], small[2]), ("Consolas", "bold"))        # same family and style
        self.assertLessEqual(ctx.measure("111.6 GB", small), 80)
        self.assertEqual(C.fit_font(ctx, "x" * 200, base, 10)[1], 8)        # never below the smallest

    def test_donut_total_is_whole_and_keeps_one_size_while_counting(self):
        d = dash(mode="Last 30 days")
        ctx = C.default_ctx()
        sizes, texts = set(), []
        for p in (0.0, 0.3, 0.7, 1.0):
            cv = FakeCanvas(300, 170)
            C.draw_donut(cv, 300, 170, ctx, d, C.assign_colors(ctx, d["sites"]), p)
            big = next(i for i in cv.of("text") if i["opts"]["font"][2:] == ("bold",) and "total" not in i["opts"]["text"]
                       and i["opts"]["font"][1] >= 8 and i["args"][1] < 100)
            sizes.add(big["opts"]["font"][1])
            texts.append(big["opts"]["text"])
        self.assertEqual(len(sizes), 1, sizes)                              # no jitter
        self.assertFalse(any("\u2026" in t for t in texts), texts)          # never cut off
