"""Builds the web app into ONE file, dist/aiki.html. The server can also call build() directly (it does on Vercel,
where dist/ is not deployed)."""
import glob, os
from pathlib import Path


def build(src) -> str:
    src = Path(src)
    r = lambda p: (src / p).read_text(encoding='utf-8')
    js = '\n'.join(Path(p).read_text(encoding='utf-8') for p in sorted(glob.glob(str(src / 'js' / '*.js'))))
    assert '</script' not in js.lower(), 'literal </script in JS'
    t = r('tpl.html')
    for k, v in (('/*FONTS*/', r('fonts.css')), ('/*TOKENS*/', r('tokens.css')), ('/*BASE*/', r('base.css')), ('/*APP*/', r('app.css')), ('/*JS*/', js)):
        t = t.replace(k, v)
    return t


if __name__ == '__main__':
    here = Path(__file__).resolve().parent
    t = build(here / 'src')
    os.makedirs(here / 'dist', exist_ok=True)
    (here / 'dist' / 'aiki.html').write_text(t, encoding='utf-8')
    js_lines = '\n'.join(Path(p).read_text(encoding='utf-8') for p in sorted(glob.glob(str(here / 'src' / 'js' / '*.js')))).count('\n')
    print('dist/aiki.html', len(t), 'bytes; js lines', js_lines)
