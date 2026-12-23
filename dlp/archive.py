"""The download archive: a plain text file where yt-dlp remembers every video it has finished
("youtube dQw4w9WgXcQ", one per line). With 'Skip videos I already downloaded' switched on, yt-dlp passes
over anything listed there - paste a whole playlist again and only the new videos are fetched.

yt-dlp itself reads and writes the file; this module only counts, backs up and empties it."""
import os

from dlp.constants import ARCHIVE_FILE
from dlp.log import get_logger

log = get_logger(__name__)


def entries(path=ARCHIVE_FILE):
    """The remembered 'extractor id' lines (empty when there is no archive yet)."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return [ln.strip() for ln in f if ln.strip()]
    except OSError:
        return []


def count(path=ARCHIVE_FILE):
    return len(entries(path))


def by_site(path=ARCHIVE_FILE):
    """{'youtube': 120, 'vimeo': 3} - how many videos are remembered per extractor."""
    out = {}
    for line in entries(path):
        key = line.split(None, 1)[0].lower()
        out[key] = out.get(key, 0) + 1
    return out


def forget_all(path=ARCHIVE_FILE):
    """Empty the archive. The old list is kept as <name>.bak (one generation) so a mistake can be undone by
    renaming it back. Returns how many entries were forgotten."""
    n = count(path)
    if not os.path.exists(path):
        return 0
    bak = path + ".bak"
    try:
        if os.path.exists(bak):
            os.remove(bak)
        os.replace(path, bak)
    except OSError as e:
        log.warning("could not clear the archive: %s", e)
        raise
    log.info("download archive cleared (%d entries, backup kept as .bak)", n)
    return n


def restore_backup(path=ARCHIVE_FILE):
    """Undo forget_all. Returns the number of entries back, or 0 when there is no backup."""
    bak = path + ".bak"
    if not os.path.exists(bak):
        return 0
    try:
        os.replace(bak, path)
    except OSError as e:
        log.warning("could not restore the archive: %s", e)
        raise
    return count(path)
