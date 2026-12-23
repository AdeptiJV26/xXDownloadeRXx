"""The app-side rule that keeps a manifest from being downloaded together with the video it belongs to, and the
helper passing the link kind through."""
import importlib.util
import os
import sys
import unittest

from dlp.bridgefilter import drop_redundant_streams

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def item(url, kind=""):
    return {"url": url, "kind": kind}


class Filter(unittest.TestCase):
    def test_the_reported_case(self):
        batch = [item("https://youtu.be/x", "page"), item("a.m3u8", "stream"), item("b.mpd", "stream")]
        kept, dropped = drop_redundant_streams(batch)
        self.assertEqual([i["url"] for i in kept], ["https://youtu.be/x"])
        self.assertEqual(len(dropped), 2)

    def test_media_and_embed_also_cover_their_manifests(self):
        for kind in ("media", "embed"):
            kept, dropped = drop_redundant_streams([item("v", kind), item("m.m3u8", "stream")])
            self.assertEqual((len(kept), len(dropped)), (1, 1), kind)

    def test_manifests_alone_are_kept(self):
        kept, dropped = drop_redundant_streams([item("a.m3u8", "stream"), item("b.mpd", "stream")])
        self.assertEqual((len(kept), dropped), (2, []))

    def test_unknown_site_page_does_not_remove_a_manifest(self):
        kept, dropped = drop_redundant_streams([item("p", "webpage"), item("a.m3u8", "stream")])
        self.assertEqual((len(kept), dropped), (2, []))

    def test_links_without_a_kind_are_never_touched(self):
        batch = [item("p"), item("a.m3u8"), item("b.m3u8", "stream")]
        kept, dropped = drop_redundant_streams(batch)
        self.assertEqual((len(kept), dropped), (3, []))

    def test_links_and_tabs_are_never_touched(self):
        batch = [item("a", "link"), item("b", "tab"), item("c.m3u8", "stream")]
        self.assertEqual(len(drop_redundant_streams(batch)[0]), 3)

    def test_order_is_kept_and_input_unchanged(self):
        batch = [item("1", "stream"), item("2", "media"), item("3", "stream"), item("4", "page")]
        kept, _ = drop_redundant_streams(batch)
        self.assertEqual([i["url"] for i in kept], ["2", "4"])
        self.assertEqual(len(batch), 4)

    def test_empty(self):
        self.assertEqual(drop_redundant_streams([]), ([], []))


class Helper(unittest.TestCase):
    """Browser-Integration/bridge.py is the program the browser starts; it must pass the kind along."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, ROOT)
        spec = importlib.util.spec_from_file_location("bridge_helper", os.path.join(ROOT, "Browser-Integration", "bridge.py"))
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)

    def test_kind_is_passed_through_and_unknown_kinds_are_blanked(self):
        items, rejected = self.mod.clean_items([
            {"url": "https://www.youtube.com/watch?v=a", "kind": "page"},
            {"url": "https://cdn.example.com/a.m3u8", "kind": "stream"},
            {"url": "https://cdn.example.com/b.mp4", "kind": "<script>"},
            {"url": "https://cdn.example.com/c.mp4"},
        ])
        self.assertEqual(rejected, 0)
        self.assertEqual([i["kind"] for i in items], ["page", "stream", "", ""])

    def test_bad_links_are_still_refused(self):
        items, rejected = self.mod.clean_items([{"url": "file:///c:/x.mp4", "kind": "page"}, {"url": "javascript:alert(1)"}])
        self.assertEqual((items, rejected), ([], 2))


if __name__ == "__main__":
    unittest.main()
