"""Link recognition, site names (they feed the per-site statistics) and the friendly error hints."""
import unittest

from dlp import sites as S


class SiteLabel(unittest.TestCase):
    def test_known_sites(self):
        self.assertEqual(S.site_label("https://www.youtube.com/watch?v=abc"), "YouTube")
        self.assertEqual(S.site_label("https://youtu.be/xyz"), "YouTube")
        self.assertEqual(S.site_label("https://vimeo.com/123"), "Vimeo")

    def test_twitter_and_x_share_one_label(self):
        self.assertEqual(S.site_label("https://x.com/a/status/1"), S.site_label("https://twitter.com/a/status/1"))

    def test_unknown_site_uses_its_host(self):
        self.assertEqual(S.site_label("https://example.org/video.mp4"), "example.org")

    def test_empty_is_other(self):
        self.assertEqual(S.site_label(""), "Other")


class Detect(unittest.TestCase):
    def test_detects_by_host(self):
        self.assertEqual(S.detect_site("https://vimeo.com/123")["id"], "vimeo")
        self.assertIsNone(S.detect_site("https://example.org/x"))


class Normalize(unittest.TestCase):
    def test_surrounding_space_is_removed(self):
        self.assertEqual(S.normalize_link("  https://a.b/c  "), "https://a.b/c")

    def test_junk_is_rejected(self):
        self.assertIsNone(S.normalize_link("junk"))
        self.assertIsNone(S.normalize_link(""))


class Hints(unittest.TestCase):
    def test_rate_limit_hint(self):
        text = " ".join(S.error_hints("HTTP Error 429: Too Many Requests"))
        self.assertIn("429", text)

    def test_bot_check_hint_mentions_cookies(self):
        text = " ".join(S.error_hints("Sign in to confirm you're not a bot"))
        self.assertIn("Cookies", text)

    def test_unknown_error_still_gets_a_generic_hint(self):
        hint = " ".join(S.error_hints("something nobody has seen before"))
        self.assertIn("Continue", hint)


if __name__ == "__main__":
    unittest.main()
