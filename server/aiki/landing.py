"""The welcome page people see at the home address before they have signed in.

Plain HTML and CSS (no framework), so it loads fast on a phone and a search engine or Google's reviewer can read it. People who
have signed in before, or who follow a link that carries `?app` or a `#/...` address, go straight to the app instead.
"""
from __future__ import annotations

import base64
import hashlib
import re
from functools import lru_cache
from html import escape
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse

from .config import get_settings
from .deps import ACCESS_COOKIE

HINT_COOKIE = "aiki_in"  # set by the web app (plain JS) once someone has signed in on this browser
APP = "/?app=1"

# links that carry a #/ address (confirm email, reset password, invite, Google sign-in result) must open the app
REDIRECT_JS = "function g(){if(location.hash.indexOf('#/')===0)location.replace('/?app=1'+location.hash)}g();addEventListener('hashchange',g);"


def wants_app(request: Request) -> bool:
    """True when `/` should open the app rather than the welcome page."""
    if not get_settings().landing_page:
        return True
    if request.url.query:
        return True
    c = request.cookies
    return bool(c.get(ACCESS_COOKIE) or c.get(HINT_COOKIE))


@lru_cache(maxsize=1)
def _fonts() -> str:
    """The Latin letters of the app's own fonts, taken from web/src/fonts.css so the page matches the app without another download."""
    css = Path(__file__).resolve().parent.parent.parent / "web" / "src" / "fonts.css"
    if not css.exists():
        return ""
    want = {("Plus Jakarta Sans", "400"), ("Plus Jakarta Sans", "600"), ("Plus Jakarta Sans", "700"), ("Bricolage Grotesque", "700")}
    out, seen = [], set()
    for m in re.finditer(r"@font-face\{(.*?)\}", css.read_text(encoding="utf-8"), re.S):
        b = m.group(1)
        fam, wt = re.search(r"font-family:'([^']+)'", b), re.search(r"font-weight:(\d+)", b)
        if not (fam and wt) or (fam.group(1), wt.group(1)) not in want or (fam.group(1), wt.group(1)) in seen:
            continue
        rng = re.search(r"unicode-range:([^;}]+)", b)
        if rng and not rng.group(1).strip().startswith("U+0020-007E"):
            continue  # keep only the Latin block of each weight
        seen.add((fam.group(1), wt.group(1)))
        out.append(b)
    return "".join("@font-face{" + b + "}" for b in out)


CSS = r"""
:root{color-scheme:light dark;--page:#FAF8F4;--sunken:#F2EEE7;--card:#FFFFFF;--hair:#E7E1D7;--strong:#8C8579;--ink:#1E1B18;--muted:#615B53;
--primary:#3340A3;--primary-hover:#2A3590;--on-primary:#FFFFFF;--soft:#E9EBFA;--on-soft:#262F7E;--accent:#F4A524;
--done-bg:#DFF1E7;--done-ink:#1F6B45;--review-bg:#EEE5F8;--review-ink:#5B2E91;--todo-bg:#EFEAE0;--todo-ink:#5A544B;
--high-bg:#FDE8D6;--high-ink:#9A4A0A;--med-bg:#FCF0CF;--med-ink:#7A5600;--prog-bg:#E4E8FB;--prog-ink:#26307E;
--shadow:0 1px 2px rgba(30,27,24,.06),0 1px 1px rgba(30,27,24,.04);--pop:0 12px 32px rgba(30,27,24,.14)}
@media (prefers-color-scheme:dark){:root{--page:#151419;--sunken:#1B1A21;--card:#1E1D24;--hair:#34333D;--strong:#7E7A8A;--ink:#F3F0EA;--muted:#A8A3B2;
--primary:#8E9AF5;--primary-hover:#A7B1FA;--on-primary:#0F1236;--soft:#262A55;--on-soft:#C9CFFF;--accent:#F4B13E;
--done-bg:#1C3A2B;--done-ink:#BFE8D0;--review-bg:#3A2A52;--review-ink:#E3D1F8;--todo-bg:#2C2A30;--todo-ink:#D6D1C8;
--high-bg:#4A3017;--high-ink:#FFD3A8;--med-bg:#43370F;--med-ink:#F6DD94;--prog-bg:#262A55;--prog-ink:#C9CFFF;
--shadow:0 1px 2px rgba(0,0,0,.45);--pop:0 12px 32px rgba(0,0,0,.55)}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
@media (prefers-reduced-motion:no-preference){html{scroll-behavior:smooth}}
body{margin:0;background:var(--page);color:var(--ink);font:400 16px/24px "Plus Jakarta Sans","Noto Sans",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;overflow-x:hidden}
h1,h2,h3{margin:0;font-family:"Bricolage Grotesque","Plus Jakarta Sans","Noto Sans",system-ui,sans-serif;font-weight:700;letter-spacing:-.02em}
p{margin:0}
a{color:inherit}
a:focus-visible,button:focus-visible{outline:2px solid var(--primary);outline-offset:2px}
.skip{position:absolute;left:-999px;top:8px;background:var(--primary);color:var(--on-primary);padding:10px 16px;border-radius:12px;z-index:5}
.skip:focus{left:8px}
.wrap{max-width:1200px;margin:0 auto;padding:0 clamp(20px,4vw,40px)}
.i{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round;flex:none}
.i.sm{width:16px;height:16px;stroke-width:2.2}
.eyebrow{font:600 12px/16px "Plus Jakarta Sans",system-ui,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:var(--primary)}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:10px;min-height:48px;padding:0 22px;border-radius:12px;border:1px solid transparent;font:600 15px/20px "Plus Jakarta Sans",system-ui,sans-serif;text-decoration:none;cursor:pointer}
.btn.p{background:var(--primary);color:var(--on-primary)}
.btn.p:hover{background:var(--primary-hover)}
.btn.s{border-color:var(--strong);color:var(--ink);background:transparent}
.btn.s:hover{background:var(--sunken)}
.btn.lg{min-height:52px;padding:0 24px;font-size:16px}
.btn.sm{min-height:44px;padding:0 18px;font-size:14px}
.chip{display:inline-block;padding:3px 10px;border-radius:999px;font:600 12px/16px "Plus Jakarta Sans",system-ui,sans-serif}
.c-review{background:var(--review-bg);color:var(--review-ink)}.c-done{background:var(--done-bg);color:var(--done-ink)}
.c-todo{background:var(--todo-bg);color:var(--todo-ink)}.c-high{background:var(--high-bg);color:var(--high-ink)}
.c-med{background:var(--med-bg);color:var(--med-ink)}.c-prog{background:var(--prog-bg);color:var(--prog-ink)}
.pill{display:inline-block;padding:9px 16px;border-radius:999px;background:var(--sunken);font:600 14px/20px "Plus Jakarta Sans",system-ui,sans-serif}
.mono{font:400 13px/20px ui-monospace,"SF Mono",Menlo,Consolas,monospace}
/* nav */
.nav{display:flex;align-items:center;gap:12px;padding-top:20px;padding-bottom:20px}
.brand{display:flex;align-items:center;gap:10px;text-decoration:none;min-height:44px}
.brand b{font:700 26px/1 "Bricolage Grotesque","Plus Jakarta Sans",sans-serif;letter-spacing:-.03em}
.links{display:flex;gap:8px;margin-left:28px}
.links a{display:inline-flex;align-items:center;min-height:44px;padding:0 14px;white-space:nowrap;color:var(--muted);text-decoration:none;font:600 14px/20px "Plus Jakarta Sans",system-ui,sans-serif}
.links a:hover{color:var(--primary)}
.nav .sp{flex:1}
/* hero */
.hero{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:56px 48px;align-items:center;padding-top:40px;padding-bottom:88px}
.hero-l{display:flex;flex-direction:column;align-items:flex-start;gap:28px}
.badge{display:inline-flex;align-items:center;gap:8px;padding:6px 14px 6px 10px;border-radius:999px;background:var(--soft);color:var(--on-soft);font:600 13px/20px "Plus Jakarta Sans",system-ui,sans-serif}
.badge i{width:8px;height:8px;border-radius:50%;background:var(--accent)}
h1{font-size:clamp(44px,6vw,76px);line-height:1.02;letter-spacing:-.03em}
h1 span{display:block}h1 .g{color:var(--primary)}
.stitch{margin-top:-12px}
.lead{max-width:520px;font-size:19px;line-height:30px;color:var(--muted)}
.cta{display:flex;flex-wrap:wrap;gap:12px}
.ticks{display:flex;flex-wrap:wrap;gap:8px 24px;color:var(--muted);font:500 14px/20px "Plus Jakarta Sans",system-ui,sans-serif}
.ticks span{display:inline-flex;align-items:center;gap:8px}
.ticks .i{color:var(--done-ink);width:18px;height:18px;stroke-width:2}
.panel{background:var(--soft);border-radius:28px;padding:clamp(16px,3vw,32px)}
.mock{background:var(--card);border:1px solid var(--hair);border-radius:20px;box-shadow:var(--pop);overflow:hidden;margin:0}
.mock-h{display:flex;align-items:center;gap:10px;padding:14px 18px;border-bottom:1px solid var(--hair);font:600 14px/20px "Plus Jakarta Sans",system-ui,sans-serif}
.mock-h small{margin-left:auto;font:500 12px/16px "Plus Jakarta Sans",system-ui,sans-serif;color:var(--muted)}
.mock-b{padding:20px 18px;display:flex;flex-direction:column;gap:16px}
.me{align-self:flex-end;max-width:82%;background:var(--soft);color:var(--on-soft);padding:12px 16px;border-radius:16px 16px 4px 16px;font:500 15px/22px "Plus Jakarta Sans",system-ui,sans-serif}
.helper{display:flex;gap:10px;align-items:flex-start}
.av{flex:none;width:34px;height:34px;border-radius:10px;background:var(--primary);color:var(--on-primary);display:inline-flex;align-items:center;justify-content:center}
.stack{flex:1;min-width:0;display:flex;flex-direction:column;gap:12px}
.say{background:var(--page);border:1px solid var(--hair);border-radius:16px 16px 16px 4px;padding:14px 16px;font-size:15px;line-height:22px}
.steps{margin-top:10px;display:flex;flex-direction:column;gap:8px;font:500 14px/20px "Plus Jakarta Sans",system-ui,sans-serif}
.steps div{display:flex;align-items:center;gap:8px}
.steps small{margin-left:auto;color:var(--muted);font-size:12px}
.steps .ok{color:var(--done-ink)}.steps .run{color:var(--primary)}
.ask{background:var(--card);border:1px solid var(--strong);border-radius:16px;padding:16px;display:flex;flex-direction:column;gap:12px}
.ask-h{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.ask-h strong{font:700 15px/20px "Plus Jakarta Sans",system-ui,sans-serif}
.ask-h .chip{margin-left:auto}
.mail{background:var(--sunken);border-radius:8px;padding:10px 12px;font:400 12.5px/20px ui-monospace,"SF Mono",Menlo,Consolas,monospace}
.acts{display:flex;flex-wrap:wrap;gap:8px}
.acts span{display:inline-flex;align-items:center;min-height:40px;padding:0 16px;border-radius:12px;font:600 14px/20px "Plus Jakarta Sans",system-ui,sans-serif}
.acts .a1{background:var(--primary);color:var(--on-primary)}.acts .a2{border:1px solid var(--strong)}.acts .a3{color:var(--muted);padding:0 10px}
/* apps band */
.apps{background:var(--sunken);border-top:1px solid var(--hair);border-bottom:1px solid var(--hair)}
.apps .wrap{display:flex;flex-wrap:wrap;align-items:center;gap:16px 36px;padding-top:28px;padding-bottom:28px}
.apps .lbl{font:600 11px/16px "Plus Jakarta Sans",system-ui,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.app{display:inline-flex;align-items:center;gap:10px;font:600 15px/20px "Plus Jakarta Sans",system-ui,sans-serif}
.app i{width:36px;height:36px;border-radius:10px;background:var(--card);border:1px solid var(--hair);display:inline-flex;align-items:center;justify-content:center;font:700 13px/1 "Plus Jakarta Sans",system-ui,sans-serif;font-style:normal;color:var(--on-soft)}
.apps .more{flex:1 1 220px;font-size:14px;line-height:20px;color:var(--muted);text-align:right}
/* sections */
.sec{padding-top:96px;padding-bottom:40px}
.sec.t72{padding-top:72px}
.head{display:flex;flex-direction:column;gap:12px;max-width:640px;margin-bottom:48px}
h2{font-size:clamp(30px,4vw,44px);line-height:1.08}
.head p{font-size:18px;line-height:28px;color:var(--muted)}
.grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px}
.grid4{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:20px}
.bento1{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,4fr);gap:20px;margin-bottom:20px}
.card{background:var(--card);border:1px solid var(--hair);border-radius:20px;padding:28px;display:flex;flex-direction:column;gap:14px;box-shadow:var(--shadow)}
.card.big{padding:32px}
.card h3{font-size:22px;line-height:28px;letter-spacing:-.01em}
.card.big h3{font-size:24px;line-height:30px}
.card p{color:var(--muted)}
.num{width:38px;height:38px;border-radius:50%;background:var(--soft);color:var(--on-soft);display:inline-flex;align-items:center;justify-content:center;font:700 16px/1 "Plus Jakarta Sans",system-ui,sans-serif}
.ico{width:44px;height:44px;border-radius:12px;background:var(--soft);color:var(--on-soft);display:inline-flex;align-items:center;justify-content:center}
.ico .i{width:22px;height:22px}
.row{display:flex;flex-wrap:wrap;gap:8px}
.mini{background:var(--page);border:1px solid var(--hair);border-radius:12px;padding:12px 14px;display:flex;flex-direction:column;gap:8px;font:600 15px/20px "Plus Jakarta Sans",system-ui,sans-serif}
.mini.line{flex-direction:row;align-items:center;gap:10px;font-weight:500;font-size:14px}
.mini.line .chip{margin-left:auto}
.mini.file{flex-direction:row;align-items:center;padding:10px 14px;font:400 13px/20px ui-monospace,"SF Mono",Menlo,Consolas,monospace}
.mini.file small{margin-left:auto;color:var(--muted);font:500 12px/16px "Plus Jakarta Sans",system-ui,sans-serif}
.bar{height:8px;border-radius:4px;background:var(--hair);display:block}
.todos{display:flex;flex-direction:column;gap:10px;margin-top:6px}
/* approval band */
.band{background:var(--primary);color:var(--on-primary);border-radius:28px;padding:clamp(28px,5vw,64px);display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:40px 56px;align-items:center}
.band .eyebrow{color:inherit;opacity:.82}
.band h2{font-size:clamp(30px,4vw,48px);line-height:1.06}
.band .txt{display:flex;flex-direction:column;gap:18px}
.band .txt>p{font-size:18px;line-height:28px;opacity:.92}
.band ul{list-style:none;margin:6px 0 0;padding:0;display:flex;flex-direction:column;gap:12px;font:500 16px/24px "Plus Jakarta Sans",system-ui,sans-serif}
.band li{display:flex;align-items:center;gap:12px}
.band .ask{border:0;color:var(--ink);padding:22px;gap:14px;box-shadow:var(--pop)}
.band .ask .acts span{min-height:44px}
.band .ask .acts .a1{background:var(--primary);color:var(--on-primary)}
/* kinds + simple */
.kind{gap:14px;padding:24px;box-shadow:none}
.kind h3{font-size:20px;line-height:26px}
.simple{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:40px 48px;border-top:1px solid var(--hair);padding-top:56px}
.simple div{display:flex;flex-direction:column;gap:12px}
.simple .i{width:28px;height:28px;color:var(--primary)}
.simple h3{font-size:22px;line-height:28px}
.simple p{color:var(--muted)}
/* final call */
.final{background:var(--sunken);border-radius:28px;padding:clamp(32px,6vw,72px);display:flex;flex-direction:column;align-items:center;text-align:center;gap:22px}
.final h2{font-size:clamp(34px,5vw,56px);line-height:1.04;letter-spacing:-.025em}
.final>p{max-width:480px;font-size:18px;line-height:28px;color:var(--muted)}
.composer{display:flex;align-items:center;gap:12px;width:100%;max-width:640px;background:var(--card);border:1px solid var(--strong);border-radius:20px;padding:10px 10px 10px 22px;text-decoration:none;color:var(--muted);box-shadow:var(--shadow)}
.composer span:first-child{flex:1;min-width:0;text-align:left;font-size:17px;line-height:24px}
.composer .btn{min-height:48px;padding:0 20px;pointer-events:none}
.final small{font:500 14px/20px "Plus Jakarta Sans",system-ui,sans-serif;color:var(--muted)}
/* footer */
footer{border-top:1px solid var(--hair);margin-top:56px}
footer .wrap{display:flex;flex-wrap:wrap;align-items:center;gap:16px 32px;padding-top:36px;padding-bottom:36px}
footer .brand b{font-size:22px}
footer .tag{font-size:14px;line-height:20px;color:var(--muted);margin-left:8px}
footer nav{display:flex;flex-wrap:wrap;gap:4px 8px;margin-left:auto}
footer nav a{display:inline-flex;align-items:center;min-height:44px;padding:0 12px;color:var(--muted);text-decoration:none;font:600 14px/20px "Plus Jakarta Sans",system-ui,sans-serif}
footer nav a:hover{color:var(--primary)}
footer .legal{flex-basis:100%;font-size:13px;line-height:20px;color:var(--muted)}
.logo-t{fill:#3340A3}.logo-d{stroke:#fff}.logo-o{fill:#F4A524}
@media (prefers-color-scheme:dark){.logo-t{fill:#272630}.logo-d{stroke:#8E9AF5}.logo-o{fill:#F4B13E}}
@media (max-width:1040px){.links{display:none}}
@media (max-width:900px){
.hero{grid-template-columns:minmax(0,1fr);padding-bottom:64px}
.grid3,.grid4,.simple{grid-template-columns:minmax(0,1fr)}
.grid4{grid-template-columns:repeat(2,minmax(0,1fr))}
.bento1,.band{grid-template-columns:minmax(0,1fr)}
.sec{padding-top:72px}.sec.t72{padding-top:56px}
.head{margin-bottom:32px}
footer nav{margin-left:-12px}
}
@media (max-width:560px){
.grid4{grid-template-columns:minmax(0,1fr)}
.cta .btn{width:100%}
.nav{gap:8px}
.lead{font-size:17px;line-height:26px}
.apps .more{text-align:left}
.card,.card.big{padding:22px}
.me{max-width:90%}
.composer{padding-left:16px}.composer span:first-child{font-size:16px}
}
"""

ICONS = """<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false"><defs>
<symbol id="mark" viewBox="0 0 96 96"><rect width="96" height="96" rx="24" class="logo-t"/><g fill="none" stroke-width="7" stroke-linecap="round" class="logo-d"><path d="M24 70L36 58.5"/><path d="M44 50.8L56 39.3"/></g><circle cx="68" cy="28" r="7" class="logo-o"/></symbol>
<symbol id="i-check" viewBox="0 0 24 24"><path d="M5 12l4 4 10-10"/></symbol>
<symbol id="i-arrow" viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></symbol>
<symbol id="i-mail" viewBox="0 0 24 24"><rect x="4" y="6" width="16" height="12" rx="2"/><path d="M4 8l8 6 8-6"/></symbol>
<symbol id="i-helper" viewBox="0 0 24 24"><rect x="5" y="8" width="14" height="10" rx="3"/><path d="M12 8V5M9 13v1M15 13v1"/><circle cx="12" cy="4" r="1"/></symbol>
<symbol id="i-spin" viewBox="0 0 24 24"><path d="M12 4a8 8 0 108 8"/></symbol>
<symbol id="i-doc" viewBox="0 0 24 24"><path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 12h5M10 16h5"/></symbol>
<symbol id="i-chase" viewBox="0 0 24 24"><path d="M4 12a8 8 0 0113.7-5.7L20 8.5M20 4v4.5h-4.5M20 12a8 8 0 01-13.7 5.7L4 15.5M4 20v-4.5h4.5"/></symbol>
<symbol id="i-bolt" viewBox="0 0 24 24"><path d="M13 3L5 14h6l-1 7 8-11h-6z"/></symbol>
<symbol id="i-folder" viewBox="0 0 24 24"><path d="M3 7h6l2 2h10v10H3z"/></symbol>
<symbol id="i-search" viewBox="0 0 24 24"><circle cx="11" cy="11" r="6"/><path d="M20 20l-4.2-4.2"/></symbol>
<symbol id="i-bag" viewBox="0 0 24 24"><path d="M6 8h12l1 12H5z"/><path d="M9 8a3 3 0 016 0"/></symbol>
<symbol id="i-book" viewBox="0 0 24 24"><path d="M4 5h6a2 2 0 012 2v12a2 2 0 00-2-2H4zM20 5h-6a2 2 0 00-2 2v12a2 2 0 012-2h6z"/></symbol>
<symbol id="i-users" viewBox="0 0 24 24"><circle cx="9" cy="9" r="3"/><path d="M3 19c0-3 3-5 6-5s6 2 6 5M16 6a3 3 0 010 6M18 14c2 .5 3 2 3 5"/></symbol>
<symbol id="i-brief" viewBox="0 0 24 24"><rect x="4" y="8" width="16" height="11" rx="2"/><path d="M9 8V6h6v2M4 13h16"/></symbol>
<symbol id="i-mic" viewBox="0 0 24 24"><rect x="9" y="4" width="6" height="10" rx="3"/><path d="M6 11a6 6 0 0012 0M12 17v3"/></symbol>
<symbol id="i-phone" viewBox="0 0 24 24"><rect x="7" y="3" width="10" height="18" rx="2.5"/><path d="M11 18h2"/></symbol>
<symbol id="i-chat" viewBox="0 0 24 24"><path d="M4 6h16v10H9l-5 4z"/><path d="M8 10h8"/></symbol>
<symbol id="i-globe" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M4 12h16M12 4c3 3 3 13 0 16M12 4c-3 3-3 13 0 16"/></symbol>
</defs></svg>"""


def _ic(name: str, cls: str = "") -> str:
    c = ("i " + cls).strip()
    return f'<svg class="{c}" aria-hidden="true"><use href="#i-{name}"/></svg>'


MARK = lambda n: f'<svg width="{n}" height="{n}" viewBox="0 0 96 96" aria-hidden="true"><use href="#mark"/></svg>'  # noqa: E731


def _body() -> str:
    I = _ic
    chk = I("check", "sm")
    return f"""
<a class="skip" href="#main">Skip to content</a>
<header class="wrap nav">
<a class="brand" href="/" aria-label="Aiki home">{MARK(32)}<b>aiki</b></a>
<nav class="links" aria-label="Main"><a href="#how">How it works</a><a href="#helpers">Helpers</a><a href="#applications">Applications</a><a href="#teams">Teams</a><a href="#ok">Your OK</a></nav>
<span class="sp"></span>
<a class="btn s sm" href="{APP}">Sign in</a>
<a class="btn p sm" href="{APP}">Start free</a>
</header>
<main id="main">
<section class="wrap hero" id="top">
<div class="hero-l">
<span class="badge"><i></i>Free for everyone, for now</span>
<h1><span>Say it once.</span><span class="g">Get it done.</span></h1>
<svg class="stitch" width="132" height="20" viewBox="0 0 132 20" aria-hidden="true"><path d="M3 16l36-5M52 10l36-5" stroke="var(--primary)" stroke-width="3.4" stroke-linecap="round" fill="none"/><circle cx="110" cy="4.5" r="4.5" fill="var(--accent)"/></svg>
<p class="lead">Aiki is a workspace where AI helpers do the work. They write, plan and chase for you, draft your applications and pitch decks, and sit beside your team's chat and calls. They always ask before anything leaves the app.</p>
<div class="cta"><a class="btn p lg" href="{APP}">Start free with Google{I("arrow")}</a><a class="btn s lg" href="#how">See how it works</a></div>
<div class="ticks"><span>{I("check")}No card needed</span><span>{I("check")}Works on your phone</span><span>{I("check")}Sign in with Google</span></div>
</div>
<div class="panel">
<figure class="mock" role="img" aria-label="Example chat: a person asks Aiki to summarise last week's sales and email it to Tunde. Aiki reads the file, writes the summary, drafts the email and asks Send, Edit first or Don't send.">
<div class="mock-h">{MARK(24)}Chat<small>Sales space</small></div>
<div class="mock-b">
<div class="me">Summarise last week's sales and email it to Tunde.</div>
<div class="helper"><span class="av">{I("helper")}</span><div class="stack">
<div class="say">On it. Here is what I am doing:<div class="steps">
<div class="ok">{I("check", "sm")}<span style="color:var(--ink)">Read <span class="mono">March-sales.csv</span></span><small>3s</small></div>
<div class="ok">{I("check", "sm")}<span style="color:var(--ink)">Wrote the summary</span><small>6s</small></div>
<div class="run">{I("spin", "sm")}<span style="color:var(--ink)">Drafting the email to Tunde</span><small>now</small></div></div></div>
<div class="ask"><div class="ask-h">{I("mail")}<strong>Send this email to Tunde?</strong><span class="chip c-review">Needs your OK</span></div>
<div class="mail">To: tunde@example.com<br>Subject: Last week's sales<br>Sales were up 12% on last week...</div>
<div class="acts"><span class="a1">Send</span><span class="a2">Edit first</span><span class="a3">Don't send</span></div></div>
</div></div></div></figure>
</div>
</section>

<section class="apps" aria-label="Apps Aiki connects to"><div class="wrap">
<span class="lbl">Connects to</span>
<span class="app"><i>Gm</i>Gmail</span><span class="app"><i>Gc</i>Google Calendar</span><span class="app"><i>Gd</i>Google Drive</span><span class="app"><i>Zm</i>Zoho Mail (replies)</span>
<span class="more">WhatsApp, Paystack, Notion and Slack are on the way.</span>
</div></section>

<section class="wrap sec" id="how">
<div class="head"><span class="eyebrow">How it works</span><h2>Three steps. No setup first.</h2><p>Tell Aiki what you need in plain words. A helper does the work, and you stay in charge of everything that leaves.</p></div>
<div class="grid3">
<div class="card"><span class="num">1</span><h3>Say what you need</h3><p>Type it the way you would tell a colleague. No forms, no settings to learn first.</p>
<div class="row"><span class="pill">Write a document</span><span class="pill">Plan my week</span><span class="pill">Analyse a sheet</span></div></div>
<div class="card"><span class="num">2</span><h3>Watch it get done</h3><p>A helper reads your files, writes, plans and chases. You see each step as it happens.</p>
<div class="steps"><div class="ok">{chk}<span style="color:var(--ink)">Read the sales sheet</span></div><div class="ok">{chk}<span style="color:var(--ink)">Wrote the summary</span></div><div class="run">{I("spin", "sm")}<span style="color:var(--ink)">Drafting the email</span></div></div></div>
<div class="card"><span class="num">3</span><h3>Approve what leaves</h3><p>Before anything is sent, a card shows exactly what will happen. You decide.</p>
<div class="acts"><span class="a1">Send</span><span class="a2">Edit first</span><span class="a3">Don't send</span></div></div>
</div></section>

<section class="wrap sec t72" id="helpers">
<div class="head"><span class="eyebrow">What your helpers do</span><h2>Real work, done in plain words.</h2></div>
<div class="bento1">
<div class="card big"><span class="ico">{I("doc")}</span><h3>Write it, plan it, analyse it</h3>
<p style="max-width:520px">Ask for a report, a letter or a checklist. Turn your to-dos and due dates into a clear week. Drop in a spreadsheet and get the totals, averages and top items back.</p>
<div class="row" style="margin-top:8px"><span class="pill">Write a document</span><span class="pill">Plan my week</span><span class="pill">Analyse a sheet</span><span class="pill">Summarise notes</span></div></div>
<div class="card big"><span class="ico">{I("chase")}</span><h3>To-dos that chase themselves</h3>
<p>Follow up finds what is overdue and writes the polite reminder. Nothing is sent until you say OK.</p>
<div class="todos">
<div class="mini"><span>Chase the three unpaid invoices</span><span class="row" style="gap:6px"><span class="chip c-high">High</span><span class="chip c-prog">In progress</span><span class="chip c-todo">Aiki</span></span></div>
<div class="mini"><span>Remind parents about the term report</span><span class="row" style="gap:6px"><span class="chip c-med">Medium</span><span class="chip c-todo">To do</span></span></div>
</div></div>
</div>
<div class="grid3">
<div class="card"><span class="ico">{I("bolt")}</span><h3>Routines that run on time</h3><p>Say "every Monday at 9" and it becomes a routine.</p>
<div class="mini line">Runs weekdays at 10:00 as Aiki.<span class="chip c-done">On</span></div></div>
<div class="card"><span class="ico">{I("folder")}</span><h3>Files it can read</h3><p>Add spreadsheets and notes. Helpers find the numbers and the main points.</p>
<div style="display:flex;flex-direction:column;gap:8px"><div class="mini file">March-sales.csv<small>Sales</small></div><div class="mini file">Staff-meeting.txt<small>Minutes</small></div></div></div>
<div class="card"><span class="ico">{I("search")}</span><h3>Research with sources</h3><p>Ask a question. A helper searches the web and shows where each answer came from.</p>
<div class="mini" style="padding:14px"><span class="bar" style="width:92%"></span><span class="bar" style="width:76%"></span><span class="row" style="gap:6px;align-items:center;margin-top:4px"><span style="font:600 11px/16px 'Plus Jakarta Sans',system-ui,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)">Sources</span><span class="chip" style="background:var(--soft);color:var(--on-soft)">1</span><span class="chip" style="background:var(--soft);color:var(--on-soft)">2</span></span></div></div>
<div class="card"><span class="ico">{I("chat")}</span><h3>Ask about your own work</h3><p>The chat can look across your workspace: to-dos, files, applications and team messages you can see.</p>
<div class="row"><span class="pill">What is overdue?</span><span class="pill">What did I apply for this week?</span></div></div>
<div class="card"><span class="ico">{I("doc")}</span><h3>Pitch decks for each call</h3><p>Ask for a deck written for one programme or investor. You get it as a PDF and a PowerPoint.</p>
<div style="display:flex;flex-direction:column;gap:8px"><div class="mini file">Pitch deck.pdf<small>PDF</small></div><div class="mini file">Pitch deck.pptx<small>Slides</small></div></div></div>
<div class="card"><span class="ico">{I("mic")}</span><h3>Talk instead of type</h3><p>Tap the mic and say what you need. Helpers can read your sheets, notes and the Drive files you pick.</p>
<div class="row"><span class="pill">Dictate</span><span class="pill">Upload a sheet</span><span class="pill">Pick from Drive</span></div></div>
</div></section>

<section class="wrap sec t72" id="applications">
<div class="head"><span class="eyebrow">Applications</span><h2>Grants, jobs and programmes, from link to reply.</h2><p>Send Aiki an opportunity and it drafts the form from what you have told it. You check it and press Submit yourself.</p></div>
<div class="grid4">
<div class="card kind"><span class="num">1</span><h3>Add it</h3><p>Paste a link or a screenshot, or share it from your phone. Find new searches for open calls that fit you.</p></div>
<div class="card kind"><span class="num">2</span><h3>Drafted from your facts</h3><p>Answers come from what you saved about you or your organisation. Aiki asks for what it does not know, and remembers it.</p></div>
<div class="card kind"><span class="num">3</span><h3>Soonest deadline first</h3><p>Every application sits in one list in date order, yours and your organisation's kept apart.</p></div>
<div class="card kind"><span class="num">4</span><h3>Fill, submit, follow up</h3><p>Put the answers on the form on your computer, submit it yourself, and turn on reply tracking to see who answered.</p></div>
</div></section>

<section class="wrap sec t72" id="teams">
<div class="head"><span class="eyebrow">For teams</span><h2>Your team, in the same place.</h2><p>Invite people to a workspace and the talking sits next to the work.</p></div>
<div class="grid3">
<div class="card"><span class="ico">{I("chat")}</span><h3>Team chat</h3><p>Channels, groups and direct messages, with unread counts.</p></div>
<div class="card"><span class="ico">{I("phone")}</span><h3>Calls and meetings</h3><p>Audio and video with screen sharing, shared notes and recording. Guests join by invitation with a PIN.</p></div>
<div class="card"><span class="ico">{I("check")}</span><h3>To-dos with reviews</h3><p>Assign work, hand it in, rate it with stars, and see streaks and a leaderboard.</p></div>
<div class="card"><span class="ico">{I("users")}</span><h3>Members and roles</h3><p>Owners, admins and members. Pause someone's access when you need to.</p></div>
<div class="card"><span class="ico">{I("book")}</span><h3>Polls, documents, policies</h3><p>Ask the team, keep shared documents, and record who has agreed to a policy.</p></div>
<div class="card"><span class="ico">{I("folder")}</span><h3>More than one workspace</h3><p>Keep your own work and each organisation's work apart, and switch in a tap.</p></div>
</div></section>

<section class="wrap sec t72" id="ok">
<div class="band">
<div class="txt"><span class="eyebrow">Ask before it leaves</span><h2>Nothing leaves without your OK.</h2>
<p>Anything that sends an email or deletes a file stops at a card first. You see exactly what will happen, then you decide.</p>
<ul><li>{I("check")}Emails send only after your OK</li><li>{I("check")}Every step is shown in plain words</li><li>{I("check")}Edit first, or choose Don't send</li></ul></div>
<div class="ask" role="img" aria-label="Example approval card: Send this reminder to Chika? with the buttons Send, Edit first and Don't send.">
<div class="ask-h">{I("mail")}<strong>Send this reminder to Chika?</strong><span class="chip c-review">Needs your OK</span></div>
<div class="mail">To: chika@example.com<br>Subject: Invoice 0042<br>Hi Chika, a quick reminder that invoice 0042 (₦45,000) is due on Friday.</div>
<div class="acts"><span class="a1">Send</span><span class="a2">Edit first</span><span class="a3">Don't send</span></div></div>
</div></section>

<section class="wrap sec t72">
<div class="head"><span class="eyebrow">Who it is for</span><h2>Set up for how you work.</h2><p>Pick the kind of work you do and Aiki starts with a first to-do you would recognise.</p></div>
<div class="grid4">
<div class="card kind"><span class="ico">{I("bag")}</span><h3>Shops and sellers</h3><div class="mini">Chase the three unpaid invoices</div></div>
<div class="card kind"><span class="ico">{I("book")}</span><h3>Schools and teachers</h3><div class="mini">Remind parents about the term report</div></div>
<div class="card kind"><span class="ico">{I("users")}</span><h3>Clubs and associations</h3><div class="mini">Send last meeting minutes to members</div></div>
<div class="card kind"><span class="ico">{I("brief")}</span><h3>Freelancers</h3><div class="mini">Draft proposal for the new project</div></div>
</div></section>

<section class="wrap sec t72">
<div class="simple">
<div>{I("phone")}<h3>Phone first</h3><p>Designed for a small screen first, with big buttons and text you can read outside.</p></div>
<div>{I("chat")}<h3>Plain words</h3><p>No jargon. A helper tells you "I read March-sales.csv", not what the software did behind the scenes.</p></div>
<div>{I("globe")}<h3>Your language</h3><p>Plain English today. Nigerian Pidgin, Hausa, Yoruba and Igbo are planned.</p></div>
<div>{I("bolt")}<h3>Install it like an app</h3><p>Add Aiki to your home screen from the browser. It opens straight to your work, with notifications if you turn them on.</p></div>
<div>{I("folder")}<h3>Works offline</h3><p>Open your to-dos, chats and recent documents with no connection. Changes sync when you are back.</p></div>
<div>{I("users")}<h3>Your own display name</h3><p>Choose the name people see. It can be different from the one on your Google account.</p></div>
</div></section>

<section class="wrap" style="padding-top:32px">
<div class="final"><h2>What should we get done?</h2><p>Sign in with Google, say what you need, and Aiki is on it.</p>
<a class="composer" href="{APP}"><span>Plan my week</span><span class="btn p">Start free{I("arrow")}</span></a>
<small>Free for everyone right now. No card needed.</small></div>
</section>
</main>
<footer><div class="wrap">
<a class="brand" href="/" aria-label="Aiki home">{MARK(28)}<b>aiki</b></a><span class="tag">Say it once. Get it done.</span>
<nav aria-label="Footer"><a href="/about">About</a><a href="/privacy">Privacy Policy</a><a href="/terms">Terms of Service</a></nav>
<p class="legal">Aiki's use of Google user data follows the Google API Services User Data Policy, including the Limited Use requirements.</p>
</div></footer>
"""


@lru_cache(maxsize=1)
def _page() -> tuple[str, str]:
    """The finished page and its Content-Security-Policy (the one inline script is allowed by its hash)."""
    s = get_settings()
    url = escape(s.base_url.rstrip("/") + "/")
    desc = "Aiki is a workspace where AI helpers do the work. Say it once, get it done. They write, plan and chase, draft applications and pitch decks, work beside your team's chat and calls, and always ask before anything leaves the app."
    h = base64.b64encode(hashlib.sha256(REDIRECT_JS.encode()).digest()).decode()
    html = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Aiki · Say it once. Get it done.</title>'
        f'<meta name="description" content="{escape(desc)}"><meta name="theme-color" content="#3340A3"><meta name="robots" content="index,follow">'
        f'<link rel="canonical" href="{url}">'
        + ('<link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/icons/apple-touch-icon.png"><meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="Aiki">' if s.pwa else '') +
        '<meta property="og:type" content="website"><meta property="og:site_name" content="Aiki"><meta property="og:title" content="Aiki · Say it once. Get it done.">'
        f'<meta property="og:description" content="{escape(desc)}"><meta property="og:url" content="{url}">'
        '<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' viewBox=\'0 0 96 96\'%3E%3Crect width=\'96\' height=\'96\' rx=\'24\' fill=\'%233340A3\'/%3E%3Cg fill=\'none\' stroke=\'%23fff\' stroke-width=\'7\' stroke-linecap=\'round\'%3E%3Cpath d=\'M24 70L36 58.5\'/%3E%3Cpath d=\'M44 50.8L56 39.3\'/%3E%3C/g%3E%3Ccircle cx=\'68\' cy=\'28\' r=\'7\' fill=\'%23F4A524\'/%3E%3C/svg%3E">'
        f"<style>{_fonts()}{CSS}</style><script>{REDIRECT_JS}</script></head><body>{ICONS}{_body()}</body></html>"
    )
    csp = (f"default-src 'none'; script-src 'sha256-{h}'; style-src 'unsafe-inline'; font-src data:; img-src data: 'self'; manifest-src 'self'; "
           "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
    return html, csp


def landing_response() -> HTMLResponse:
    html, csp = _page()
    return HTMLResponse(html, headers={"Content-Security-Policy": csp, "Cache-Control": "no-cache", "Vary": "Cookie", "X-Aiki-Page": "landing"})
