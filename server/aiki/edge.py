"""Answers that are the same for everyone can be kept by Vercel's network in the city nearest the person, so they do not travel to the
server and back each time (from Nigeria that trip is most of the wait). Every deploy has its own store there, so a new version is never
hidden behind an old one. Only for answers that do not depend on who is asking: no cookie is read for them and none is set.
Other hosts ignore the Vercel-only header."""
DAY, YEAR = 86400, 31536000
ASK_AGAIN = "public, max-age=0, must-revalidate"   # for the browser: always ask (and be answered from nearby)


def headers(seconds: int = DAY, browser: str = ASK_AGAIN) -> dict[str, str]:
    return {"Cache-Control": browser, "Vercel-CDN-Cache-Control": f"max-age={seconds}"}
