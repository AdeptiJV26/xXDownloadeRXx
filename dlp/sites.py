"""Supported-site table, link detection and the friendly error hints."""
import re
from urllib.parse import urlparse


# --------------------------------------------------------------------------
# supported sites. yt-dlp does the real work; this table only adds what each
# site needs (Referer header), friendly names, and site-specific help text.
#   host     : regex tested against the link's host name
#   referer  : sent with every request (some sites refuse requests without it)
#   login    : True when private / member / high-quality content needs Cookies
#   fail_tip : extra advice shown in the DETAILS panel when a download fails
#   notice   : one-time heads-up shown when such a link is queued (experimental)
# --------------------------------------------------------------------------
SITES = [
    {"id": "facebook", "name": "Facebook", "host": r"(?:^|\.)(?:facebook\.com|fb\.watch|fb\.com|fb\.gg)$",
     "referer": "", "login": True,
     "about": "Videos, Reels, Watch and fb.watch short links. Public videos need no login.",
     "fail_tip": "Facebook: private, friends-only and group videos need Cookies - set 'Cookies' to a browser where "
                 "you are logged in to Facebook, then press Continue. Use the video's own link (a /videos/, "
                 "/reel/ or /watch/ address), not a profile or feed page."},
    {"id": "bilibili", "name": "Bilibili", "host": r"(?:^|\.)(?:bilibili\.com|bilibili\.cn|b23\.tv|bili2233\.cn)$",
     "referer": "https://www.bilibili.com/", "login": True,
     "about": "Videos, multi-part videos (tick 'Whole playlist'), bangumi / anime episodes and b23.tv short links.",
     "fail_tip": "Bilibili: 1080p and above, members-only and some bangumi episodes need Cookies from a browser "
                 "where you are logged in (a Premium account for the highest qualities). Some videos are limited "
                 "to mainland China - a VPN may be needed."},
    {"id": "bilibili_tv", "name": "Bilibili (bilibili.tv)", "host": r"(?:^|\.)bilibili\.tv$",
     "referer": "https://www.bilibili.tv/", "login": True,
     "about": "The international site: videos and series episodes.",
     "fail_tip": "Bilibili.tv: some series are limited by country, and VIP episodes need Cookies from a browser "
                 "where you are logged in to an account that can watch them."},
    {"id": "loklok", "name": "LokLok", "host": r"(?:^|\.)loklok\.(?:com|tv|app|cc)$",
     "referer": "https://loklok.com/", "login": True, "experimental": True,
     "about": "EXPERIMENTAL - LokLok is not a built-in yt-dlp site. The app tries the page link; if that fails, "
              "paste the direct stream link (.m3u8 / .mp4) instead (see README).",
     "notice": "LokLok is experimental: yt-dlp has no dedicated LokLok support. If a link fails with 'Unsupported "
               "URL', open the video in your browser, press F12 > Network, filter by 'm3u8' or 'mp4', copy the "
               "stream address and paste that here instead. Protected (DRM) streams cannot be downloaded.",
     "fail_tip": "LokLok: yt-dlp cannot read LokLok pages yet. Play the video in your browser, press F12 > "
                 "Network, filter by 'm3u8' or 'mp4', copy that address (it ends with .m3u8 or .mp4) and paste "
                 "it here. Streams protected by DRM cannot be downloaded."},
    {"id": "instagram", "name": "Instagram", "host": r"(?:^|\.)(?:instagram\.com|instagr\.am)$",
     "referer": "", "login": True,
     "about": "Posts, Reels and IGTV. Most links need Cookies from a logged-in browser.",
     "fail_tip": "Instagram: it usually needs Cookies - set 'Cookies' to a browser where you are logged in to "
                 "Instagram, then press Continue. Stories and private accounts only work if your account can see them."},
    {"id": "tiktok", "name": "TikTok", "host": r"(?:^|\.)(?:tiktok\.com|vm\.tiktok\.com)$",
     "referer": "", "login": False, "about": "Videos and vm.tiktok.com short links.",
     "fail_tip": "TikTok: press 'Update yt-dlp' (TikTok changes often). Private videos need Cookies."},
    {"id": "twitter", "name": "X / Twitter", "host": r"(?:^|\.)(?:twitter\.com|x\.com|t\.co)$",
     "referer": "", "login": True, "about": "Videos in posts. Sensitive-content posts need Cookies.",
     "fail_tip": "X / Twitter: posts marked sensitive, or from protected accounts, need Cookies from a logged-in browser."},
    {"id": "reddit", "name": "Reddit", "host": r"(?:^|\.)(?:reddit\.com|redd\.it|v\.redd\.it)$",
     "referer": "", "login": False, "about": "Video posts (sound and video are merged automatically).",
     "fail_tip": "Reddit: try again in a few minutes, or set Cookies. NSFW posts need a logged-in browser."},
    {"id": "vimeo", "name": "Vimeo", "host": r"(?:^|\.)vimeo\.com$",
     "referer": "", "login": False, "about": "Public videos. Private ones need Cookies.",
     "fail_tip": "Vimeo: private and embed-only videos need Cookies or the original page they are embedded in."},
    {"id": "dailymotion", "name": "Dailymotion", "host": r"(?:^|\.)(?:dailymotion\.com|dai\.ly)$",
     "referer": "", "login": False, "about": "Videos and playlists.", "fail_tip": ""},
    {"id": "twitch", "name": "Twitch", "host": r"(?:^|\.)twitch\.tv$",
     "referer": "", "login": False, "about": "VODs, clips and highlights.",
     "fail_tip": "Twitch: subscriber-only VODs need Cookies from a browser where you are subscribed."},
    {"id": "soundcloud", "name": "SoundCloud", "host": r"(?:^|\.)soundcloud\.com$",
     "referer": "", "login": False, "about": "Tracks and sets - handy with the MP3 codes.", "fail_tip": ""},
    {"id": "niconico", "name": "Niconico", "host": r"(?:^|\.)(?:nicovideo\.jp|nico\.ms)$",
     "referer": "", "login": True, "about": "Videos. Most need a free account (Cookies).",
     "fail_tip": "Niconico: log in with a browser and set 'Cookies' to it, then press Continue."},
    {"id": "vk", "name": "VK", "host": r"(?:^|\.)(?:vk\.com|vk\.ru|vkvideo\.ru)$",
     "referer": "", "login": True, "about": "Videos. Private ones need Cookies.", "fail_tip": ""},
    {"id": "hidive", "name": "HIDIVE", "host": r"(?:^|\.)hidive\.com$",
     "referer": "https://www.hidive.com/", "login": True, "about": "Licensed anime streaming. Needs a logged-in account (Cookies); some titles are DRM-protected and cannot be saved.",
     "fail_tip": "HIDIVE: set Cookies to a browser where you are logged in. Titles protected by DRM cannot be downloaded."},
    {"id": "adn", "name": "Animation Digital Network", "host": r"(?:^|\.)animationdigitalnetwork\.(?:com|fr|de)$",
     "referer": "", "login": True, "about": "Licensed anime streaming (FR / DE). Premium episodes need a logged-in account (Cookies).",
     "fail_tip": "ADN: premium episodes need Cookies from a browser where you are logged in. Some titles are limited by country."},
    {"id": "abema", "name": "ABEMA", "host": r"(?:^|\.)(?:abema\.tv|abema\.app)$",
     "referer": "", "login": True, "about": "Japanese anime and TV channels. Many programs are limited to Japan.",
     "fail_tip": "ABEMA: most programs are limited to Japan (a VPN may be needed) and premium ones need Cookies."},
    {"id": "tver", "name": "TVer", "host": r"(?:^|\.)tver\.jp$",
     "referer": "", "login": False, "about": "Free Japanese TV and anime catch-up. Limited to Japan.",
     "fail_tip": "TVer: only available from Japan. Episodes disappear after a short time."},
    {"id": "tubi", "name": "Tubi", "host": r"(?:^|\.)tubitv\.com$",
     "referer": "", "login": False, "about": "Free, legal movies, series and anime.",
     "fail_tip": "Tubi: some titles are protected by DRM or limited by country. Press 'Update yt-dlp' and try again."},
    {"id": "pluto", "name": "Pluto TV", "host": r"(?:^|\.)pluto\.tv$",
     "referer": "", "login": False, "about": "Free, legal live channels and on-demand video, including anime channels.",
     "fail_tip": "Pluto TV: availability depends on your country; live channels may need a fresh link."},
    {"id": "archive", "name": "Internet Archive", "host": r"(?:^|\.)archive\.org$",
     "referer": "", "login": False, "about": "Public-domain and community-uploaded video and audio.",
     "fail_tip": ""},
]


for _s in SITES:
    _s["rx"] = re.compile(_s["host"], re.I)


STREAM_RX = re.compile(r"\.(?:m3u8|mpd)(?:[?#]|$)", re.I)


STREAM_SITE = {"id": "stream", "name": "Direct stream", "referer": "", "login": False,
               "about": "A direct .m3u8 / .mpd stream link, for example copied from your browser's Network tab.",
               "fail_tip": "Direct stream: the link may have expired (they usually last minutes) - copy a fresh one. "
                           "Some streams only work with the page's Referer; encrypted (DRM) streams cannot be saved."}


def detect_site(url):
    """The SITES entry for a link (a dict), or None when it is a site we know nothing special about."""
    try:
        parts = urlparse(url if re.match(r"[a-z]+://", url, re.I) else "https://" + url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    for site in SITES:
        if site["rx"].search(host):
            return site
    if STREAM_RX.search(parts.path or "") or STREAM_RX.search(url):
        return STREAM_SITE
    return None


def site_args(url):
    """Extra yt-dlp arguments a site needs (currently just its Referer header)."""
    site = detect_site(url)
    return ["--referer", site["referer"]] if site and site.get("referer") else []


def site_label(url):
    """Short site name used for the per-site bandwidth breakdown."""
    site = detect_site(url)
    if site and site.get("name"):
        return site["name"]
    try:
        host = (urlparse(url if re.match(r"[a-z]+://", url, re.I) else "https://" + url).hostname or "").lower()
    except ValueError:
        host = ""
    host = re.sub(r"^(?:www|m)\.", "", host)
    if re.search(r"(?:^|\.)(?:youtube\.com|youtu\.be|youtube-nocookie\.com)$", host):
        return "YouTube"
    return host or "Other"


def site_hints(url, text):
    """Site-specific 'what to try' lines for a failed download."""
    site = detect_site(url)
    return [site["fail_tip"]] if site and site.get("fail_tip") else []


def normalize_link(token):
    """Accept links pasted without 'https://' when they clearly belong to a known site
    (e.g. 'fb.watch/abc', 'www.bilibili.com/video/BV...'). Returns the full link or None."""
    t = token.strip().strip("<>()[]\"'")
    if re.match(r"https?://", t, re.I):
        return t
    if "/" in t and re.match(r"(?:www\.|m\.)?[\w-]+(?:\.[\w-]+)+/", t) and detect_site(t):
        return "https://" + t
    return None


def describe_sites(urls):
    """Short text such as 'Detected: 2 Facebook, 1 Bilibili' for the line under the link box."""
    counts = {}
    for u in urls:
        site = detect_site(u)
        name = site["name"] if site else "other site"
        counts[name] = counts.get(name, 0) + 1
    return ", ".join(f"{n} {name}" for name, n in counts.items())


# --------------------------------------------------------------------------
# plain-language tips for common yt-dlp errors
# --------------------------------------------------------------------------
_HINTS = [(re.compile(p, re.I), t) for p, t in [
    (r"file check failed|cannot be read|shorter than expected|no audio track in|zero length|decoding error|is empty",
     "The finished file looks damaged or incomplete. Press Restart to download it again from scratch."),
    (r"sign in to confirm|not a bot|use --cookies",
     "The site wants proof you are a person. Set 'Cookies' (Save location panel) to a browser where you are "
     "logged in, then press Continue."),
    (r"ffmpeg.{0,40}(not found|not installed)|ffprobe.{0,40}(not found|not installed)|Postprocessing: ffprobe",
     "FFmpeg is missing or damaged. Close the app and run INSTALL.bat to repair it."),
    (r"HTTP Error 403|403: Forbidden",
     "The site refused the request (403). Press 'Update yt-dlp', then Continue. Cookies can also help."),
    (r"HTTP Error 429|Too Many Requests",
     "The site says you are sending too many requests (429). The app already waits before starting other "
     "downloads and runs one at a time for a while. Wait a few minutes, lower 'Parallel', then press Continue."),
    (r"Requested format is not available",
     "That quality is not offered for this video. Restart it with another code, e.g. 'Best compatible'."),
    (r"Unsupported URL",
     "yt-dlp does not recognise this link. Make sure it points to a video or audio page, not a home or search page. "
     "If the video plays in your browser, press F12 > Network, filter by 'm3u8' or 'mp4', and paste that direct "
     "stream address here instead."),
    (r"video unavailable|private video|been removed|not available in your country|members-only|"
     r"age-restricted|confirm your age",
     "The video may be private, removed, age-restricted or blocked in your country. Cookies from a logged-in "
     "browser sometimes help."),
    (r"permission denied|access is denied|winerror 5\b|errno 13",
     "Windows refused to write to the save folder. Pick another folder (e.g. Downloads) or close any program "
     "using the file."),
    (r"no space left|not enough space|winerror 112|errno 28|disk full",
     "The drive is full. Free some space or choose a folder on another drive, then press Continue."),
    (r"getaddrinfo|name or service not known|unable to connect|timed out|connection reset|connection aborted|"
     r"urlopen error|network is unreachable|remote end closed",
     "Network problem. Check your internet, VPN or firewall, then press Continue - the download resumes where it "
     "stopped."),
    (r"file name too long|winerror 206|errno 36",
     "The file path is too long for Windows. Choose a shorter save folder such as C:\\Music."),
    (r"conversion failed|postprocessing|invalid data found",
     "Converting the file failed and the partial file may be corrupt. Press Restart to download it again from "
     "scratch."),
    (r"unable to download|incomplete|content-length|fragment.{0,30}(fail|error|retr)",
     "The download was cut off. Press Continue to resume it; if that fails, press Restart."),
    (r"javascript|deno|n challenge|nsig|signature extraction",
     "yt-dlp could not solve the site's JavaScript challenge. Press 'Update yt-dlp'; if it persists, run "
     "INSTALL.bat to refresh Deno."),
    (r"unable to extract|extractor error|please report",
     "The site changed something. Press 'Update yt-dlp' first - this is usually fixed within a day or two."),
]]


def error_hints(text):
    tips = [tip for rx, tip in _HINTS if rx.search(text)]
    if not tips:
        tips = ["Press Continue to retry. If it fails again: Update yt-dlp, then Restart. "
                "'Full log' shows the technical output."]
    return tips[:4]
