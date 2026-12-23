"""The v17 changes: cleaning pasted AI answers, error reports, the update log."""
import os
import unittest

from dlp.args import extract_code
from dlp.constants import APP_VERSION
from dlp import errorreport as ER
from dlp.job import Job

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ExtractCodeTests(unittest.TestCase):
    MP3 = "-f ba/b -x --audio-format mp3"

    def test_plain_code_is_untouched(self):
        for code in (self.MP3, '-f "bv*[height<=720]+ba/b[height<=720]" --merge-output-format mp4',
                     '-o "%(title)s [%(id)s].%(ext)s" --embed-subs --sub-langs en.*,-live_chat',
                     "-S vcodec:h264,res,acodec:m4a --remux-video mp4"):
            self.assertEqual(extract_code(code), code)

    def test_ai_answers(self):
        cmd = "yt-dlp " + self.MP3
        for text in (
            cmd + " https://www.youtube.com/watch?v=abc",
            cmd + ' "VIDEO_URL"',
            cmd + " <video url>",
            cmd + " URL_HERE",
            cmd + " youtu.be/abc",
            "Sure! Here is the command:\n\n```bash\n" + cmd + " [URL]\n```\n\n- `-x`: extracts audio\nEnjoy!",
            "Run this:\n$ " + cmd + " $URL",
            "C:\\Tools> yt-dlp.exe " + self.MP3 + " %URL%",
            "Use `" + cmd + " URL` to get audio.",
            "yt-dlp -f ba/b \\\n  -x \\\n  --audio-format mp3 \\\n  URL",
            "python -m yt_dlp " + self.MP3 + " YOUR_URL",
        ):
            self.assertEqual(extract_code(text), self.MP3, text)

    def test_stray_words_and_dashes(self):
        self.assertEqual(extract_code("-x please --audio-format mp3."), "-x --audio-format mp3")
        self.assertEqual(extract_code("\u2013\u2013embed-thumbnail".replace("\u2013\u2013", "\u2014")), "--embed-thumbnail")
        self.assertEqual(extract_code("Sorry, I cannot help with that."), "")

    def test_blocked_options_survive_so_they_can_be_refused(self):
        self.assertIn("--exec", extract_code("yt-dlp --exec calc URL"))


class ReportTests(unittest.TestCase):
    def job(self, error):
        j = Job("https://example.com/v", "MP3", "best", "-x", ".", False, "none")
        j.state, j.errors, j.rc = "failed", [error], 1
        return j

    def test_known_and_unknown_causes(self):
        self.assertIn("429", ER.diagnose(self.job("ERROR: HTTP Error 429: Too Many Requests"))[1])
        self.assertIn("private", ER.diagnose(self.job("ERROR: Private video"))[1])
        self.assertIn("not certain", ER.diagnose(self.job("ERROR: flux capacitor"))[1])

    def test_reports(self):
        j = self.job("ERROR: HTTP Error 403: Forbidden")
        simple = ER.plain(ER.simple_report(j))
        for part in ("WHAT HAPPENED", "WHY IT HAPPENED", "WHAT TO DO", "https://example.com/v"):
            self.assertIn(part, simple)
        self.assertIn("HTTP Error 403", ER.plain(ER.raw_report(j)))
        self.assertIn("1 failed", ER.full_report([j]))


class UpdateLogTests(unittest.TestCase):
    def test_newest_entry_matches_the_version(self):
        with open(os.path.join(ROOT, "Update Logs.txt"), encoding="utf-8") as f:
            first = next(line for line in f if line.startswith("## "))
        self.assertEqual(first.split()[1], APP_VERSION)
