import base64, glob, os, io
from fontTools import subset
from fontTools.ttLib import TTFont
NM='node_modules/@fontsource'
BASE=list(range(0x20,0x7F))+list(range(0xA0,0x100))+list(range(0x100,0x180))+[0x2013,0x2014,0x2018,0x2019,0x201C,0x201D,0x2022,0x2026,0x2190,0x2191,0x2192,0x2193,0x2212,0x00D7,0x20A6,0x2713]
VIET=list(range(0x1E00,0x1F00))+[0x0300,0x0301,0x0302,0x0303,0x0304,0x0309,0x0323]
AFR=[ord(c) for c in "ɓɗƙƴɛɔŋƁƊƘƳƐƆŊẹọṣịụṅẸỌṢỊỤṄ₦"]+[0x0300,0x0301,0x0302,0x0303,0x0304,0x030C,0x0323,0x0329]+list(range(0x1E00,0x1F00))
def sub(path, unis):
    opt=subset.Options(); opt.flavor='woff2'; opt.layout_features=['kern','liga','calt','ccmp','locl','mark','mkmk']; opt.notdef_outline=False; opt.name_IDs=[1,2]; opt.hinting=False
    f=TTFont(path); s=subset.Subsetter(opt); s.populate(unicodes=unis); s.subset(f)
    cm=set(f.getBestCmap()); 
    if len(cm)<3: return None,None
    b=io.BytesIO(); f.flavor='woff2'; f.save(b); return b.getvalue(), sorted(cm)
def ranges(cps):
    out=[];a=b=None
    for c in cps:
        if a is None: a=b=c
        elif c==b+1: b=c
        else: out.append((a,b)); a=b=c
    if a is not None: out.append((a,b))
    return ', '.join(f'U+{x:04X}' if x==y else f'U+{x:04X}-{y:04X}' for x,y in out)
faces=[];total=0
def add(family,weight,path,unis):
    global total
    data,cps=sub(path,unis)
    if not data: return
    total+=len(data); faces.append(f"@font-face{{font-family:'{family}';font-style:normal;font-weight:{weight};font-display:swap;src:url(data:font/woff2;base64,{base64.b64encode(data).decode()}) format('woff2');unicode-range:{ranges(cps)}}}")
    print(f'{family} {weight} {os.path.basename(path)} -> {len(data)}B, {len(cps)} glyphs')
for w in (400,600,700):
    for sbs in ('latin','latin-ext','vietnamese'):
        p=f'{NM}/plus-jakarta-sans/files/plus-jakarta-sans-{sbs}-{w}-normal.woff2'
        add('Plus Jakarta Sans',w,p,BASE+VIET)
for sbs in ('latin','latin-ext','vietnamese'):
    add('Bricolage Grotesque',700,f'{NM}/bricolage-grotesque/files/bricolage-grotesque-{sbs}-700-normal.woff2',BASE+VIET)
add('JetBrains Mono',400,f'{NM}/jetbrains-mono/files/jetbrains-mono-latin-400-normal.woff2',BASE)
for w in (400,600,700):
    for sbs in ('latin','latin-ext','vietnamese'):
        add('Noto Sans',w,f'{NM}/noto-sans/files/noto-sans-{sbs}-{w}-normal.woff2',AFR)
open('../src/fonts.css','w').write('\n'.join(faces))
print('total woff2 bytes',total,'css bytes',os.path.getsize('../src/fonts.css'))
