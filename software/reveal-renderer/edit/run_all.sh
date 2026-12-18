#!/bin/bash
R=~/mnt/HermesReveal; cd $R/edit; mkdir -p $R/comp $R/video $R/instagram
worker() { python3 - "$1" <<'PY'
import sys, os, time
exec(open('comp.py').read().split("if __name__ == '__main__':")[0])
w = int(sys.argv[1])
todo = [f for f in range(w, TOTAL, 4)]
while todo:
    left = []
    for f in todo:
        p = f'{OUT}/{f:04d}.png'
        if os.path.exists(p): continue
        try: frame(f).save(p)
        except FileNotFoundError: left.append(f)
    todo = left
    if todo: time.sleep(20)
PY
}
for w in 0 1 2 3; do worker $w & done; wait
echo COMP_DONE
V=(-c:v libx264 -preset slow -crf 16 -pix_fmt yuv420p -profile:v high -movflags +faststart)
ffmpeg -y -v error -framerate 24 -i $R/comp/%04d.png -i sfx_only.wav "${V[@]}" -c:a aac -b:a 256k -shortest $R/video/Hermes_Spearhead3_Reveal_16x9_SFX.mp4
ffmpeg -y -v error -framerate 24 -i $R/comp/%04d.png -i temp_mix.wav "${V[@]}" -c:a aac -b:a 256k -shortest $R/video/Hermes_Spearhead3_Reveal_16x9_TempMusic.mp4
ffmpeg -y -v error -framerate 24 -i $R/comp/%04d.png -i sfx_only.wav -vf "scale=1080:-2,pad=1080:1350:0:(oh-ih)/2:black" "${V[@]}" -c:a aac -b:a 256k -shortest $R/video/Hermes_Spearhead3_Reveal_4x5_SFX.mp4
echo VIDEO_DONE
until grep -aq 'IG DONE' $R/ig.log 2>/dev/null; do sleep 20; done
python3 carousel.py && echo CAROUSEL_DONE
