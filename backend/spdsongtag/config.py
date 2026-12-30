from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit
import os
import re
from . import __version__


def authority_parts(authority):
    """Parse only a literal HTTP Host authority, never a URL or forwarded header."""
    if not isinstance(authority, str) or not authority or len(authority) > 512:
        return None
    if not authority.isascii() or any(ch.isspace() or ord(ch) < 33 for ch in authority):
        return None
    if any(ch in authority for ch in "/?#@\\%*,"):
        return None
    try:
        # urlsplit catches malformed brackets and out-of-range ports.
        parsed = urlsplit("//" + authority)
        port = parsed.port
        hostname = parsed.hostname
    except ValueError:
        return None
    if not hostname or parsed.path or parsed.query or parsed.fragment or parsed.username:
        return None
    if authority.startswith("["):
        if not re.fullmatch(r"\[[0-9a-fA-F:.]+\](?::[0-9]+)?", authority):
            return None
        try:
            if ip_address(hostname).version != 6:
                return None
        except ValueError:
            return None
        bare = "[" + hostname.lower() + "]"
    else:
        if not re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]+)?", authority):
            return None
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.?", hostname):
            return None
        bare = hostname.lower()
    if port == 0:
        return None
    return bare, port


@dataclass(frozen=True)
class Config:
    root: Path
    data: Path
    write_enabled: bool = False
    allowed_hosts: tuple[str, ...] = ("localhost", "127.0.0.1", "[::1]")
    secure_cookie: bool = False
    musicbrainz_url: str = "https://musicbrainz.org/ws/2"
    user_agent: str = f"SPDsongtag/{__version__} (https://github.com/spdpcbuild-dev/spdsongtag)"
    # For local/integration tests only. Never expose a custom endpoint to the browser.
    mb_interval: float = 1.1

    def __post_init__(self):
        if not self.allowed_hosts or any(authority_parts(value) is None for value in self.allowed_hosts):
            raise ValueError("SPDTAG_ALLOWED_HOSTS must contain explicit Host names or authorities, without URLs or wildcards")

    def host_allowed(self, authority):
        parts = authority_parts(authority)
        if parts is None:
            return False
        return any(parts == allowed or (parts[0] == allowed[0] and allowed[1] is None)
                   for allowed in map(authority_parts, self.allowed_hosts))

    def origin_allowed(self, origin, authority):
        # Non-browser clients without Origin are supported. CSRF token is still required
        # on authenticated mutations; no proxy-forwarded host or wildcard is trusted.
        if origin is None:
            return self.host_allowed(authority)
        if not isinstance(origin, str) or not origin.isascii() or not origin or any(ord(c) < 33 for c in origin):
            return False
        try:
            parsed = urlsplit(origin)
        except ValueError:
            return False
        if (parsed.scheme not in ("http", "https") or
                (self.secure_cookie and parsed.scheme != "https") or
                parsed.path or parsed.query or parsed.fragment or parsed.username is not None or parsed.password is not None):
            return False
        requested, source = authority_parts(authority), authority_parts(parsed.netloc)
        if not self.host_allowed(authority) or requested is None or source is None:
            return False
        # A proxy must preserve the public Host authority. Browser Origin omits
        # standard ports; treat explicit standard ports as equivalent.
        default_port = 443 if parsed.scheme == "https" else 80
        return requested[0] == source[0] and (requested[1] or default_port) == (source[1] or default_port)

    @classmethod
    def from_env(cls):
        def flag(k): return os.environ.get(k, "").lower() in {"1", "true", "yes"}
        return cls(
            root=Path(os.environ.get("SPDTAG_MUSIC_DIR", "/music")).absolute(),
            data=Path(os.environ.get("SPDTAG_DATA_DIR", "/data")).absolute(),
            write_enabled=flag("SPDTAG_WRITE_ENABLED"),
            allowed_hosts=tuple(x.strip() for x in os.environ.get("SPDTAG_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",") if x.strip()),
            secure_cookie=flag("SPDTAG_SECURE_COOKIE"),
        )
