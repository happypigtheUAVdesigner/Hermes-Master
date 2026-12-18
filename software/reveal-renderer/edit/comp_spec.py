"""Hermes & Perseus spec film edit: 21 bars at 109 BPM (~46 s), 1920x1080, 2.39:1 picture."""
import os, sys, math
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'comp.py')).read().split("if __name__ == '__main__':")[0])
ROOT = os.path.expanduser('~/mnt/HermesReveal')
OUTS = ROOT + '/spec/comp'
BARF = 60 / 109 * 4 * 24
# (bars, source, prefix, src_start, kind, overlay)
SEG = [
    (2, 'spec', 'D1', 0, 'day',   'mission'),
    (1, 'rev',  'B',  0, 'studio','phase1'),
    (1, 'rev',  'C',  0, 'ocean', 'record'),
    (1, 'rev',  'E',  0, 'ocean', 'target'),
    (1, 'rev',  'G',  20, 'ocean','hobby'),
    (2, 'spec', 'W1', 0, 'tunnel','tunnel'),
    (1, 'spec', 'P0', 0, 'studio','phase2'),
    (2, 'spec', 'O1', 0, 'ocean', 'speed'),
    (1, 'spec', 'M1', 0, 'day',   'simul'),
    (2, 'spec', 'T1', 0, 'thermal','quick'),
    (1, 'spec', 'F1', 0, 'day',   'loc:FOREST'),
    (1, 'spec', 'S1', 0, 'day',   'loc:ALASKA'),
    (1, 'spec', 'C1', 0, 'night', 'loc:CITY'),
    (1, 'spec', 'R1', 0, 'day',   'loc:OFFSHORE'),
    (1, 'spec', 'B1', 0, 'day',   'loc:COAST'),
    (2, None,   None, 0, 'end',   'end'),
]
CUTS = [0]
for sg in SEG: CUTS.append(int(round((sum(x[0] for x in SEG[:len(CUTS)])) * BARF)))
TOTALS = CUTS[-1]

def seg_at(f):
    for k in range(len(SEG)):
        if CUTS[k] <= f < CUTS[k + 1]: return k, f - CUTS[k], CUTS[k + 1] - CUTS[k]
    return len(SEG) - 1, f - CUTS[-2], CUTS[-1] - CUTS[-2]

def src_path(sg, i):
    src, pre, s0 = sg[1], sg[2], sg[3]
    d = ROOT + ('/final' if src == 'rev' else '/spec/final')
    p = f'{d}/{pre}_{s0 + i:04d}.png'
    if os.path.exists(p): return p
    # fallback: nearest existing frame of that shot (lets the edit run before every render is done)
    fs = sorted(x for x in os.listdir(d) if x.startswith(pre + '_')) if os.path.isdir(d) else []
    if not fs and os.path.isdir(ROOT + '/spec/preview'):
        d = ROOT + '/spec/preview'; fs = sorted(x for x in os.listdir(d) if x.startswith(pre + '_'))
    if not fs: return None
    return f'{d}/{fs[min(len(fs) - 1, int(i / max(1, sg[0] * BARF) * len(fs)))]}'

def lens(a):
    """Camera realism: slight barrel distortion + lateral chromatic aberration + halation."""
    h, w = a.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w / 2, h / 2; nx, ny = (xx - cx) / cx, (yy - cy) / cx
    r2 = nx * nx + ny * ny
    out = np.empty_like(a)
    for c, k in ((0, 0.0105), (1, 0.0095), (2, 0.0082)):
        sc = 1 - k * r2
        sx = np.clip(cx + nx * sc * cx, 0, w - 1).astype(np.int32); sy = np.clip(cy + ny * sc * cx, 0, h - 1).astype(np.int32)
        out[..., c] = a[sy, sx, c]
    lum = out.mean(-1, keepdims=True)
    hl = Image.fromarray((np.clip(lum - 0.75, 0, 1) * 4 * 255).astype(np.uint8)[..., 0]).resize((w // 6, h // 6)).filter(ImageFilter.GaussianBlur(5)).resize((w, h))
    out += (np.asarray(hl).astype(np.float32)[..., None] / 255) * np.array([0.10, 0.035, 0.0], np.float32)
    return out

def thermal(a, f):
    g = a.mean(-1)
    lo, hi = np.percentile(g, 2), np.percentile(g, 99.7)
    g = np.clip((g - lo) / max(hi - lo, 1e-3), 0, 1) ** 0.85
    g = g + RNG.normal(0, 0.035, g.shape).astype(np.float32)
    g = np.asarray(Image.fromarray((np.clip(g, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))).astype(np.float32) / 255
    return np.repeat(g[..., None], 3, -1) * np.array([0.97, 0.99, 1.0], np.float32)

def picture_spec(f):
    k, i, n = seg_at(f); sg = SEG[k]
    if sg[1] is None: return np.zeros((PH, PW, 3), np.float32), k, i, n
    p = src_path(sg, i)
    if p is None: return np.zeros((PH, PW, 3), np.float32), k, i, n
    a = np.asarray(Image.open(p).convert('RGB').resize((PW, PH), Image.LANCZOS)).astype(np.float32) / 255
    kind = sg[4]
    if kind == 'thermal': a = thermal(a, f)
    else:
        a = grade(a, f, 'C' if kind in ('ocean', 'day') else 'A')
        a = lens(a)
    fade = min(film_ease((i + 1) / 4), film_ease((n - i) / 4))
    if k == 0: fade = min(fade, film_ease(i / 18))
    return np.clip(a * fade, 0, 1), k, i, n

def film_ease(t): t = min(max(t, 0), 1); return t * t * (3 - 2 * t)

W_, G_ = (236, 238, 242), (150, 154, 162)
def overlay_spec(k, i, n):
    L = Image.new('RGBA', (W, H), (0, 0, 0, 0)); top, bot = PY, PY + PH
    tag = SEG[k][5]; a = win(i, 6, n - 4, 8, 6)
    if tag == 'mission':
        txt(L, (W / 2, bot - 150), 'BUILT FOR SPEED.', 'michroma', 40, 14, win(i, 8, 60, 10, 8), anchor='c')
        txt(L, (W / 2, bot - 150), 'DESIGNED TO SAVE LIVES.', 'michroma', 40, 14, win(i, 62, n - 3, 10, 6), anchor='c')
    elif tag == 'phase1':
        txt(L, (96, bot - 200), 'PHASE 01', 'mono400', 18, 6, a, G_)
        lockup(L, 420, bot - 120, 0.9, a)
    elif tag == 'record':
        txt(L, (96, bot - 300), 'GUINNESS WORLD RECORD', 'inter400', 18, 8, a, G_)
        txt(L, (96, bot - 272), 'FASTEST BATTERY-POWERED DUCTED-FAN RC AIRCRAFT', 'mono300', 15, 3, a, G_)
        w = txt(L, (92, bot - 236), '492.4', 'michroma', 132, 5, a)
        txt(L, (92 + w + 20, bot - 150), 'KM/H', 'inter300', 32, 8, a)
    elif tag == 'target':
        txt(L, (W - 96, bot - 236), 'HERMES TARGET', 'inter400', 18, 8, a, W_, 'r')
        txt(L, (W - 96, bot - 200), '519 KM/H', 'michroma', 74, 5, a, anchor='r')
        txt(L, (W - 96, bot - 106), '144 M/S  ·  MACH 0.42', 'mono300', 18, 4, a, G_, 'r')
    elif tag == 'hobby':
        txt(L, (W / 2, bot - 120), 'DESIGNED AND BUILT BY A HOBBYIST.', 'inter300', 26, 10, a, W_, 'c')
    elif tag == 'tunnel':
        txt(L, (96, top + 70), 'CONDITIONS USUALLY RESERVED', 'inter300', 22, 9, a, W_)
        txt(L, (96, top + 104), 'FOR PROFESSIONAL AEROSPACE HARDWARE', 'inter300', 22, 9, a, W_)
        txt(L, (96, bot - 110), '144 M/S   ·   MACH 0.42   ·   q ≈ 12.7 kPa', 'mono400', 18, 4, win(i, 20, n - 4, 10, 6), G_)
    elif tag == 'phase2':
        txt(L, (96, bot - 200), 'PHASE 02', 'mono400', 18, 6, a, G_)
        txt(L, (92, bot - 160), 'PERSEUS', 'michroma', 64, 30, a)
        txt(L, (96, bot - 70), 'TURBOJET  ·  SEARCH & RESCUE RECONNAISSANCE', 'mono300', 16, 4, a, G_)
    elif tag == 'speed':
        txt(L, (96, bot - 130), 'FIRST ON SCENE.', 'michroma', 40, 12, win(i, 8, 60, 10, 8))
        txt(L, (96, bot - 130), 'MORE SPEED. MORE RANGE.', 'michroma', 40, 12, win(i, 62, n - 3, 10, 6))
    elif tag == 'simul':
        d = ImageDraw.Draw(L); aa = int(255 * a * 0.85)
        for (x0, y0, x1, y1, lab) in ((300, top + 140, 860, bot - 120, 'ZONE A  ·  CREW'), (1060, top + 120, 1640, bot - 140, 'ZONE B  ·  PERSEUS')):
            for t_ in range(0, 1, 1):
                d.rectangle((x0, y0, x1, y1), outline=W_ + (aa,), width=2)
            for yy in range(y0 + 40, y1, 60): d.line((x0 + 20, yy, x1 - 20, yy), fill=W_ + (int(aa * 0.25),), width=1)
            txt(L, (x0, y0 - 34), lab, 'mono400', 16, 4, a, W_)
        txt(L, (W / 2, bot - 60), 'SIMULTANEOUS SEARCH', 'michroma', 30, 12, a, anchor='c')
    elif tag == 'quick':
        d = ImageDraw.Draw(L); aa = int(255 * a)
        cx, cy = W / 2 - 40, H / 2 + 10
        lock = film_ease((i - 40) / 20)
        bs = 260 - 170 * lock
        for (sx, sy) in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            x, y = cx + sx * bs / 2, cy + sy * bs / 2
            d.line((x, y, x - sx * 26, y), fill=W_ + (aa,), width=3); d.line((x, y, x, y - sy * 26), fill=W_ + (aa,), width=3)
        d.line((W / 2 - 14, H / 2, W / 2 + 14, H / 2), fill=W_ + (int(aa * 0.6),), width=1); d.line((W / 2, H / 2 - 14, W / 2, H / 2 + 14), fill=W_ + (int(aa * 0.6),), width=1)
        txt(L, (80, top + 40), 'IR  ·  WHITE HOT', 'mono400', 16, 4, a, W_)
        txt(L, (80, top + 64), f'ALT 62 M   ZOOM {1 + 5.4 * film_ease(min(1, i / 70)):.1f}x', 'mono300', 16, 3, a, G_)
        txt(L, (W - 80, top + 40), 'REC  00:14:%02d' % (int(i / 24) + 22), 'mono400', 16, 4, a, W_, 'r')
        pa = win(i, 58, n, 6, 1)
        txt(L, (cx + bs / 2 + 24, cy - bs / 2), 'PERSON DETECTED', 'mono400', 18, 4, pa, W_)
        txt(L, (cx + bs / 2 + 24, cy - bs / 2 + 28), 'CONF 0.94', 'mono300', 16, 3, pa, G_)
        ga = win(i, 72, n, 6, 1)
        txt(L, (80, bot - 96), 'GPS  -33.8561, 151.3157', 'mono400', 18, 4, ga, W_)
        txt(L, (80, bot - 68), 'SIGHTING SENT TO RESCUE CREW', 'mono300', 16, 4, ga, G_)
        txt(L, (W - 80, bot - 60), 'QUICK SEARCH', 'michroma', 30, 12, a, anchor='r')
    elif tag.startswith('loc:'):
        txt(L, (96, bot - 80), tag[4:], 'mono400', 18, 10, a, W_)
    elif tag == 'end':
        a1 = win(i, 2, 60, 10, 8)
        txt(L, (W / 2, H / 2 - 30), 'HERMES BREAKS A RECORD.', 'michroma', 34, 12, a1, anchor='c')
        txt(L, (W / 2, H / 2 + 30), 'PERSEUS SAVES LIVES.', 'michroma', 34, 12, win(i, 14, 60, 10, 8), W_, 'c')
        a2 = win(i, 62, 999, 10, 1)
        lockup(L, W / 2, H / 2 - 20, 1.2, a2)
        txt(L, (W / 2, H / 2 + 70), 'HERMES  ·  PERSEUS  ·  TALARIA', 'mono300', 16, 6, a2, G_, 'c')
        txt(L, (W / 2, bot - 40), 'COMPUTER-GENERATED RENDERS OF DESIGNS IN DEVELOPMENT', 'mono300', 13, 3, a2 * 0.8, (120, 124, 132), 'c')
    return L

def frame_spec(f):
    pic, k, i, n = picture_spec(f)
    if SEG[k][4] != 'thermal':
        pic = pic + RNG.normal(0, 0.014, (PH, PW, 1)).astype(np.float32) * (0.5 + pic.mean(-1, keepdims=True))
    canvas = np.zeros((H, W, 3), np.float32); canvas[PY:PY + PH] = np.clip(pic, 0, 1)
    img = Image.fromarray((canvas * 255 + 0.5).astype(np.uint8)).convert('RGBA')
    img.alpha_composite(overlay_spec(k, i, n))
    return img.convert('RGB')

if __name__ == '__main__':
    os.makedirs(OUTS, exist_ok=True)
    arg = sys.argv[1] if len(sys.argv) > 1 else 'test'
    if arg == 'all':
        w, nw = int(sys.argv[2]), int(sys.argv[3])
        for f in range(w, TOTALS, nw):
            p = f'{OUTS}/{f:04d}.png'
            if not os.path.exists(p): frame_spec(f).save(p)
    else:
        for f in [int(x) for x in arg.split(',')]: frame_spec(f).save(f'{OUTS}/test_{f:04d}.png')
    print('TOTAL', TOTALS)
