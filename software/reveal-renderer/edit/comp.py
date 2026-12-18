"""Composite the Hermes Spearhead 3.0 reveal: grade, bloom, grain, letterbox, typography."""
import sys, os, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

import os as _os
ROOT = _os.path.expanduser('~/mnt/HermesReveal')
S = ROOT + '/edit'
SRC = ROOT + '/final'
OUT = ROOT + '/comp79'
F = S + '/fonts/'
W, H = 1920, 1080
PW, PH = 1920, 804            # 2.39:1 picture
PY = (H - PH) // 2            # 138
FPS = 24

# cuts on bar lines at 79 BPM ("Feel It Still", Portugal. The Man): one beat = 18.23 frames, one bar = 72.92 frames @24fps
BPM = 79.0
BAR = FPS * 60 / BPM * 4
_bars = [1, 1, 1, 1, 1, 1, 2]          # A..F one bar each, G (flyby + end card) two bars
_names = 'ABCDEFG'
_edges = [round(sum(_bars[:k]) * BAR) for k in range(len(_bars) + 1)]   # 0,73,146,219,292,365,438,583
SHOTS = [(n, _edges[k + 1] - _edges[k]) for k, n in enumerate(_names)]
ORIG = {'A': 72, 'B': 72, 'C': 72, 'D': 60, 'E': 60, 'F': 60, 'G': SHOTS[-1][1]}   # text authored for these lengths (G re-authored on the 79 grid)
AVAIL = {'A': 72, 'B': 72, 'C': 72, 'D': 73, 'E': 73, 'F': 73, 'G': 163}          # rendered frames per shot
START = {}
_t = 0
for n, c in SHOTS:
    START[n] = _t; _t += c
TOTAL = _t  # 583 = 24.29 s

def font(name, size): return ImageFont.truetype(F + name + '.ttf', size)
MARK = Image.open(S + '/mark.png').convert('RGBA')

def ease(t): t = min(max(t, 0), 1); return t * t * (3 - 2 * t)
def eout(t): t = min(max(t, 0), 1); return 1 - (1 - t) ** 3
def win(f, a, b, fin=8, fout=8):
    """alpha envelope: fade in from a, out ending at b"""
    if f < a or f > b: return 0.0
    return min(ease((f - a) / fin) if fin else 1, ease((b - f) / fout) if fout else 1)

def tracked(draw, xy, text, fnt, track, fill, anchor='l'):
    x, y = xy
    widths = [fnt.getlength(ch) for ch in text]
    total = sum(widths) + track * (len(text) - 1)
    if anchor == 'c': x -= total / 2
    elif anchor == 'r': x -= total
    for ch, w in zip(text, widths):
        draw.text((x, y), ch, font=fnt, fill=fill)
        x += w + track
    return total

def txt(layer, xy, text, fname, size, track=0, alpha=1.0, color=(236, 238, 242), anchor='l', dy=0):
    if alpha <= 0.002: return 0
    d = ImageDraw.Draw(layer)
    return tracked(d, (xy[0], xy[1] + dy), text, font(fname, size), track, color + (int(255 * alpha),), anchor)

def line(layer, x0, y0, x1, y1, alpha, color=(236, 238, 242), w=1):
    if alpha <= 0.002: return
    ImageDraw.Draw(layer).line((x0, y0, x1, y1), fill=color + (int(255 * alpha),), width=w)

def mark_img(h, alpha):
    m = MARK.resize((int(MARK.width * h / MARK.height), h), Image.LANCZOS)
    a = np.array(m).astype(np.float32); a[..., 3] *= alpha
    return Image.fromarray(a.astype(np.uint8))

def lockup(layer, cx, cy, scale, alpha, track_extra=0):
    """Hermes logo: mark left, wide-tracked HERMES wordmark right."""
    if alpha <= 0.002: return
    mh = int(78 * scale)
    fs = int(54 * scale)
    fnt = font('michroma', fs)
    tr = int((34 + track_extra) * scale)
    word = 'HERMES'
    ww = sum(fnt.getlength(c) for c in word) + tr * (len(word) - 1)
    m = mark_img(mh, alpha)
    gap = int(44 * scale)
    total = m.width + gap + ww
    x0 = cx - total / 2
    layer.alpha_composite(m, (int(x0), int(cy - mh / 2)))
    d = ImageDraw.Draw(layer)
    asc, desc = fnt.getmetrics()
    tracked(d, (x0 + m.width + gap, cy - fs * 0.62), word, fnt, tr, (240, 241, 244, int(255 * alpha)))

# ---------------------------------------------------------------- picture
RNG = np.random.default_rng(7)
VIG = None
def vignette():
    global VIG
    if VIG is None:
        y, x = np.mgrid[0:PH, 0:PW]
        r = np.sqrt(((x - PW / 2) / (PW / 2)) ** 2 + ((y - PH / 2) / (PH / 2 * 1.15)) ** 2)
        VIG = np.clip(1 - 0.42 * np.clip(r - 0.35, 0, None) ** 1.6, 0, 1)[..., None].astype(np.float32)
    return VIG

def load(shot, i):
    p = f'{SRC}/{shot}_{i:04d}.png'
    im = Image.open(p).convert('RGB').resize((PW, PH), Image.LANCZOS)
    return np.asarray(im).astype(np.float32) / 255.0

def grade(a, f, shot='A'):
    ocean = shot in 'CEG'
    # gentle S-curve + cool shadows / warm highlights
    a = np.clip(a, 0, 1)
    lum = (a @ np.array([0.2126, 0.7152, 0.0722], np.float32))[..., None]
    a = a + (1 - lum) ** 3 * np.array([-0.004, 0.002, 0.012], np.float32) + lum ** 3 * np.array([0.018, 0.008, -0.012], np.float32)
    a = np.clip(a, 0, 1)
    if ocean:
        # filmic dusk grade: pull exposure, deepen water, warm the highlights
        a = a * 0.9
        a = a * a * (3 - 2 * a) * 0.6 + a * 0.4
        a = a + lum ** 2 * np.array([0.035, 0.012, -0.02], np.float32) + (1 - lum) ** 2 * np.array([-0.01, 0.0, 0.012], np.float32)
        a = np.clip(a, 0, 1)
        thr = 0.86
    else:
        a = a * a * (3 - 2 * a) * 0.35 + a * 0.65
        thr = 0.62
    # bloom
    hi = np.clip(lum - thr, 0, None) / (1 - thr) * a
    small = Image.fromarray((np.clip(hi, 0, 1) * 255).astype(np.uint8)).resize((PW // 4, PH // 4), Image.BILINEAR)
    b1 = np.asarray(small.filter(ImageFilter.GaussianBlur(6)).resize((PW, PH), Image.BILINEAR)).astype(np.float32) / 255
    b2 = np.asarray(small.filter(ImageFilter.GaussianBlur(22)).resize((PW, PH), Image.BILINEAR)).astype(np.float32) / 255
    a = a + b1 * 0.28 + b2 * 0.22 * np.array([0.9, 0.95, 1.05], np.float32)
    if not ocean:
        # studio atmosphere: a wide, faint veil of scattered light (replaces volumetric haze)
        src = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).resize((PW // 8, PH // 8), Image.BILINEAR)
        veil = np.asarray(src.filter(ImageFilter.GaussianBlur(14)).resize((PW, PH), Image.BILINEAR)).astype(np.float32) / 255
        a = a + veil * 0.16 * np.array([0.92, 0.96, 1.04], np.float32)
    a = a * vignette()
    if ocean:
        # darken the top band and lower third so small type stays legible over the bright sky / sea
        yy = np.linspace(0, 1, PH, dtype=np.float32)[:, None, None]
        a = a * (1 - 0.45 * np.clip(1 - yy / 0.16, 0, 1) ** 1.5 - 0.45 * np.clip((yy - 0.62) / 0.38, 0, 1) ** 1.4)
    return a

def picture(f):
    for n, c in SHOTS:
        if START[n] <= f < START[n] + c:
            i = f - START[n]; break
    # G: source delayed 2 frames (held under the fade-in) so the closest pass (src 53) lands on G beat 3 (i = 55.2)
    si = max(0, i - 2) if n == 'G' else i
    a = grade(load(n, min(si, AVAIL[n] - 1)), f, n)
    # transitions: dip through black at shot boundaries
    if n == 'A':
        k = ease(i / 20)
    else:
        k = ease((i + 1) / 5)
    if n != 'G':
        k *= ease((c - 1 - i + 1) / 4)
    else:
        # end: dim for end card
        k *= 1 - 0.86 * ease((i - 79) / 14)   # fully dim on G beat 5 (end card)
    return np.clip(a * k, 0, 1), n, i

# ---------------------------------------------------------------- type
GREY = (150, 154, 162)
def overlay(f, n, i):
    i = i * ORIG[n] / dict(SHOTS)[n]   # text timings were authored for the original shot lengths
    L = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    top, bot = PY, PY + PH
    # persistent technical slate (B..F)
    if n in 'BCDEF':
        a = win(f, START['B'] + 4, START['G'] - 2, 8, 5) * 0.75
        txt(L, (64, top + 40), 'HERMES / SPEARHEAD 3.0', 'mono400', 15, 3, a, GREY)
        txt(L, (64, top + 62), 'PROTOTYPE 04 · REV T1', 'mono300', 15, 3, a, GREY)
        txt(L, (W - 64, top + 40), 'PHASE 01 · ELECTRIC DUCTED FAN', 'mono300', 15, 3, a, GREY, 'r')
        shot_no = 'ABCDEFG'.index(n)
        txt(L, (W - 64, top + 62), f'0{shot_no}/05', 'mono300', 15, 3, a, GREY, 'r')

    if n == 'A':
        a = win(i, 26, 71, 14, 10)
        txt(L, (W / 2, bot - 120), 'TALARIA  PRESENTS', 'inter300', 22, 14, a, (220, 222, 228), 'c', dy=(1 - eout((i - 26) / 20)) * 10)

    if n == 'B':
        a = win(i, 10, 71, 14, 6)
        te = 26 * eout((i - 10) / 60)
        lockup(L, W / 2, top + 135, 1.25, a, track_extra=te)
        a2 = win(i, 26, 71, 12, 6)
        txt(L, (W / 2, top + 212), 'SPEARHEAD 3.0', 'inter300', 24, 18, a2, (210, 212, 220), 'c')

    if n == 'C':
        a = win(i, 6, 71, 10, 6)
        v = 519 * eout((i - 8) / 34)
        x = 96; y = bot - 270
        txt(L, (x, y), 'TARGET SPEED', 'inter400', 20, 9, a, GREY)
        line(L, x, y + 38, x + 60 + 300 * eout((i - 6) / 26), y + 38, a * 0.6)
        w = txt(L, (x - 4, y + 54), f'{v:0.0f}', 'michroma', 112, 6, a)
        txt(L, (x + w + 20, y + 120), 'KM/H', 'inter300', 30, 8, a)
        a3 = win(i, 30, 71, 10, 6)
        txt(L, (x, y + 196), '144 M/S  ·  MACH 0.42', 'mono300', 20, 4, a3, (200, 204, 212))

    if n == 'D':
        a = win(i, 4, 59, 10, 6)
        x = 96; y = bot - 230
        txt(L, (x, y), 'OGEE WING', 'michroma', 44, 12, a, dy=(1 - eout((i - 4) / 16)) * 12)
        a2 = win(i, 12, 59, 10, 6)
        line(L, x, y + 70, x + 520, y + 70, a2 * 0.5)
        for k, (lab, val) in enumerate([('SPAN', '500 MM'), ('WING AREA', '0.156 M²'), ('LE SWEEP', '82° / 47° / 59°')]):
            ak = win(i, 14 + k * 5, 59, 8, 6)
            txt(L, (x, y + 88 + k * 30), lab, 'mono300', 17, 3, ak, GREY)
            txt(L, (x + 170, y + 88 + k * 30), val, 'mono400', 17, 3, ak, (232, 234, 238))

    if n == 'E':
        a = win(i, 4, 59, 10, 6)
        x = W - 96; y = bot - 230
        txt(L, (x, y), 'ONE FAN', 'michroma', 44, 12, a, anchor='r', dy=(1 - eout((i - 4) / 16)) * 12)
        a2 = win(i, 12, 59, 10, 6)
        line(L, x - 560, y + 70, x, y + 70, a2 * 0.5)
        for k, (lab, val) in enumerate([('PROPULSION', 'SCHÜBELER DS-51 EDF'), ('INLET', 'Ø104 MM ANNULAR'), ('BUILD', '3D-PRINTED · 46 PARTS')]):
            ak = win(i, 14 + k * 5, 59, 8, 6)
            txt(L, (x - 560, y + 88 + k * 30), lab, 'mono300', 17, 3, ak, GREY)
            txt(L, (x, y + 88 + k * 30), val, 'mono400', 17, 3, ak, (232, 234, 238), 'r')

    if n == 'F':
        a = win(i, 6, 59, 10, 6)
        y = top + PH / 2 - 60
        txt(L, (150, y), 'ALL-UP MASS', 'inter400', 18, 9, a, GREY)
        txt(L, (146, y + 30), '4289 G', 'michroma', 58, 6, a)
        txt(L, (W - 150, y), 'STATIC MARGIN', 'inter400', 18, 9, a, GREY, 'r')
        pw = txt(L, (W - 146, y + 52), '%', 'inter300', 40, 0, a, anchor='r')
        txt(L, (W - 146 - pw - 12, y + 30), '8.8', 'michroma', 58, 6, a, anchor='r')

    if n == 'G':
        a1 = win(i, 4, 50, 10, 8)
        a2 = win(i, 14, 50, 10, 8)
        y = bot - 200
        txt(L, (110, y), 'RECORD TO BEAT', 'inter400', 18, 9, a1, GREY)
        txt(L, (106, y + 30), '492.4 KM/H', 'michroma', 46, 5, a1, (178, 182, 190))
        txt(L, (W - 110, y), 'HERMES TARGET', 'inter400', 18, 9, a2, (236, 238, 242), 'r')
        txt(L, (W - 106, y + 30), '519 KM/H', 'michroma', 46, 5, a2, anchor='r')
        # end card
        ae = win(i, 91, 400, 6, 1)   # lockup lands on G beat 5 (bar 8, beat 2)
        lockup(L, W / 2, H / 2 - 40, 1.35, ae, track_extra=10 * (1 - eout((i - 91) / 30)))
        ab = win(i, 99, 400, 12, 1)
        txt(L, (W / 2, H / 2 + 60), 'SPEARHEAD 3.0', 'inter300', 24, 18, ab, (215, 217, 224), 'c')
        ac = win(i, 105, 400, 12, 1)
        line(L, W / 2 - 40, H / 2 + 112, W / 2 + 40, H / 2 + 112, ac * 0.5)
        txt(L, (W / 2, H / 2 + 132), 'RECORD ATTEMPT  ·  JUNE 2028', 'mono300', 17, 5, ac, GREY, 'c')
        txt(L, (W / 2, bot - 44), 'COMPUTER-GENERATED RENDERS OF THE SPEARHEAD 3.0 DESIGN  ·  FIRST FLIGHT PLANNED FEB 2027', 'mono300', 13, 3, ac * 0.8, (120, 124, 132), 'c')
    return L

def frame(f):
    pic, n, i = picture(f)
    pic = pic + RNG.normal(0, 0.016, (PH, PW, 1)).astype(np.float32) * (0.5 + pic.mean(-1, keepdims=True))
    canvas = np.zeros((H, W, 3), np.float32)
    canvas[PY:PY + PH] = np.clip(pic, 0, 1)
    img = Image.fromarray((canvas * 255 + 0.5).astype(np.uint8)).convert('RGBA')
    img.alpha_composite(overlay(f, n, i))
    return img.convert('RGB')

if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    which = [int(x) for x in sys.argv[1].split(',')] if len(sys.argv) > 1 and sys.argv[1] != 'all' else range(TOTAL)
    for f in which:
        frame(f).save(f'{OUT}/{f:04d}.png' if len(sys.argv) > 1 and sys.argv[1] == 'all' else f'{OUT}/test_{f:04d}.png')
