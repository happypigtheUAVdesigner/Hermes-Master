import sys, os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import os as _os
sys.path.insert(0, _os.path.expanduser('~/mnt/HermesReveal/edit'))
from comp import font, tracked, mark_img, lockup, txt, line

ROOT = _os.path.expanduser('~/mnt/HermesReveal')
W, H = 1080, 1350
M = 72
WHITE = (238, 240, 244); GREY = (146, 150, 158); DIM = (110, 114, 122)
RNG = np.random.default_rng(11)

def bg(name):
    p = f'{ROOT}/ig/{name}.png'
    im = Image.open(p).convert('RGB').resize((W, H), Image.LANCZOS)
    a = np.asarray(im).astype(np.float32) / 255
    lum = (a @ np.array([0.2126, 0.7152, 0.0722], np.float32))[..., None]
    a = a + (1 - lum) ** 3 * np.array([-0.004, 0.002, 0.012], np.float32) + lum ** 3 * np.array([0.018, 0.008, -0.012], np.float32)
    a = np.clip(a, 0, 1); a = a * a * (3 - 2 * a) * 0.35 + a * 0.65
    hi = np.clip(lum - 0.62, 0, None) / 0.38 * a
    sm = Image.fromarray((np.clip(hi, 0, 1) * 255).astype(np.uint8)).resize((W // 4, H // 4))
    a += np.asarray(sm.filter(ImageFilter.GaussianBlur(18)).resize((W, H))).astype(np.float32) / 255 * 0.22
    y, x = np.mgrid[0:H, 0:W]
    r = np.sqrt(((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2)
    a *= np.clip(1 - 0.45 * np.clip(r - 0.45, 0, None) ** 1.5, 0, 1)[..., None]
    a += RNG.normal(0, 0.012, (H, W, 1)).astype(np.float32)
    return Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).convert('RGBA')

def grad(img, top=0, h=420, strength=0.85, from_bottom=False):
    g = np.zeros((H, W, 4), np.uint8)
    rng_ = np.linspace(1, 0, h) ** 1.6 * strength * 255
    if from_bottom: g[H - h:, :, 3] = rng_[::-1, None]
    else: g[top:top + h, :, 3] = rng_[:, None]
    img.alpha_composite(Image.fromarray(g))

def chrome(L, idx, total=7, swipe=True):
    txt(L, (M, 64), 'HERMES / SPEARHEAD 3.0', 'mono400', 17, 3, 0.85, GREY)
    txt(L, (W - M, 64), f'{idx:02d} / {total:02d}', 'mono400', 17, 3, 0.85, GREY, 'r')
    if swipe:
        x1 = W - M; y = H - 70
        line(L, x1 - 34, y, x1, y, 0.8, GREY, 2); line(L, x1 - 9, y - 7, x1, y, 0.8, GREY, 2); line(L, x1 - 9, y + 7, x1, y, 0.8, GREY, 2)
        txt(L, (x1 - 50, H - 82), 'SWIPE', 'inter400', 17, 5, 0.8, GREY, 'r')

def spec_rows(L, x, y, rows, w=520, gap=40, size=20):
    for k, (lab, val) in enumerate(rows):
        yy = y + k * gap
        txt(L, (x, yy), lab, 'mono300', size, 3, 1, GREY)
        txt(L, (x + w, yy), val, 'mono400', size, 3, 1, WHITE, 'r')
        line(L, x, yy + gap - 10, x + w, yy + gap - 10, 0.18)

slides = []

# 1 — cover
im = bg('cover'); grad(im, 0, 900, 1.0); grad(im, 0, 520, 0.6)
lockup(im, W / 2, 250, 1.05, 1.0)
txt(im, (W / 2, 330), 'SPEARHEAD 3.0', 'inter300', 26, 16, 1, (214, 216, 224), 'c')
grad(im, h=380, strength=0.85, from_bottom=True)
txt(im, (M, H - 230), 'A 3D-PRINTED, SINGLE-FAN UAV', 'inter300', 30, 4, 1, WHITE)
txt(im, (M, H - 186), 'BUILT TO BREAK A WORLD RECORD.', 'inter300', 30, 4, 1, WHITE)
chrome(im, 1)
slides.append(im)

# 2 — the record
im = bg('record'); grad(im, 0, 1000, 1.0); grad(im, 0, 640, 0.7)
chrome(im, 2)
txt(im, (M, 140), 'THE RECORD', 'michroma', 44, 10, 1)
line(im, M, 206, M + 140, 206, 0.6)
txt(im, (M, 236), 'FASTEST BATTERY-POWERED DUCTED-FAN RC AIRCRAFT', 'inter400', 19, 3, 1, (190, 194, 202))
w = txt(im, (M - 4, 268), '492.4', 'michroma', 80, 4, 1, (178, 182, 190))
txt(im, (M + w + 18, 312), 'KM/H  ·  CURRENT', 'inter300', 22, 5, 1, (190, 194, 202))
txt(im, (M, 392), 'HERMES TARGET', 'inter400', 19, 3, 1, WHITE)
w = txt(im, (M - 4, 424), '519', 'michroma', 112, 4, 1)
txt(im, (M + w + 18, 492), 'KM/H', 'inter300', 30, 6, 1)
txt(im, (M, 568), '144 M/S  ·  MACH 0.42  ·  RECORD ATTEMPT BY JUNE 2028', 'mono300', 18, 2, 1, (210, 214, 222))
slides.append(im)

# 3 — ogee wing (top view)
im = bg('top'); grad(im, h=520, strength=0.9, from_bottom=True); grad(im, 0, 260, 0.7)
chrome(im, 3)
txt(im, (M, H - 400), 'OGEE WING', 'michroma', 48, 12, 1)
txt(im, (M, H - 330), 'One smooth leading edge — no crank.', 'inter300', 24, 0, 1, (210, 212, 220))
spec_rows(im, M, H - 270, [('SPAN', '500 MM'), ('WING AREA', '0.156 M²'), ('LE SWEEP', '82° / 47° / 59°'), ('SECTION', 'NACA 64A009 OUTBOARD')], w=W - 2 * M)
slides.append(im)

# 4 — one fan
im = bg('rear'); grad(im, 0, 640, 0.92)
chrome(im, 4)
txt(im, (M, 170), 'ONE FAN', 'michroma', 48, 12, 1)
txt(im, (M, 240), 'Everything is built around a single EDF.', 'inter300', 24, 0, 1, (210, 212, 220))
spec_rows(im, M, 300, [('PROPULSION', 'SCHÜBELER DS-51 EDF'), ('INLET', 'Ø104 MM ANNULAR'), ('INLET AIDS', 'BLOW-IN DOORS'), ('ESC', 'YGE 205 HVT')], w=W - 2 * M)
slides.append(im)

# 5 — the numbers (head-on)
im = bg('head'); grad(im, 0, 520, 0.92); grad(im, h=520, strength=0.92, from_bottom=True)
chrome(im, 5)
txt(im, (M, 170), 'THE NUMBERS', 'michroma', 44, 10, 1)
cells = [('LENGTH', '667', 'MM'), ('SPAN', '500', 'MM'), ('ALL-UP MASS', '4289', 'G'),
         ('STATIC MARGIN', '8.8', '%'), ('WING LOADING', '27.4', 'KG/M²'), ('STALL', '21.0', 'M/S')]
cw = (W - 2 * M) / 3
for k, (lab, val, unit) in enumerate(cells):
    cx = M + (k % 3) * cw; cy = (250 if k < 3 else H - 330)
    txt(im, (cx, cy), lab, 'inter400', 16, 4, 1, GREY)
    w = txt(im, (cx - 2, cy + 30), val, 'michroma', 50, 2, 1)
    txt(im, (cx + w + 10, cy + 56), unit, 'inter300', 18, 3, 1, (200, 204, 212))
txt(im, (M, H - 170), 'Design values from the Spearhead 3.0 (rev T1) Fusion model.', 'inter300', 19, 0, 1, DIM)
slides.append(im)

# 6 — the build (nose macro)
im = bg('nose'); grad(im, h=640, strength=0.95, from_bottom=True)
chrome(im, 6)
txt(im, (M, H - 520), 'SELF-BUILT', 'michroma', 48, 12, 1)
for k, s_ in enumerate(['No funded lab. Hobby-grade electronics.',
                        'Printed on a friend\'s printer.',
                        'CFD self-taught in OpenFOAM, on a laptop.']):
    txt(im, (M, H - 445 + k * 40), s_, 'inter300', 25, 0, 1, (214, 216, 224))
spec_rows(im, M, H - 300, [('PRINTABLE PARTS', '46'), ('NOSE', 'CLEAR PC · DJI O4 CAMERA'), ('LIGHTS', 'WINGTIP NAV')], w=W - 2 * M)
slides.append(im)

# 7 — roadmap + CTA (pure black card)
im = Image.new('RGBA', (W, H), (4, 4, 6, 255))
n = RNG.normal(0, 3, (H, W, 1)); a = np.clip(np.asarray(im)[..., :3] + n, 0, 255).astype(np.uint8)
im = Image.fromarray(a).convert('RGBA')
chrome(im, 7, swipe=False)
txt(im, (M, 170), 'THE ROAD TO 519', 'michroma', 44, 8, 1)
steps = [('OCT 2026', 'Spearhead 3.0 design'), ('JAN 2027', 'PLA fit-check print + avionics'),
         ('FEB 2027', 'First flight — Singapore'), ('MAR–JUN 2027', 'Higher-speed testing — Australia'),
         ('JUN 2028', 'Guinness record attempt')]
x0 = M + 8; y0 = 300; gap = 112
line(im, x0, y0 + 8, x0, y0 + 8 + gap * (len(steps) - 1), 0.35)
d = ImageDraw.Draw(im)
for k, (when, what) in enumerate(steps):
    y = y0 + k * gap
    r = 7 if k in (0, len(steps) - 1) else 5
    d.ellipse((x0 - r, y + 8 - r, x0 + r, y + 8 + r), fill=WHITE + (255,) if k in (0, 4) else (12, 12, 14, 255), outline=WHITE + (255,), width=2)
    txt(im, (x0 + 40, y - 6), when, 'mono400', 18, 3, 1, GREY)
    txt(im, (x0 + 40, y + 22), what, 'inter300', 30, 0, 1, WHITE)
txt(im, (M, 900), 'Hermes breaks a record.', 'inter300', 34, 0, 1, WHITE)
txt(im, (M, 948), 'Its successor, Perseus, aims to save lives.', 'inter300', 34, 0, 1, (168, 172, 180))
line(im, M, 1060, W - M, 1060, 0.2)
lockup(im, W / 2, 1150, 0.62, 1.0)
txt(im, (W / 2, 1230), 'FOLLOW THE BUILD', 'inter400', 18, 10, 1, GREY, 'c')
slides.append(im)

os.makedirs(f'{ROOT}/instagram', exist_ok=True)
for k, s_ in enumerate(slides, 1):
    s_.convert('RGB').save(f'{ROOT}/instagram/Hermes_IG_{k:02d}.jpg', quality=95, subsampling=0)
print('done', len(slides))
