import os
import tempfile
import unittest

from dlp import archive


class ArchiveFile(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "download-archive.txt")

    def tearDown(self):
        self.dir.cleanup()

    def write(self, text):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_missing_file_is_empty(self):
        self.assertEqual(archive.count(self.path), 0)
        self.assertEqual(archive.entries(self.path), [])
        self.assertEqual(archive.by_site(self.path), {})

    def test_count_ignores_blank_lines(self):
        self.write("youtube abc\n\nyoutube def\n   \nvimeo 123\n")
        self.assertEqual(archive.count(self.path), 3)

    def test_by_site(self):
        self.write("youtube a\nYouTube b\nvimeo c\n")
        self.assertEqual(archive.by_site(self.path), {"youtube": 2, "vimeo": 1})

    def test_forget_all_keeps_a_backup(self):
        self.write("youtube a\nvimeo c\n")
        self.assertEqual(archive.forget_all(self.path), 2)
        self.assertFalse(os.path.exists(self.path))
        self.assertTrue(os.path.exists(self.path + ".bak"))
        self.assertEqual(archive.count(self.path), 0)

    def test_forget_all_on_nothing(self):
        self.assertEqual(archive.forget_all(self.path), 0)

    def test_restore_brings_the_list_back(self):
        self.write("youtube a\nvimeo c\n")
        archive.forget_all(self.path)
        self.assertEqual(archive.restore_backup(self.path), 2)
        self.assertEqual(archive.count(self.path), 2)

    def test_restore_without_backup(self):
        self.assertEqual(archive.restore_backup(self.path), 0)

    def test_second_forget_replaces_the_backup(self):
        self.write("youtube a\n")
        archive.forget_all(self.path)
        self.write("youtube b\nyoutube c\n")
        archive.forget_all(self.path)
        self.assertEqual(archive.restore_backup(self.path), 2)


if __name__ == "__main__":
    unittest.main()
