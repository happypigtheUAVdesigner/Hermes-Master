#!/bin/bash
# Composite + encode the Hermes reveal on the 79 BPM grid (Feel It Still). Waits for missing renders.
R=~/mnt/HermesReveal; cd $R/edit; mkdir -p $R/comp79 $R/video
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
        try:
            img = frame(f); img.save(p + '.tmp.png'); os.replace(p + '.tmp.png', p)
        except Exception as e: left.append(f)
    todo = left
    if todo: time.sleep(30)
PY
}
for w in 0 1 2 3; do worker $w & done; wait
echo COMP_DONE
V=(-c:v libx264 -preset slow -crf 16 -pix_fmt yuv420p -profile:v high -movflags +faststart)
mkdir -p $R/video/old_109bpm; mv $R/video/Hermes_Spearhead3_Reveal_*.mp4 $R/video/old_109bpm/ 2>/dev/null
ffmpeg -y -v error -framerate 24 -i $R/comp79/%04d.png -i sfx_only.wav "${V[@]}" -c:a aac -b:a 256k -shortest $R/video/Hermes_Spearhead3_Reveal_16x9_SFX.mp4
ffmpeg -y -v error -framerate 24 -i $R/comp79/%04d.png -i temp_mix.wav "${V[@]}" -c:a aac -b:a 256k -shortest $R/video/Hermes_Spearhead3_Reveal_16x9_TempMusic.mp4
ffmpeg -y -v error -framerate 24 -i $R/comp79/%04d.png -i sfx_only.wav -vf "scale=1080:-2,pad=1080:1350:0:(oh-ih)/2:black" "${V[@]}" -c:a aac -b:a 256k -shortest $R/video/Hermes_Spearhead3_Reveal_4x5_SFX.mp4
echo VIDEO_DONE
