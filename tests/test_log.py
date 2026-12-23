import logging
import os
import sys
import tempfile
import threading
import unittest
import unittest.mock

from dlp import log as L


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class LogFile(unittest.TestCase):
    def setUp(self):
        L.shutdown_logging()
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "app.log")

    def tearDown(self):
        L.shutdown_logging()
        self.dir.cleanup()

    def test_lines_are_written_with_level_and_name(self):
        self.assertTrue(L.setup_logging(self.path))
        L.get_logger("dlp.job").info("hello %s", "world")
        L.shutdown_logging()
        text = read(self.path)
        self.assertIn("INFO", text)
        self.assertIn("windlp.job: hello world", text)

    def test_debug_lines_only_when_asked(self):
        L.setup_logging(self.path, debug=False)
        L.get_logger("x").debug("secret detail")
        L.get_logger("x").info("shown")
        L.set_debug(True)
        L.get_logger("x").debug("now visible")
        L.shutdown_logging()
        text = read(self.path)
        self.assertNotIn("secret detail", text)
        self.assertIn("shown", text)
        self.assertIn("now visible", text)

    def test_setup_twice_does_not_duplicate_lines(self):
        L.setup_logging(self.path)
        L.setup_logging(self.path)
        L.get_logger("x").info("once")
        L.shutdown_logging()
        self.assertEqual(read(self.path).count("once"), 1)

    def test_an_unwritable_location_never_raises(self):
        bad = os.path.join(self.dir.name, "no-such-folder", "deeper", "app.log")
        L.setup_logging(bad)                      # the handler opens lazily; logging must stay silent and safe
        L.get_logger("x").info("lost but harmless")
        L.shutdown_logging()

    def test_tail(self):
        L.setup_logging(self.path)
        for i in range(30):
            L.get_logger("x").info("line %d", i)
        L.shutdown_logging()
        last = L.tail(5, self.path).strip().splitlines()
        self.assertEqual(len(last), 5)
        self.assertTrue(last[-1].endswith("line 29"))
        self.assertEqual(L.tail(5, os.path.join(self.dir.name, "missing.log")), "")

    def test_the_file_is_capped(self):
        L.setup_logging(self.path)
        for i in range(12000):
            L.get_logger("x").info("padding padding padding padding padding %d", i)
        L.shutdown_logging()
        self.assertLessEqual(os.path.getsize(self.path), 512 * 1024 + 1024)
        self.assertTrue(os.path.exists(self.path + ".1"))

    def test_logger_names(self):
        self.assertEqual(L.get_logger("dlp.ui.window.queue").name, "windlp.ui.window.queue")
        self.assertEqual(L.get_logger().name, "windlp")


class Hooks(unittest.TestCase):
    def test_a_crash_in_a_background_thread_is_logged(self):
        L.shutdown_logging()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "app.log")
            L.setup_logging(path)
            old_sys, old_thread = sys.excepthook, threading.excepthook
            try:
                L.install_hooks()
                threading.excepthook = threading.excepthook            # the installed hook
                hook = threading.excepthook
                args = type("A", (), {"exc_type": ValueError, "exc_value": ValueError("boom"),
                                      "exc_traceback": None, "thread": threading.current_thread()})
                with unittest.mock.patch.object(L, "get_logger", wraps=L.get_logger):
                    try:
                        hook(args)
                    except Exception:                                  # noqa: BLE001 - the original hook may print
                        pass
            finally:
                sys.excepthook, threading.excepthook = old_sys, old_thread
                L.shutdown_logging()
            self.assertIn("boom", read(path))


if __name__ == "__main__":
    import unittest.mock  # noqa: F401
    unittest.main()
