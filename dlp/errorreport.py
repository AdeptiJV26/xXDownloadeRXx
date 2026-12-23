"""Turns a failed download into two reports: one written for people, one with the raw output. No GUI here."""
import re
import time

from dlp.sites import error_hints, site_hints

# (pattern, what happened, why it happened, what to do). The first match wins, so specific causes come first.
_CAUSES = [(re.compile(p, re.I), a, b, c) for p, a, b, c in (
    (r"HTTP Error 429|Too Many Requests", "The site temporarily refused the download.",
     "Too many requests came from your connection in a short time (error 429).",
     "Wait a few minutes, lower 'Parallel', then restart."),
    (r"private video", "The video could not be opened.", "Its owner has set it to private.",
     "Only accounts the owner allowed can see it. If yours is one, set 'Cookies' to the browser you are signed in with."),
    (r"members-only|join this channel", "The video could not be opened.", "It is for paying channel members only.",
     "If you are a member, set 'Cookies' to the browser you are signed in with."),
    (r"confirm your age|age-restricted", "The video could not be opened.", "The site requires an age check.",
     "Sign in with your browser, set 'Cookies' to that browser, then restart."),
    (r"not a bot|sign in to|login required|log in to", "The site asked for a sign-in.",
     "It wants to know who is asking before it hands over the video.",
     "Sign in with your browser, set 'Cookies' to that browser, then restart."),
    (r"not available in your country|geo.?restrict", "The video is blocked where you are.",
     "The publisher limits it to certain countries.", "It cannot be fixed by restarting."),
    (r"video unavailable|been removed|HTTP Error 404|404: Not Found", "Nothing was found at this link.",
     "The video was removed, is unavailable, or the link is mistyped.", "Open the link in your browser to check it."),
    (r"Unsupported URL", "This link cannot be downloaded.", "yt-dlp does not recognise this kind of page.",
     "Use the address of the video page itself, not a home or search page."),
    (r"Requested format is not available", "The chosen quality could not be downloaded.",
     "The site does not offer that format for this video.", "Pick another code, or use 'Quality...'."),
    (r"DRM", "The video is copy-protected.", "It uses DRM, which yt-dlp does not bypass.",
     "This video cannot be downloaded."),
    (r"will begin in|premieres in|live event", "There is nothing to download yet.",
     "The stream or premiere has not started.", "Restart it after it has aired."),
    (r"could not (copy|find).{0,30}cookie|cookie database|failed to decrypt", "Browser cookies could not be read.",
     "The browser keeps its cookie file locked or encrypted.",
     "Close that browser completely, choose another browser, or set 'Cookies' to none."),
    (r"(ffmpeg|ffprobe).{0,40}(not found|not installed)", "The file could not be processed.",
     "FFmpeg is missing or damaged.", "Close the app and run INSTALL.bat to repair it."),
    (r"no space left|not enough space|winerror 112|errno 28|disk full", "The file could not be saved.",
     "The drive is full.", "Free some space or save to another drive."),
    (r"permission denied|access is denied|winerror 5\b|errno 13", "The file could not be saved.",
     "Windows refused to let the app write to the folder or file.",
     "Choose another save folder, or close the program that has the file open."),
    (r"file name too long|winerror 206|errno 36", "The file could not be saved.",
     "The folder path plus file name is too long for Windows.", "Choose a shorter save folder."),
    (r"CERTIFICATE_VERIFY_FAILED|SSL:", "A secure connection could not be made.",
     "The site's certificate was not accepted, often because of antivirus, a proxy or a wrong PC clock.",
     "Check the date and time, then any antivirus 'HTTPS scanning' or proxy."),
    (r"HTTP Error 403|403: Forbidden", "The site refused the download.",
     "It rejected the request (error 403), often because yt-dlp is out of date or a sign-in is needed.",
     "Press 'Update yt-dlp', then restart. Cookies can also help."),
    (r"getaddrinfo|name or service not known|unable to connect|timed out|connection (reset|aborted|refused)|"
     r"network is unreachable|remote end closed", "The connection to the site failed.",
     "The internet connection, VPN, firewall or the site itself did not respond.",
     "Check your connection, then restart."),
    (r"File check failed", "The download finished but the file is not good.",
     "The saved file did not pass the check, so it is probably incomplete or damaged.", "Restart to download it again."),
    (r"javascript|n challenge|nsig|signature extraction|unable to extract|extractor error",
     "The video page could not be read.", "The site has probably changed and yt-dlp has not caught up.",
     "Press 'Update yt-dlp', then restart."),
    (r"conversion failed|postprocessing|invalid data found", "Converting the file failed.",
     "The downloaded data is probably incomplete or damaged.", "Restart to download it from scratch."),
)]
_UNKNOWN = ("The download stopped with an error.", "The app does not recognise this error, so the cause is not certain.",
            "Restart it. If it fails again, press 'Update yt-dlp' and read the raw report.")


def _evidence(job):
    errors = "\n".join(job.errors)
    rest = "\n".join(job.warnings[-10:] + [ln for ln in job.log[-8:] if not ln.startswith("> ")])
    return errors, rest


def diagnose(job):
    """(what, why, fix). The error lines are trusted before warnings and other output."""
    for text in _evidence(job):
        for rx, what, why, fix in _CAUSES:
            if rx.search(text):
                return what, why, fix
    return _UNKNOWN


def _when(job):
    t = getattr(job, "failed_at", None)
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)) if t else "in an earlier session"


def simple_report(job):
    """[(tag, text)] - the understandable report."""
    what, why, fix = diagnose(job)
    seg = [("head", "WHAT HAPPENED\n"), ("err", what + "\n"),
           ("head", "\nWHY IT HAPPENED\n"), ("text", why + "\n"),
           ("head", "\nWHAT TO DO\n"), ("hint", "\u2022 " + fix + "\n")]
    errors, rest = _evidence(job)
    text = errors + "\n" + rest
    extra = site_hints(job.url, text) + (error_hints(text) if what == _UNKNOWN[0] else [])
    seg += [("hint", "\u2022 " + tip + "\n") for tip in extra[:3]]
    code = job.rc if job.rc is not None else "n/a"
    seg += [("head", "\nDETAILS\n"),
            ("dim", f"Title:     {job.title}\nLink:      {job.url}\nFormat:    {job.category} | {job.code}\n"
                    f"Save to:   {job.outdir}\nFailed:    {_when(job)}\nProgress:  {job.pct or '0%'}\n"
                    f"Exit code: {code}\n")]
    if job.on_standard and job.first_error:
        seg.append(("dim", "Your code failed first, then the Standard code was tried and failed too.\n"))
    seg.append(("head", "\nTHE ERROR, IN THE PROGRAM'S OWN WORDS\n"))
    seg.append(("dim", "\n".join(job.errors[-5:] or ["(no error text - see the raw report)"]) + "\n"))
    return seg


def raw_report(job):
    """[(tag, text)] - everything yt-dlp said, untouched."""
    code = job.rc if job.rc is not None else "n/a"
    parts = [f"URL: {job.url}", f"Arguments: {job.args}", f"Exit code: {code}", ""]
    if job.first_error:
        parts += ["--- first attempt ---", job.first_error, ""]
    parts += ["--- errors ---"] + (job.errors or ["(none)"]) + ["", "--- warnings ---"] + (job.warnings or ["(none)"])
    parts += ["", "--- output ---"] + (job.log[-800:] or ["(nothing logged)"])
    return [("text", "\n".join(parts) + "\n")]


def plain(segments):
    return "".join(text for _tag, text in segments)


def full_report(jobs):
    """One text file with both reports for every failed download."""
    out = [f"Windows-DLP error report - {time.strftime('%Y-%m-%d %H:%M:%S')}", f"{len(jobs)} failed download(s)",
           "This file contains your links and folder names: check it before sharing.", ""]
    for n, j in enumerate(jobs, 1):
        out += ["=" * 70, f"{n}. {j.title}", "=" * 70, plain(simple_report(j)), "RAW", "-" * 70, plain(raw_report(j))]
    return "\n".join(out)
