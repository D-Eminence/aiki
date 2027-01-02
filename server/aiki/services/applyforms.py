"""Reading application forms and building pre-filled links.

Only Google Forms are read from the web, and only from Google's own form hosts, so a pasted link can never make the
server fetch anything else. For every other kind of form the person pastes the questions.

Aiki never submits a form. It drafts the answers and hands the person a link that opens the form already filled in.
"""
from __future__ import annotations

import json
import re
from urllib.parse import quote, urlencode, urljoin, urlsplit, urlunsplit

import httpx

FORM_HOSTS = {"docs.google.com", "forms.gle"}
MAX_PAGE = 3 * 1024 * 1024
MAX_FIELDS = 120
MAX_LINK = 7500  # longer pre-filled links are refused by browsers and by Google
_URL = re.compile(r"https?://[^\s<>\"'`)\]}]+", re.I)
_DECLARE = re.compile(r"\b(declar\w*|consent\w*|agree\w*|i confirm|certify|terms and conditions|terms of|hereby|i accept|by submitting|subscribe\w*|newsletter)\b", re.I)
_KINDS = {0: "short", 1: "long", 2: "choice", 3: "dropdown", 4: "checkbox", 5: "scale", 7: "grid", 9: "date", 10: "time", 13: "file"}
PICK = {"choice", "dropdown", "checkbox", "scale"}


class FormError(Exception):
    """The form could not be read. The message is shown to the person."""


def links_in(text: str, limit: int = 10) -> list[str]:
    out: list[str] = []
    for m in _URL.finditer(text or ""):
        u = m.group(0).rstrip(".,;:!?*_")[:2000]
        if u not in out:
            out.append(u)
    return out[:limit]


def _parts(url: str):
    try:
        p = urlsplit(url)
        return p, (p.hostname or "").lower(), p.port
    except ValueError:
        return None, "", None


def is_google_form(url: str) -> bool:
    p, host, port = _parts(url)
    if not p or port not in (None, 443) or p.username or p.password:
        return False
    if host == "forms.gle":
        return True
    return host == "docs.google.com" and p.path.startswith("/forms/")


def same_call(url: str) -> str:
    """The link without the parts that change from one share to the next, to notice a call that is already listed."""
    p, host, _ = _parts(url)
    if not p:
        return url.strip().lower()
    path = p.path.rstrip("/")
    if host == "docs.google.com":
        path = re.sub(r"/(viewform|edit|formResponse)$", "", path)
        return host + path
    keep = "&".join(x for x in p.query.split("&") if x and not re.match(r"^(utm_|fbclid|igsh|igshid|gclid|si=|usp=|ref=)", x, re.I))
    return host.removeprefix("www.") + path + ("?" + keep if keep else "")


def web_client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(20, connect=10), follow_redirects=False,
                        headers={"User-Agent": "Mozilla/5.0 (compatible; Aiki form reader)", "Accept-Language": "en"})


def fetch_form(url: str) -> dict:
    """Reads a Google Form. Returns {source, url, title, about, fields}."""
    if url.lower().startswith("http://"):
        url = "https://" + url[7:]
    try:
        with web_client() as c:
            for _ in range(5):
                if not url.startswith("https://") or not is_google_form(url):
                    _, host, _ = _parts(url)
                    if host == "accounts.google.com":
                        raise FormError("This form asks you to sign in to Google before it shows the questions. Open it, copy the questions and paste them here.")
                    raise FormError("That link did not lead to a Google Form. Paste the questions here instead.")
                with c.stream("GET", url) as r:
                    if r.status_code in (301, 302, 303, 307, 308):
                        url = urljoin(url, r.headers.get("location", ""))
                        continue
                    if r.status_code in (401, 403):
                        raise FormError("This form is only open to some accounts. Open it, copy the questions and paste them here.")
                    if r.status_code >= 400:
                        raise FormError(f"Google did not open this form (error {r.status_code}). Check the link.")
                    raw = bytearray()
                    for chunk in r.iter_bytes():
                        raw += chunk
                        if len(raw) > MAX_PAGE:
                            raise FormError("This form is too large to read. Paste the questions here instead.")
                if urlsplit(url).path.endswith("/closedform"):
                    raise FormError("This form is closed and no longer takes responses.")
                return parse_form(raw.decode("utf-8", "replace"), url)
    except httpx.HTTPError as e:
        raise FormError("I could not reach Google to read this form. Try again in a moment.") from e
    raise FormError("That link redirected too many times. Paste the questions here instead.")


def is_tally(url: str) -> bool:
    p, host, _ = _parts(url)
    return host == "tally.so" and p.path.startswith("/r/")


def fetch_tally(url: str) -> dict:
    """Every page of a Tally form. The page carries all its questions for its own script, though it shows one page at a time."""
    p = urlsplit(url)
    url = urlunsplit(("https", "tally.so", p.path, "", ""))
    try:
        with web_client() as c, c.stream("GET", url) as r:
            if r.status_code != 200:
                raise FormError(f"That form did not open (error {r.status_code}). Check the link.")
            raw = bytearray()
            for chunk in r.iter_bytes():
                raw += chunk
                if len(raw) > MAX_PAGE:
                    raise FormError("This form is too large to read. Paste the questions here instead.")
    except httpx.HTTPError as e:
        raise FormError("I could not reach this form. Try again in a moment.") from e
    return parse_tally(raw.decode("utf-8", "replace"), url)


_TALLY_INPUT = {"INPUT_TEXT": "short", "INPUT_EMAIL": "short", "INPUT_LINK": "short", "INPUT_NUMBER": "short", "INPUT_PHONE_NUMBER": "short",
                "TEXTAREA": "long", "INPUT_DATE": "date", "INPUT_TIME": "time", "FILE_UPLOAD": "file", "SIGNATURE": "file"}
_TALLY_OPTION = {"MULTIPLE_CHOICE_OPTION": "choice", "MULTI_SELECT_OPTION": "checkbox", "CHECKBOX": "checkbox", "DROPDOWN_OPTION": "dropdown"}


def _tally_text(payload: dict) -> str:
    """The words of a block, without the styling Tally stores beside them."""
    parts = payload.get("safeHTMLSchema")
    if not isinstance(parts, list):
        return str(payload.get("text") or payload.get("title") or "")
    return "".join(x[0] for x in parts if isinstance(x, list) and x and isinstance(x[0], str))


def parse_tally(html: str, url: str) -> dict:
    found = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    try:
        props = json.loads(found.group(1))["props"]["pageProps"]
        blocks = [b for b in props["blocks"] if isinstance(b, dict)]
    except (AttributeError, ValueError, KeyError, TypeError) as e:
        raise FormError("I could not read the questions on that page. Paste them here instead.") from e
    if props.get("isClosed"):
        raise FormError("This form is closed and no longer takes responses.")
    reveals = any(b.get("type") == "CONDITIONAL_LOGIC" for b in blocks)   # a hidden question may be one that some answer brings up
    fields: list[dict] = []
    hidden: list[dict] = []
    groups: dict[str, dict] = {}
    title, page, name = "", 1, _text(props.get("name"), 200)
    for b in blocks:
        kind, data = b.get("type"), b.get("payload") if isinstance(b.get("payload"), dict) else {}
        if kind == "FORM_TITLE":
            name = _text(_tally_text(data), 200) or name
        elif kind == "PAGE_BREAK":
            page, title = page + 1, ""
        elif kind in ("TITLE", "LABEL"):
            title = _text(_tally_text(data), 500)
        elif len(fields) >= MAX_FIELDS or (data.get("isHidden") and not reveals):
            continue
        elif kind in _TALLY_INPUT or kind in _TALLY_OPTION:
            group = str(b.get("groupUuid") or b.get("uuid"))
            f = groups.get(group)
            if not f:
                label = _text(data.get("text"), 300)
                f = {"id": "", "entry": "", "title": title or label or "Question", "help": _text(data.get("placeholder"), 1000),
                     "type": _TALLY_INPUT.get(kind) or _TALLY_OPTION[kind], "required": bool(data.get("isRequired")), "options": [], "other": False, "page": page}
                if data.get("isHidden"):
                    f["help"], f["required"] = "Only shown for some earlier answers.", False
                    hidden.append(f)
                groups[group] = f
                fields.append(f)
                title = ""
            if kind in _TALLY_OPTION:
                if data.get("isOtherOption"):
                    f["other"] = True
                label = _text(data.get("text"), 300)
                if label and len(f["options"]) < 200:
                    f["options"].append(label)
    if not fields:
        raise FormError("I did not find any questions on that page. Paste the questions here instead.")
    for n, f in enumerate([f for f in fields if f not in hidden] + hidden, 1):   # the ones always shown are numbered first
        f["id"] = f"f{n}"
    return {"source": "web", "url": url, "title": name or "Application form", "about": "", "fields": fields}


def _text(v, limit: int) -> str:
    return re.sub(r"[ \t]+", " ", v).strip()[:limit] if isinstance(v, str) else ""


def _at(a, *path):
    for i in path:
        if not isinstance(a, list) or len(a) <= i:
            return None
        a = a[i]
    return a


def parse_form(html: str, url: str) -> dict:
    """The questions of a Google Form, from the data the page carries for its own script."""
    mark = html.find("FB_PUBLIC_LOAD_DATA_")
    start = html.find("[", mark) if mark >= 0 else -1
    if start < 0:
        raise FormError("I could not find questions on that page. It may need a sign-in. Paste the questions here instead.")
    try:
        data, _ = json.JSONDecoder().raw_decode(html[start:])
    except ValueError as e:
        raise FormError("I could not read the questions on that page. Paste them here instead.") from e
    fields: list[dict] = []
    about = [_text(_at(data, 1, 0), 3000)]
    page = 1
    for item in _at(data, 1, 1) or []:
        kind_no, title, help_ = _at(item, 3), _text(_at(item, 1), 500), _text(_at(item, 2), 1000)
        if kind_no == 8:
            page += 1
        entries = _at(item, 4)
        if not isinstance(entries, list):
            if title or help_:
                about.append(" ".join(x for x in (title, help_) if x))
            continue
        kind = _KINDS.get(kind_no, "short")
        for e in entries:
            entry = _at(e, 0)
            if not isinstance(entry, int):
                continue
            opts, other = [], False
            for o in _at(e, 1) or []:
                label = _text(_at(o, 0), 300)
                if label:
                    opts.append(label)
                elif _at(o, 4):
                    other = True
            name, k = title, kind
            if kind == "grid":
                row = _text(_at(e, 3, 0), 200)
                name, k = f"{title}: {row}" if row else title, "choice"
            fields.append({"id": f"f{len(fields) + 1}", "entry": str(entry), "title": name or "Question", "help": help_, "type": k,
                           "required": bool(_at(e, 2)), "options": opts[:200], "other": other, "page": page})
            if len(fields) >= MAX_FIELDS:
                break
        if len(fields) >= MAX_FIELDS:
            break
    if not fields:
        raise FormError("I did not find any questions on that page. Paste the questions here instead.")
    p = urlsplit(url)
    path = re.sub(r"/(edit|formResponse)$", "/viewform", p.path)
    return {"source": "google", "url": urlunsplit(("https", p.netloc, path, "", "")),
            "title": _text(_at(data, 1, 8), 200) or _text(_at(data, 3), 200) or "Application form",
            "about": "\n".join(x for x in about if x)[:6000], "fields": fields}


def is_declaration(field: dict) -> bool:
    """A tick that commits the person to something. Only they may make it."""
    if field.get("type") not in PICK:
        return False
    return bool(_DECLARE.search(" ".join([field.get("title", ""), field.get("help", ""), *field.get("options", [])])))


def fit_value(field: dict, value):
    """The value in the shape this field accepts, or None when the form would refuse it."""
    kind, opts = field.get("type"), field.get("options") or []
    if isinstance(value, list) and kind != "checkbox":
        value = ", ".join(str(v) for v in value)
    if kind in PICK and opts:
        lower = {o.strip().lower(): o for o in opts}
        if kind == "checkbox":
            picks = value if isinstance(value, list) else [value]
            out = [lower.get(str(v).strip().lower()) or (str(v).strip() if field.get("other") else None) for v in picks]
            out = [v for v in dict.fromkeys(out) if v]
            return out or None
        s = str(value).strip()
        return lower.get(s.lower()) or (s if field.get("other") and s else None)
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value)
    s = str(value if value is not None else "").strip()
    if not s:
        return None
    if kind == "date":
        return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else None
    if kind == "time":
        return s if re.fullmatch(r"\d{1,2}:\d{2}", s) else None
    return s[:8000]


def prefill(form: dict, answers: dict, email: str = "") -> tuple[str, list[str]]:
    """The form's link with the drafted answers in it, and the ids of answers that did not fit in the link."""
    if form.get("source") != "google" or not form.get("url"):
        return "", []
    head: list[tuple[str, str]] = [("usp", "pp_url")]
    if email:
        head.append(("authuser", email))
    link = form["url"] + "?" + urlencode(head, quote_via=quote)
    left: list[str] = []
    for f in form.get("fields") or []:
        a = (answers or {}).get(f["id"])
        if not a or f.get("type") == "file" or not f.get("entry"):
            continue
        name = "entry." + f["entry"]
        vals = a["value"] if isinstance(a.get("value"), list) else [a.get("value")]
        pairs: list[tuple[str, str]] = []
        for v in vals:
            if f.get("type") in PICK and f.get("options") and v not in f["options"]:
                pairs += [(name, "__other_option__"), (name + ".other_option_response", str(v))]
            else:
                pairs.append((name, str(v)))
        add = "&" + urlencode(pairs, quote_via=quote)
        if len(link) + len(add) > MAX_LINK:
            left.append(f["id"])
        else:
            link += add
    return link, left


PAGE_TYPES = ("short", "long", "choice", "dropdown", "checkbox", "date", "time", "file")


def page_form(url: str, title: str, about: str, fields: list[dict]) -> dict | None:
    """A form on any website, as the person's own "Aiki Fill" bookmark read it in their browser. Nothing is fetched here."""
    try:
        p = urlsplit(url.strip())
        if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
            return None
    except ValueError:
        return None
    out: list[dict] = []
    for f in fields[:MAX_FIELDS]:
        name = str(f.get("title") or "").strip()[:500]
        if not name:
            continue
        out.append({"id": f"f{len(out) + 1}", "key": f["key"], "entry": "", "title": name, "help": str(f.get("help") or "")[:1000],
                    "type": f.get("type") if f.get("type") in PAGE_TYPES else "short", "required": bool(f.get("required")),
                    "options": [str(o)[:300] for o in (f.get("options") or [])[:100]], "other": False, "page": 1})
    if not out:
        return None
    return {"source": "page", "url": url.strip(), "title": title.strip()[:200], "about": about.strip()[:3000], "fields": out}


def shape(form: dict) -> list:
    """What makes two readings of a page the same form."""
    return [(f.get("type"), f.get("title"), list(f.get("options") or [])) for f in (form or {}).get("fields") or []]
