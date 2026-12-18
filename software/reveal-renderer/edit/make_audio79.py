"""Hermes reveal audio on the 79 BPM grid ("Feel It Still"): sfx_only.wav + temp_mix.wav (original placeholder groove).
Run: python3 make_audio79.py <out_dir>"""
import numpy as np, sys, os
from scipy.signal import butter, sosfilt
from scipy.io import wavfile

SR = 48000; FPS = 24; BPM = 79.0
BEAT = 60 / BPM
CUTS = [73, 146, 219, 292, 365, 437]           # frame cut points (A|B ... F|G)
G0 = 437; PASS = G0 + 55; END = G0 + 91; TOTAL = 583
N = int(round(TOTAL / FPS * SR))
t = np.arange(N) / SR
rng = np.random.default_rng(11)
OUT = sys.argv[1] if len(sys.argv) > 1 else '.'

def bp(x, lo, hi, o=4): return sosfilt(butter(o, [lo, hi], 'band', fs=SR, output='sos'), x)
def lp(x, f, o=4): return sosfilt(butter(o, f, 'low', fs=SR, output='sos'), x)
def hp(x, f, o=4): return sosfilt(butter(o, f, 'high', fs=SR, output='sos'), x)
def sec(fr): return fr / FPS
def noise(n): return rng.standard_normal(n)
L = np.zeros(N); R = np.zeros(N)
def add(sig, start_s, gain=1.0, pan=0.0):
    i0 = int(start_s * SR); i1 = min(N, i0 + len(sig))
    if i1 <= i0 or i0 < 0: return
    s = sig[:i1 - i0] * gain
    L[i0:i1] += s * np.sqrt((1 - pan) / 2) * 1.414; R[i0:i1] += s * np.sqrt((1 + pan) / 2) * 1.414

# --- room tone bed (studio) and wind/sea bed (ocean shots C, E, G)
bed = lp(noise(N), 400) * 0.02
add(bed, 0)
for a, b in [(146, 219), (292, 365), (437, 583)]:
    n = int(sec(b - a + 6) * SR); env = np.minimum(1, np.minimum(np.arange(n) / (0.12 * SR), (n - np.arange(n)) / (0.25 * SR)))
    wind = bp(noise(n), 150, 2500, 2) * 0.05 * env
    add(wind, sec(a) - 0.02, 1.0, -0.2); add(bp(noise(n), 150, 2500, 2) * 0.05 * env, sec(a) - 0.02, 1.0, 0.2)

# --- EDF whine: tonal blade-pass + harmonics + roar
def edf(n, f0, amp_env, dop=None):
    tt = np.arange(n) / SR
    f = f0 * (dop if dop is not None else 1.0)
    ph = 2 * np.pi * np.cumsum(f) / SR if np.ndim(f) else 2 * np.pi * f * tt
    tone = np.sin(ph) * 0.5 + np.sin(2 * ph) * 0.25 + np.sin(3 * ph + 0.3) * 0.12 + np.sin(0.5 * ph) * 0.15
    roar = bp(noise(n), 600, 6000, 2)
    return (tone * 0.35 + roar * 0.65) * amp_env

for a, b, f0 in [(146, 219, 2350), (292, 365, 2250)]:     # chase shots: steady, slightly distant
    n = int(sec(b - a) * SR); k = np.arange(n)
    env = np.minimum(1, np.minimum(k / (0.08 * SR), (n - k) / (0.12 * SR))) * 0.09
    add(edf(n, f0, env * (1 + 0.08 * np.sin(k / SR * 3.1))), sec(a))

# G flyby: approach -> closest pass on beat -> recede into the sun (doppler + pan)
n = int(sec(TOTAL - G0) * SR); k = np.arange(n); tg = k / SR
tp = sec(PASS - G0); V = 24.0; c = 343.0; d0 = 1.9
x = V * (tp - tg); dist = np.sqrt(x ** 2 + d0 ** 2)
vr = -V * x / dist                        # radial velocity (neg = approaching)
dop = c / (c + vr)
amp = (2.2 / dist) ** 1.1; amp = np.minimum(amp, 1.0) * 0.55
fade = np.minimum(1, k / (0.1 * SR)) * np.clip(1 - (tg - sec(85)) / 1.2, 0, 1)
fly = edf(n, 2400, amp * fade, dop)
pan = np.clip(x / 6, -1, 1)               # comes from screen right (+x) and leaves left
i0 = int(sec(G0) * SR); m = min(n, N - i0)
L[i0:i0 + m] += fly[:m] * np.sqrt((1 - pan[:m]) / 2) * 1.414
R[i0:i0 + m] += fly[:m] * np.sqrt((1 + pan[:m]) / 2) * 1.414
# pass whoosh peaking exactly at the pass
w = int(1.4 * SR); kk = np.arange(w) / w
sw = hp(bp(noise(w), 300, 9000, 2), 200) * (np.exp(-((kk - 0.5) / 0.12) ** 2)) * 0.35
add(sw, sec(PASS) - 0.7)

# --- cut whooshes (reverse swell into the cut) + sub thump on the cut
for cf in CUTS:
    w = int(0.55 * SR); kk = np.arange(w) / w
    sweep = bp(noise(w), 400, 7000, 2) * kk ** 3 * 0.32
    add(sweep, sec(cf) - 0.55, 1.0, -0.15); add(bp(noise(w), 400, 7000, 2) * kk ** 3 * 0.32, sec(cf) - 0.55, 1.0, 0.15)
    s = int(0.6 * SR); ks = np.arange(s) / SR
    thump = np.sin(2 * np.pi * (42 + 30 * np.exp(-ks * 30)) * ks) * np.exp(-ks * 7) * 0.45
    add(thump, sec(cf))

# opening: soft rising swell into the A fade-in
w = int(1.0 * SR); kk = np.arange(w) / w
add(lp(noise(w), 1500) * kk ** 2 * (1 - kk) * 0.6, 0.0)

# --- end-card hit (lockup) + shimmer tail
s = int(3.0 * SR); ks = np.arange(s) / SR
boom = np.sin(2 * np.pi * (36 + 50 * np.exp(-ks * 18)) * ks) * np.exp(-ks * 2.2) * 0.7
shim = hp(noise(s), 5000) * np.exp(-ks * 1.6) * 0.06
add(boom + shim, sec(END))

sfx = np.stack([L, R], 1)

# --- placeholder groove, 79 BPM, C# minor (original pattern, for timing checks only)
M = np.zeros((N, 2))
def put(sig, ts, g=1.0, pan=0.0):
    i0 = int(round(ts * SR)); i1 = min(N, i0 + len(sig))
    if i0 >= N: return
    M[i0:i1, 0] += sig[:i1 - i0] * g * np.sqrt((1 - pan) / 2) * 1.414
    M[i0:i1, 1] += sig[:i1 - i0] * g * np.sqrt((1 + pan) / 2) * 1.414
ks = np.arange(int(0.5 * SR)) / SR
kick = np.sin(2 * np.pi * (48 + 90 * np.exp(-ks * 35)) * ks) * np.exp(-ks * 9)
ksn = np.arange(int(0.35 * SR)) / SR
clap = bp(noise(len(ksn)), 900, 5000, 2) * np.exp(-ksn * 18) * (1 + 0.6 * (ksn < 0.012))
kh = np.arange(int(0.06 * SR)) / SR
hat = hp(noise(len(kh)), 7000) * np.exp(-kh * 70)
def note(f, dur): kn = np.arange(int(dur * SR)) / SR; return (np.tanh(2.2 * np.sin(2 * np.pi * f * kn)) * 0.6 + np.sin(np.pi * f * kn) * 0.4) * np.minimum(1, kn / 0.005) * np.exp(-kn * 2.5)
CS2, E2, FS2, GS2, B1 = 69.30, 82.41, 92.50, 103.83, 61.74
bass_bar = [(0, CS2, .6), (1.5, CS2, .3), (2, E2, .5), (3, FS2, .35), (3.5, GS2, .3)]
bass_bar2 = [(0, CS2, .6), (1.5, CS2, .3), (2, B1, .5), (3, E2, .35), (3.5, FS2, .3)]
nbeats = int(TOTAL / FPS / BEAT) + 1
for b in range(nbeats):
    tb = b * BEAT
    if tb * FPS > END + 4: break                       # groove stops into the end-card hit
    bi = b % 4
    if bi in (0, 2) or (bi == 1 and b % 8 == 5): put(kick, tb, 0.8)
    if bi in (1, 3): put(clap, tb, 0.35, 0.05)
    for h in (0, 0.5): put(hat, tb + h * BEAT, 0.12 if h else 0.07, 0.3)
    if bi == 0:
        for off, f, d in (bass_bar if (b // 4) % 2 == 0 else bass_bar2):
            put(note(f, d * BEAT), tb + off * BEAT, 0.28)
mix = sfx * 0.85 + M

def save(x, fn):
    x = x / max(1e-9, np.abs(x).max()) * 0.89
    wavfile.write(os.path.join(OUT, fn), SR, (x * 32767).astype(np.int16))
save(sfx * 1.0, 'sfx_only.wav'); save(mix, 'temp_mix.wav')
print('ok', N / SR, 's')
