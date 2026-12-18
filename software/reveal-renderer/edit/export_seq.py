import os, sys
exec(open('comp.py').read().split("if __name__ == '__main__':")[0])
D = os.path.expanduser('~/mnt/Website/public/assets/reveal')
os.makedirs(D + '/d', exist_ok=True); os.makedirs(D + '/m', exist_ok=True)
w, n = int(sys.argv[1]), int(sys.argv[2])
for k, f in enumerate(range(0, TOTAL, 2)):
    if k % n != w: continue
    pd, pm = f'{D}/d/{k:03d}.webp', f'{D}/m/{k:03d}.webp'
    if os.path.exists(pd) and os.path.exists(pm): continue
    a, _, _ = picture(f)
    im = Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))
    im.resize((1440, 603), Image.LANCZOS).save(pd, 'WEBP', quality=68, method=5)
    im.resize((720, 302), Image.LANCZOS).save(pm, 'WEBP', quality=62, method=5)
print('done', w)
