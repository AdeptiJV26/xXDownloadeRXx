"""Duplicate links, automatic retry, 'restart all failed', Plus Ultra orphan sweep and the smaller default look."""
import os
import tempfile
import unittest

from dlp.constants import DEFAULT_SETTINGS, LOOK_REV, upgrade_look
from dlp.job import Job
from dlp.util import norm_url
import plus_ultra as PU


def make_job(url="https://example.com/v/1", browser=True):
    j = Job(url, "MP4", "Best", "-f best", tempfile.gettempdir(), False, "none")
    j.browser = browser
    return j


class NormUrlTests(unittest.TestCase):
    def test_same_video_different_spelling(self):
        a = norm_url("https://www.youtube.com/watch?v=abc123&t=30s&feature=share")
        b = norm_url("https://youtube.com/watch?v=abc123")
        self.assertEqual(a, b)

    def test_short_link_and_fragment_and_slash(self):
        self.assertEqual(norm_url("https://Example.com/v/1/#top"), norm_url("https://example.com/v/1"))

    def test_different_videos_stay_different(self):
        self.assertNotEqual(norm_url("https://youtube.com/watch?v=a"), norm_url("https://youtube.com/watch?v=b"))

    def test_bad_input_is_harmless(self):
        for bad in (None, "", "not a url", "http://[::1"):
            self.assertIsInstance(norm_url(bad), str)


class AutoRetryTests(unittest.TestCase):
    def fail(self, j, *errors):
        j.state = "failed"
        j.errors = list(errors)
        j.error = errors[-1] if errors else ""
        return j

    def test_transient_errors_are_retried(self):
        for text in ("ERROR: Unable to download webpage: timed out", "Could not start the download: [WinError 5]",
                     "ERROR: Could not copy Chrome cookie database", "HTTP Error 503: Service Unavailable"):
            self.assertTrue(self.fail(make_job(), text).auto_retry_ok(), text)

    def test_permanent_errors_are_not(self):
        for text in ("ERROR: Unsupported URL: https://x", "ERROR: Video unavailable", "ERROR: Private video",
                     "ERROR: [generic] DRM protected", "ERROR: No space left on device",
                     "File check failed: no video stream", "HTTP Error 404: Not Found"):
            self.assertFalse(self.fail(make_job(), text).auto_retry_ok(), text)

    def test_limit_and_cancel(self):
        j = self.fail(make_job(), "timed out")
        j.auto_tries = 2
        self.assertFalse(j.auto_retry_ok(2))
        j = self.fail(make_job(), "timed out")
        j.cancel_flag = True
        self.assertFalse(j.auto_retry_ok())

    def test_restored_failures_do_not_retry_by_themselves(self):
        j = self.fail(make_job(), "timed out")
        j2 = Job.from_dict(j.to_dict())
        self.assertGreaterEqual(j2.auto_tries, 2)

    def test_reset_keeps_the_count(self):
        j = self.fail(make_job(), "timed out")
        j.auto_tries = 1
        j.reset(fresh=True)
        self.assertEqual(j.auto_tries, 1)


class RestartAllFailedTests(unittest.TestCase):
    def test_only_failed_jobs_restart(self):
        from dlp.ui.window.actions import JobActionsMixin

        class Stub(JobActionsMixin):
            def __init__(self):
                self.jobs, self.msgs = {}, []
            def _refresh_row(self, j): pass
            def _update_actions(self): pass
            def _render_detail(self, force=False): pass
            def flash(self, t, secs=9.0): self.msgs.append(t)

        s = Stub()
        states = ["failed", "done", "failed", "cancelled", "running"]
        for i, st in enumerate(states):
            j = make_job(f"https://example.com/v/{i}")
            j.state = st
            s.jobs[str(j.id)] = j
        failed = s.failed_jobs()
        self.assertEqual(len(failed), 2)
        s.restart_all_failed()
        self.assertEqual(sorted(j.state for j in s.jobs.values()), ["cancelled", "done", "queued", "queued", "running"])
        self.assertTrue(all(j.fresh for j in failed))
        self.assertEqual(s.failed_jobs(), [])
        s.restart_all_failed()                           # nothing left: harmless
        self.assertIn("No failed", s.msgs[-1])


class FakeBackend:
    def __init__(self, rules):
        self.rules, self.deleted = list(rules), []
    def fw_orphans(self): return list(self.rules)
    def fw_delete(self, rule):
        self.deleted.append(rule)
        return True, ""


class OrphanSweepTests(unittest.TestCase):
    def pu(self, rules):
        d = tempfile.mkdtemp()
        p = PU.PlusUltra(lambda: {}, backend=FakeBackend(rules), state_file=os.path.join(d, "s.json"),
                         spawn_watchdog=False)
        return p

    def test_orphan_rules_are_removed_when_off(self):
        p = self.pu([PU.RULE_PREFIX + "-teams.exe-1", PU.RULE_PREFIX + "-chrome.exe-1"])
        rep = p.sweep_orphans()
        self.assertEqual(rep["removed"], 2)
        self.assertEqual(len(p.b.deleted), 2)

    def test_nothing_happens_while_active(self):
        p = self.pu([PU.RULE_PREFIX + "-x-1"])
        p.state = {"rules": []}
        self.assertEqual(p.sweep_orphans()["removed"], 0)
        self.assertEqual(p.b.deleted, [])

    def test_rules_owned_by_a_state_file_are_left_to_recover(self):
        p = self.pu([PU.RULE_PREFIX + "-x-1"])
        PU._atomic_write(p.state_file, {"rules": [PU.RULE_PREFIX + "-x-1"], "suspended": [], "services": []})
        self.assertEqual(p.sweep_orphans()["removed"], 0)

    def test_idle_plus_ultra_changes_nothing(self):
        p = self.pu([])
        self.assertFalse(p.active)
        self.assertFalse(os.path.exists(p.state_file))


class LookTests(unittest.TestCase):
    def test_new_defaults_are_smaller(self):
        self.assertEqual((DEFAULT_SETTINGS["ui_size"], DEFAULT_SETTINGS["text_size"], DEFAULT_SETTINGS["title_size"]),
                         (9, 9, 20))

    def test_old_default_sizes_move_once_custom_sizes_stay(self):
        out = upgrade_look({"look_rev": 2, "ui_size": 10, "text_size": 12, "title_size": 26})
        self.assertEqual((out["ui_size"], out["text_size"], out["title_size"]), (9, 12, 20))
        self.assertEqual(out["look_rev"], LOOK_REV)
        again = upgrade_look({"look_rev": LOOK_REV, "ui_size": 10})
        self.assertEqual(again["ui_size"], 10)


if __name__ == "__main__":
    unittest.main()


class AutoRetryLoopTests(unittest.TestCase):
    """_auto_retry_failed on the main window: wait, restart, stop after AUTO_RETRIES."""
    def test_sequence(self):
        import time
        from dlp.constants import AUTO_RETRIES
        from dlp.ui.window.main_window import App

        class Stub:
            def __init__(self):
                self.settings, self.jobs = {"auto_retry": True}, {}
            def _refresh_row(self, j): pass

        s = Stub()
        j = make_job()
        s.jobs["1"] = j
        run = lambda: App._auto_retry_failed(s)

        def fail():
            j.state, j.errors, j.error = "failed", ["ERROR: timed out"], "ERROR: timed out"

        fail()
        run()                                           # schedules retry 1, waits
        self.assertEqual((j.state, j.auto_tries, j.auto_pending), ("failed", 1, True))
        self.assertGreater(j.not_before, time.monotonic())
        j.not_before = time.monotonic() - 1             # wait is over
        run()
        self.assertEqual((j.state, j.auto_tries), ("queued", 1))
        fail()
        run()
        j.not_before = time.monotonic() - 1
        run()
        self.assertEqual((j.state, j.auto_tries), ("queued", 2))
        fail()
        run()                                           # out of tries: stays Failed for 'Restart all failed'
        self.assertEqual((j.state, j.auto_tries, j.auto_pending), ("failed", AUTO_RETRIES, False))

    def test_other_downloads_are_not_retried_by_default(self):
        from dlp.ui.window.main_window import App

        class Stub:
            settings, jobs = {"auto_retry": True}, {}
            def _refresh_row(self, j): pass

        s = Stub()
        j = make_job(browser=False)
        j.state, j.errors = "failed", ["ERROR: timed out"]
        s.jobs["1"] = j
        App._auto_retry_failed(s)
        self.assertEqual(j.auto_tries, 0)
