"""yt-dlp argument handling: the safety rules (blocked options) and the helpers the download code relies on."""
import unittest

from dlp import args as A


class SplitAndClean(unittest.TestCase):
    def test_split_keeps_quoted_values_together(self):
        self.assertEqual(A.split_args('-f "bv*[height<=720]+ba/b" -x'), ["-f", "bv*[height<=720]+ba/b", "-x"])

    def test_split_empty(self):
        self.assertEqual(A.split_args(""), [])

    def test_clean_args_leaves_a_normal_code_alone(self):
        code = "-f ba/b -x --audio-format mp3 --audio-quality 0"
        self.assertEqual(A.clean_args(code), code)

    def test_clean_args_drops_a_leading_program_name(self):
        self.assertEqual(A.clean_args("yt-dlp -f ba/b"), "-f ba/b")


class BlockedFlags(unittest.TestCase):
    """Options that could run programs or read another config must never reach yt-dlp."""

    def test_exec_is_blocked(self):
        self.assertEqual(A.blocked_flags("--exec calc.exe -f b"), ["--exec"])

    def test_config_locations_is_blocked(self):
        self.assertEqual(A.blocked_flags("--config-locations x -f b"), ["--config-locations"])

    def test_equals_form_is_blocked_too(self):
        self.assertTrue(A.blocked_flags("--exec=calc.exe"))

    def test_normal_codes_are_not_blocked(self):
        for code in ("-f ba/b -x --audio-format mp3", "-f bv*+ba/b --merge-output-format mp4", ""):
            self.assertEqual(A.blocked_flags(code), [], code)


class Detection(unittest.TestCase):
    def test_expected_extension(self):
        self.assertEqual(A.expected_ext("-f ba/b -x --audio-format mp3"), "mp3")
        self.assertEqual(A.expected_ext("-f bv*+ba/b --merge-output-format mp4"), "mp4")
        self.assertEqual(A.expected_ext("-f b"), "")

    def test_is_audio(self):
        self.assertTrue(A.is_audio_args("-f ba/b -x --audio-format mp3"))
        self.assertFalse(A.is_audio_args("-f bv*+ba/b --merge-output-format mp4"))


class StandardCode(unittest.TestCase):
    """The Standard code is what a failed download is retried with: best quality, same file type, no extras."""

    def test_audio_code_stays_audio(self):
        std = A.standard_args("-x --audio-format mp3")
        self.assertIn("-x", std)
        self.assertIn("mp3", std)

    def test_video_code_keeps_its_container(self):
        std = A.standard_args("-f bv*+ba --merge-output-format mkv")
        self.assertIn("--merge-output-format mkv", std)

    def test_standard_args_are_never_blocked(self):
        for code in ("-x --audio-format mp3", "-f bv*+ba --merge-output-format mkv"):
            self.assertEqual(A.blocked_flags(A.standard_args(code)), [])


class Extras(unittest.TestCase):
    def test_extras_table_is_well_formed(self):
        self.assertTrue(A.EXTRAS)
        for row in A.EXTRAS:
            self.assertEqual(len(row), 4)
            key, label, flags, default = row
            self.assertTrue(key and label and flags.startswith("--"))
            self.assertEqual(A.blocked_flags(flags), [], key)


if __name__ == "__main__":
    unittest.main()
