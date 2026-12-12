"""The app page carries its fonts inside it (base64), about half of the page. Served that way, every new version of the app is downloaded together
with letters that have not changed. Here the fonts are taken out of the page when it is served and handed out as their own files, named after their
content, so a browser keeps each one for good and a new version of the app only costs the app."""
import base64
import hashlib
import re

_FONT = re.compile(r"url\(\s*(['\"]?)data:font/woff2;base64,([A-Za-z0-9+/=]+)\1\s*\)")
NAME = re.compile(r"^[0-9a-f]{20}\.woff2$")
FILES: dict[str, bytes] = {}


def split(html: str) -> str:
    """The page with each embedded font replaced by the address /fonts/<name>.woff2 (the bytes are kept in FILES to be served)."""
    def one(m: re.Match) -> str:
        raw = base64.b64decode(m.group(2))
        name = hashlib.sha1(raw).hexdigest()[:20] + ".woff2"
        FILES[name] = raw
        return f"url(/fonts/{name})"
    return _FONT.sub(one, html)
