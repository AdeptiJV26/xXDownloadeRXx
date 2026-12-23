"""
Windows-DLP URL rules (standard library only; shared by app.py and Browser-Integration/bridge.py).

Links that arrive from a web page or from the browser extension are not typed by the person, so they get
stricter rules than links pasted into the app:

  * only http and https
  * no user name / password inside the link  (http://trusted.example@evil.example/ is a classic trick)
  * no address that points at THIS computer or the local network (localhost, 192.168.x.x, 10.x.x.x,
    169.254.x.x cloud-metadata addresses, ...) unless the person turned "Allow local-network links from the
    browser" on, because yt-dlp would happily fetch them and show the answer
  * every spelling of an IP address is understood (2130706433, 0x7f.1, 017700000001, [::ffff:127.0.0.1] ...)

Links typed or pasted straight into the app are not restricted here (people do use a NAS or a media server).
"""
import ipaddress
import re
import socket
from urllib.parse import urlparse

MAX_URL = 4096
_LOCAL_SUFFIXES = (".localhost", ".local", ".localdomain", ".internal", ".lan", ".home", ".home.arpa", ".corp",
                   ".intranet")
_LOCAL_NAMES = {"localhost", "ip6-localhost", "ip6-loopback", "broadcasthost", "metadata", "metadata.google.internal"}


def _parse_ipv4_part(p):
    """One dotted part of an IPv4 address in decimal, hex (0x..) or octal (0..). Returns an int or None."""
    if not p:
        return None
    try:
        if p[:2].lower() == "0x":
            return int(p[2:] or "0", 16)
        if len(p) > 1 and p[0] == "0":
            return int(p, 8)
        return int(p, 10) if p.isdigit() else None
    except ValueError:
        return None


def parse_ip(host):
    """Return an ipaddress object when `host` is written as an IP address in ANY common spelling, else None."""
    h = (host or "").strip().strip("[]").rstrip(".")
    if not h:
        return None
    if "%" in h:                                    # IPv6 zone id (fe80::1%eth0)
        h = h.split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        ip = None
    if ip is None and re.fullmatch(r"[0-9a-fA-FxX.]+", h):          # 2130706433, 0x7f.1, 0177.0.0.1 ...
        parts = h.split(".")
        if 1 <= len(parts) <= 4:
            nums = [_parse_ipv4_part(p) for p in parts]
            if None not in nums:
                total, ok = 0, True
                for n in nums[:-1]:
                    if n > 255:
                        ok = False
                        break
                    total = total * 256 + n
                last_bits = 8 * (5 - len(nums))
                if ok and nums[-1] < (1 << last_bits):
                    total = (total << last_bits) | nums[-1]
                    if total < (1 << 32):
                        ip = ipaddress.IPv4Address(total)
    if ip is not None and ip.version == 6:
        mapped = ip.ipv4_mapped or getattr(ip, "sixtofour", None)
        if mapped is not None:
            ip = mapped
    return ip


def is_local_address(ip):
    """True for anything that is not a normal public internet address."""
    return ip is not None and not ip.is_global


def host_is_local(host):
    """True when a host NAME or address clearly points at this PC or the local network."""
    h = (host or "").strip().strip("[]").rstrip(".").lower()
    if not h:
        return True
    ip = parse_ip(h)
    if ip is not None:
        return is_local_address(ip)
    if h in _LOCAL_NAMES or h.endswith(_LOCAL_SUFFIXES):
        return True
    return "." not in h and ":" not in h              # a bare name such as "nas" or "router" is a LAN name


def resolves_only_locally(host, timeout=None):
    """True when the name resolves ONLY to local / private addresses (DNS tricks such as 127.0.0.1.nip.io).
    A name that does not resolve is not reported here (the download will simply fail). Call from a worker thread."""
    try:
        old = socket.getdefaulttimeout()
        if timeout:
            socket.setdefaulttimeout(timeout)
        try:
            infos = socket.getaddrinfo(host, None)
        finally:
            socket.setdefaulttimeout(old)
    except OSError:
        return False
    addrs = {i[4][0] for i in infos}
    ips = [parse_ip(a) for a in addrs]
    ips = [i for i in ips if i is not None]
    return bool(ips) and all(is_local_address(i) for i in ips)


def check_link(url, allow_local=False):
    """Check a link that came from a browser. Returns (clean_url, reason): clean_url is '' when it is refused and
    `reason` then says why in plain words."""
    u = str(url or "").strip()
    if not u:
        return "", "empty link"
    if len(u) > MAX_URL:
        return "", "link too long"
    if re.search(r"[\x00-\x20\x7f]", u):
        return "", "link contains spaces or control characters"
    try:
        p = urlparse(u)
        host = p.hostname
        p.port                      # reading it raises ValueError for a malformed port
    except ValueError:
        return "", "not a valid link"
    if p.scheme.lower() not in ("http", "https") or not host:
        return "", "only http and https links are accepted"
    if p.username is not None or p.password is not None or "@" in (p.netloc or ""):
        return "", "links with a user name or password in the address are not accepted"
    if not allow_local and host_is_local(host):
        return "", "address points to this PC or the local network"
    return u, ""


def clean_link(url, allow_local=False):
    return check_link(url, allow_local)[0]
