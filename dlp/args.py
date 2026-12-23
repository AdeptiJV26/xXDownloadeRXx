"""yt-dlp argument handling: splitting, cleaning, blocked flags and the 'extras' toggles."""
import re
import shlex

from dlp.constants import AUDIO_EXT


def split_args(s):
    """Split an argument string; Windows-path friendly (backslashes stay literal)."""
    try:
        parts = shlex.split(s, posix=False)
    except ValueError:
        parts = s.split()
    out = []
    for p in parts:
        if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'":
            p = p[1:-1]
        out.append(p)
    return out


_JUNK = {"yt-dlp", "yt-dlp.exe", "ytdlp", "url", "<url>", "%url%", "{url}", "[url]", "your_url", "link", "<link>"}


def clean_args(s):
    """Remove things that are not arguments: the program name, URL placeholders, real links."""
    try:
        toks = shlex.split(s, posix=False)
    except ValueError:
        toks = s.split()
    keep = [t for t in toks if t.strip("\"'").lower() not in _JUNK
            and not re.match(r"[\"']?https?://", t, re.I)]
    return " ".join(keep)


# yt-dlp options that run other programs, load code or settings from disk, or change yt-dlp itself. A code that was
# shared, imported or edited by hand must never be able to use them. (--print and --netrc are fine: they only
# happen to start with the same letters as a blocked option.)
BLOCKED_FLAGS = (
    "exec", "exec-before-download", "config-location", "config-locations", "plugin-dirs",
    "external-downloader", "downloader", "external-downloader-args", "downloader-args",
    "use-postprocessor", "netrc-cmd", "js-runtimes", "js-runtime", "ffmpeg-location", "batch-file",
    "load-info-json", "print-to-file", "alias", "update", "update-to", "cache-dir",
)


_ABBREV_OK = {"print", "netrc", "downloader-args"}   # real options that are a prefix of a blocked one


BLOCKED_WHY = ("They can start other programs or load settings and code from disk, which a download code has no "
               "business doing.")


def blocked_flags(args):
    """The blocked yt-dlp options found in an argument string (empty list = fine). Catches --flag=value,
    shortened spellings that yt-dlp would still accept (--exe), and short options (-U, -a)."""
    found = []
    for tok in split_args(clean_args(args or "")):
        if not tok.startswith("-") or tok == "-" or tok == "--":
            continue
        if tok.startswith("--"):
            name = tok[2:].split("=", 1)[0].lower()
            hit = name in BLOCKED_FLAGS or (name not in _ABBREV_OK and len(name) >= 4 and name != "no" and
                                            any(b.startswith(name) for b in BLOCKED_FLAGS))
        else:
            letters = tok[1:]
            hit = bool(re.match(r"^[A-Za-z]*U[A-Za-z]*$", letters) or letters.startswith("a"))
        if hit and tok not in found:
            found.append(tok)
    return found


def expected_ext(args):
    """Work out which file extension a code promises (used to double-check output)."""
    m = re.search(r"--audio-format\s+([A-Za-z0-9]+)", args)
    if m and m.group(1).lower() != "best":
        return m.group(1).lower()
    m = re.search(r"--(?:remux-video|merge-output-format)\s+([A-Za-z0-9]+)", args)
    return m.group(1).lower() if m else ""


# Optional extras the person can tick before downloading. They are ADDED to whatever code is selected (a flag the
# code already has is not added twice). (key, label shown, yt-dlp arguments, only makes sense for video)
EXTRAS = [
    ("subs", "Subtitles", "--embed-subs --sub-langs en.*,-live_chat", True),
    ("thumb", "Thumbnail", "--embed-thumbnail --convert-thumbnails jpg", False),
    ("meta", "Metadata", "--embed-metadata", False),
    ("chapters", "Chapters", "--embed-chapters", True),
]


EXTRA_LABEL = {k: label for k, label, _a, _v in EXTRAS}


def extra_args(keys, tokens, audio):
    """The yt-dlp arguments for the ticked extras that fit this download (no video-only extras for audio, and
    nothing the code already contains)."""
    out = []
    for key, _label, args, video_only in EXTRAS:
        if key not in (keys or ()) or (audio and video_only):
            continue
        parts = args.split()
        if any(t == parts[0] or t.startswith(parts[0] + "=") for t in tokens):
            continue
        out += parts
    return out


def active_extras(keys, audio):
    return [k for k, _l, _a, video_only in EXTRAS if k in (keys or ()) and not (audio and video_only)]


def standard_args(args):
    """The plain, dependable version of a code: best audio / best video + audio, the SAME file type as the code
    promises, and nothing extra (no extras, no custom sorting tricks). A failed download is retried with this."""
    if is_audio_args(args):
        m = re.search(r"--audio-format[=\s]+([A-Za-z0-9]+)", args or "")
        return f"-f ba/b -x --audio-format {m.group(1).lower() if m else 'mp3'} --audio-quality 0"
    ext = expected_ext(args or "")
    if not ext or ext in AUDIO_EXT:
        ext = "mp4"
    sort = "-S vcodec:h264,res,acodec:m4a " if ext == "mp4" else ""        # the same compatibility tie-breakers
    return f"-f bv*+ba/b {sort}--merge-output-format {ext} --remux-video {ext}"


def is_audio_args(args):
    return any(t in ("-x", "--extract-audio") for t in split_args(clean_args(args)))


# ---------------- cleaning a whole AI answer pasted into the code box ----------------
_PROGRAM_RX = re.compile(r"(?:^|[\\/])(?:yt-dlp|yt_dlp|ytdlp|youtube-dl)(?:\.exe)?$", re.I)
_LINK_RX = re.compile(r"^(?:https?://|ftp://|www\.|(?:[\w-]+\.)*(?:youtube\.com|youtu\.be)\b)", re.I)
_PLACEHOLDER_RX = re.compile(
    r"^[\[<{(]*[$%]?(?:your[_-]?|the[_-]?|insert[_-]?|paste[_-]?)?(?:(?:video|playlist|channel|youtube)[_-]?)?"
    r"(?:url|link)s?(?:[_-]?here)?%?[\]>})]*$|^[\[<{]*(?:video[_-]?id|video)[\]>}]+$", re.I)
_BRACKET_PLACEHOLDER_RX = re.compile(r"[<\[{][^<>\[\]{}=]*\b(?:url|link|video|playlist|channel)\b[^<>\[\]{}=]*[>\]}]", re.I)
# options that take no value: a word after one of these is prose, not part of the code
_NO_VALUE = {
    "-x", "-i", "-c", "-w", "-k", "-q", "-v", "-n", "-s", "-F", "-4", "-6", "--extract-audio", "--embed-subs",
    "--embed-thumbnail", "--embed-metadata", "--embed-chapters", "--embed-info-json", "--add-metadata",
    "--write-subs", "--write-auto-subs", "--write-thumbnail", "--write-info-json", "--write-description",
    "--yes-playlist", "--no-playlist", "--no-overwrites", "--force-overwrites", "--continue", "--no-continue",
    "--ignore-errors", "--no-warnings", "--no-mtime", "--mtime", "--restrict-filenames", "--windows-filenames",
    "--keep-video", "--no-part", "--split-chapters", "--prefer-free-formats", "--no-check-certificates",
    "--list-formats", "--quiet", "--verbose", "--newline", "--live-from-start", "--xattrs",
}
_VALUE_COUNT = {"--replace-in-metadata": 3, "--print-to-file": 2}


def _command_text(text):
    """The part of a pasted answer that holds the command: code block first, then the yt-dlp line(s), then lines
    that begin with an option. Explanations around it are left behind."""
    text = text.replace("\r", "")
    for bad, good in (("\u201c", '"'), ("\u201d", '"'), ("\u2018", "'"), ("\u2019", "'"), ("\u00a0", " ")):
        text = text.replace(bad, good)
    blocks = re.findall(r"```[^\n`]*\n(.*?)```", text, re.S)
    if blocks:
        text = next((b for b in blocks if re.search(r"yt-?dlp", b, re.I)),
                    next((b for b in blocks if re.search(r"(?m)^\s*-", b)), blocks[0]))
    text = re.sub(r"[ \t][\\^`][ \t]*\n", " ", text)                 # bash / cmd / PowerShell line continuations
    lines = [re.sub(r"^\s*(?:(?:PS )?[A-Za-z]:\\[^>]*>|[$>](?=\s))\s*", "", ln).strip() for ln in text.split("\n")]
    program = re.compile(r"(?:^|[\s`\"'\\/])(?:yt-dlp|yt_dlp|ytdlp|youtube-dl)(?:\.exe)?[\"']?(?=\s+[-\"'<\[]|\s+https?:)",
                         re.I)
    for i, ln in enumerate(lines):
        m = program.search(ln)
        if m:
            out = [ln[m.end():].split("`")[0]]
            for more in lines[i + 1:]:                                # a command wrapped onto following lines
                if not re.match(r"--?[A-Za-z0-9]", more):
                    break
                out.append(more)
            return " ".join(out)
    options = [ln.strip("`") for ln in lines if re.match(r"`?--?[A-Za-z0-9]", ln)]
    if options:
        # "-x: extracts the audio" style explanations keep only the option part
        return " ".join(re.split(r"`?(?::\s|\s[\u2013\u2014-]\s)", ln)[0].strip("`") for ln in options)
    ticked = [t for t in re.findall(r"`([^`\n]+)`", text) if re.match(r"\s*-", t)]
    if ticked:
        return max(ticked, key=len)
    return " ".join(lines)


def extract_code(text):
    """Turn anything pasted into the code box (an AI chat answer, a full command line, ...) into just the yt-dlp
    options: no program name, links, URL placeholders, markdown or explaining words. '' = no options found."""
    cmd = _command_text(text or "")
    cmd = re.sub(r"(?<!\S)[\u2013\u2014](?=[A-Za-z])", "--", cmd)          # chat apps turn -- into a dash
    cmd = _BRACKET_PLACEHOLDER_RX.sub(" ", cmd)
    try:
        toks = shlex.split(cmd, posix=False)
    except ValueError:
        toks = cmd.split()
    out, wanted = [], 0
    for tok in toks:
        bare = tok.strip("\"'`")
        if re.match(r"^--?[A-Za-z0-9]", bare):
            flag = bare.rstrip(".,;:")
            out.append(tok.strip("`").rstrip(".,;:"))
            wanted = 0 if (flag in _NO_VALUE or "=" in flag) else _VALUE_COUNT.get(flag, 1)
        elif _LINK_RX.match(bare) or _PLACEHOLDER_RX.match(bare) or _PROGRAM_RX.search(bare):
            if wanted and out and out[-1] in ("--referer", "--proxy"):
                out.pop()                                             # the option would be left without its value
            wanted = 0
        elif wanted:
            value = tok.strip("`")
            out.append(value.rstrip(".,;") if value[-1:] in ".,;" else value)
            wanted -= 1
    return " ".join(out)
