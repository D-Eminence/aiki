"""Draws the app icons (web/src/icons/*.png) from the Aiki mark. Needs Playwright with Chromium:  python make_icons.py
The PNGs are committed, so this only has to run when the logo changes."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent / "src" / "icons"
INDIGO, MARIGOLD = "#3340A3", "#F4A524"
# the mark, drawn in a 96 x 96 box with its middle at (48, 48)
MARK = (f'<g fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round"><path d="M24 70L36 58.5"/><path d="M44 50.8L56 39.3"/></g>'
        f'<circle cx="68" cy="28" r="7" fill="{MARIGOLD}"/>')


def svg(size, *, tile, scale=1.0):
    """tile: 'round' = rounded square on a see-through background; 'full' = the colour runs to every edge (maskable and Apple icons)."""
    bg = f'<rect width="96" height="96" rx="24" fill="{INDIGO}"/>' if tile == "round" else f'<rect width="96" height="96" fill="{INDIGO}"/>'
    mark = f'<g transform="translate(48 48) scale({scale}) translate(-48 -48)">{MARK}</g>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 96 96">{bg}{mark}</svg>'


ICONS = {
    "icon-192.png": (192, "round", 1.0),
    "icon-512.png": (512, "round", 1.0),
    "maskable-512.png": (512, "full", 1.0),        # the mark stays inside the 80% circle that phones keep
    "apple-touch-icon.png": (180, "full", 1.15),   # iPhones round the corners themselves
}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROME") or None)
        for name, (size, tile, scale) in ICONS.items():
            pg = b.new_page(viewport={"width": size, "height": size})
            pg.set_content(f'<body style="margin:0;background:transparent">{svg(size, tile=tile, scale=scale)}</body>')
            pg.screenshot(path=str(OUT / name), omit_background=True)
            pg.close()
            print(name, size)
        b.close()
