"""Quality options and parsing of yt-dlp's info JSON (the part that breaks when yt-dlp changes its output)."""
import unittest

from dlp import formats as F

INFO = {"title": "T", "duration": 125, "formats": [
    {"format_id": "137", "height": 1080, "vcodec": "avc1", "acodec": "none", "filesize": 50_000_000, "ext": "mp4"},
    {"format_id": "140", "vcodec": "none", "acodec": "mp4a", "abr": 128, "filesize": 2_000_000, "ext": "m4a"},
    {"format_id": "22", "height": 720, "vcodec": "avc1", "acodec": "mp4a", "filesize": 20_000_000, "ext": "mp4"},
]}


class Options(unittest.TestCase):
    def test_video_options_start_with_highest(self):
        opts = F.video_options([2160, 1080, 720])
        self.assertEqual(opts[0]["label"], "Highest possible")
        self.assertEqual([o["res"] for o in opts[1:]], [2160, 1080, 720])

    def test_audio_options_have_bitrates(self):
        opts = F.audio_options()
        self.assertIsNone(opts[0]["abr"])
        self.assertTrue(all(o["abr"] for o in opts[1:]))


class ApplyQuality(unittest.TestCase):
    BASE = ["-f", "bv*+ba/b", "--merge-output-format", "mp4"]

    def test_no_quality_changes_nothing(self):
        self.assertEqual(F.apply_quality(list(self.BASE), None), self.BASE)

    def test_video_height_adds_a_sort(self):
        out = F.apply_quality(list(self.BASE), {"kind": "video", "res": 1080, "label": "1080p"})
        self.assertIn("-S", out)
        self.assertIn("res:1080", out[out.index("-S") + 1])

    def test_audio_bitrate_sets_quality(self):
        out = F.apply_quality(["-x", "--audio-format", "mp3"], {"kind": "audio", "abr": 320, "label": "320 kbps"})
        self.assertEqual(out[out.index("--audio-quality") + 1], "320K")

    def test_quality_short(self):
        self.assertEqual(F.quality_short({"kind": "video", "res": 2160, "label": "2160p"}), "2160p")
        self.assertEqual(F.quality_short({"kind": "audio", "abr": 320, "label": "320 kbps"}), "320k")


class ParseInfo(unittest.TestCase):
    def test_video_info(self):
        (item,) = F.parse_info("https://youtu.be/x", INFO, "video")
        self.assertEqual(item["title"], "T")
        self.assertEqual(item["duration"], 125)
        self.assertEqual([o["res"] for o in item["opts"]], [None, 1080, 720])

    def test_video_size_estimates_add_audio(self):
        (item,) = F.parse_info("https://youtu.be/x", INFO, "video")
        self.assertEqual(item["opts"][1]["est"], 52_000_000)          # 1080p video + the audio track
        self.assertEqual(item["opts"][2]["est"], 20_000_000)          # 720p already contains sound

    def test_audio_info(self):
        (item,) = F.parse_info("https://youtu.be/x", INFO, "audio")
        self.assertEqual(item["opts"][0]["label"], "Highest possible (source ~128 kbps)")


if __name__ == "__main__":
    unittest.main()
