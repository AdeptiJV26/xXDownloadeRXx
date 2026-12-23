"""Download archive handling in Job, with yt-dlp replaced by a fake process that prints scripted lines."""
import os
import queue
import tempfile
import unittest
from unittest import mock


def write(path, data):
    with open(path, "wb") as f:
        f.write(data)

from dlp import job as J
from dlp.usage import UsageLog


class FakeProc:
    def __init__(self, lines, rc=0):
        self.stdout = iter(line + "\n" for line in lines)
        self._rc, self.pid = rc, 4242

    def wait(self):
        return self._rc

    def poll(self):
        return self._rc


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.dir.name, "out")
        os.makedirs(self.out)
        self.usage = UsageLog(path=os.path.join(self.dir.name, "usage.json"))
        self.archive = os.path.join(self.dir.name, "download-archive.txt")

    def tearDown(self):
        self.dir.cleanup()

    def job(self, archive=True, url="https://www.youtube.com/watch?v=abc"):
        j = J.Job(url, "MP3", "Best", "-f ba/b -x --audio-format mp3", self.out, False, "none")
        j.verify = False
        j.archive = self.archive if archive else ""
        return j

    def run_job(self, j, lines, rc=0):
        with mock.patch.object(J.subprocess, "Popen", return_value=FakeProc(lines, rc)), \
                mock.patch.object(J, "USAGE", self.usage):
            j._run(queue.Queue())
        return j

    def stats(self):
        snap = self.usage.snapshot()
        return {"n": sum(b["n"] for _t, b in snap), "k": sum(b["k"] for _t, b in snap)}


class CommandLine(Base):
    def test_flag_is_added_when_the_job_has_an_archive(self):
        cmd = self.job().build_cmd()
        self.assertEqual(cmd[cmd.index("--download-archive") + 1], self.archive)

    def test_flag_is_absent_when_the_option_is_off(self):
        self.assertNotIn("--download-archive", self.job(archive=False).build_cmd())

    def test_restart_asks_for_the_video_again_so_the_archive_is_not_used(self):
        j = self.job()
        j.reset(fresh=True)
        self.assertNotIn("--download-archive", j.build_cmd())
        self.assertIn("--force-overwrites", j.build_cmd())

    def test_continue_still_uses_the_archive(self):
        j = self.job()
        j.reset(fresh=False)
        self.assertIn("--download-archive", j.build_cmd())

    def test_flag_comes_before_the_link(self):
        cmd = self.job().build_cmd()
        self.assertEqual(cmd[-1], "https://www.youtube.com/watch?v=abc")
        self.assertLess(cmd.index("--download-archive"), len(cmd) - 1)


class Outcomes(Base):
    def test_a_video_already_in_the_archive_is_skipped_not_counted(self):
        j = self.run_job(self.job(), [
            "[youtube] Extracting URL: https://www.youtube.com/watch?v=abc",
            "[youtube] abc: Downloading webpage",
            "[download] Some Title: has already been recorded in the archive",
        ])
        self.assertEqual(j.state, "done")
        self.assertTrue(j.status.startswith("Skipped"), j.status)
        self.assertEqual(j.files, [])
        self.assertEqual(self.stats(), {"n": 0, "k": 1})              # a skip is not a finished download

    def test_a_whole_playlist_skipped_says_how_many(self):
        lines = [f"[download] Video {i}: has already been recorded in the archive" for i in range(5)]
        j = self.run_job(self.job(), lines)
        self.assertEqual(j.state, "done")
        self.assertIn("5 videos", j.status)
        self.assertEqual(self.stats()["k"], 5)

    def test_new_and_skipped_mixed(self):
        new = os.path.join(self.out, "New Video [id2].mp3")
        write(new, b"x" * 2048)
        j = self.run_job(self.job(), [
            "[download] Downloading item 1 of 2",
            "[download] Old Video: has already been recorded in the archive",
            "[download] Downloading item 2 of 2",
            f"[download] Destination: {new}",
            "[download] 100% of 2.00KiB in 00:00:01 at 2.00KiB/s",
        ])
        self.assertEqual(j.state, "done")
        self.assertTrue(j.status.startswith("Done"), j.status)
        self.assertIn("1 skipped", j.status)
        self.assertEqual(j.files, [new])
        self.assertEqual(self.stats(), {"n": 1, "k": 1})

    def test_without_skip_lines_behaviour_is_unchanged(self):
        f = os.path.join(self.out, "A [x].mp3")
        write(f, b"y" * 1024)
        j = self.run_job(self.job(archive=False), [f"[download] Destination: {f}",
                                                   "[download] 100% of 1.00KiB in 00:00:01 at 1.00KiB/s"])
        self.assertTrue(j.status.startswith("Done"), j.status)
        self.assertEqual(self.stats(), {"n": 1, "k": 0})

    def test_a_failure_is_still_a_failure(self):
        j = self.run_job(self.job(), ["ERROR: [youtube] abc: Video unavailable"], rc=1)
        self.assertEqual(j.state, "failed")
        self.assertNotIn("Skipped", j.status)

    def test_wording_variant_without_the_word_the(self):
        j = self.run_job(self.job(), ["[download] X has already been recorded in archive"])
        self.assertTrue(j.status.startswith("Skipped"))

    def test_skip_count_resets_when_the_job_starts_again(self):
        j = self.job()
        j.skipped = 7
        with mock.patch.object(J.threading, "Thread"):
            j.start(queue.Queue())
        self.assertEqual(j.skipped, 0)


if __name__ == "__main__":
    unittest.main()
