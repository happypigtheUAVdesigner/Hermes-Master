#!/bin/bash
# Composite + encode the Hermes Spearhead 3.0 reveal. Run from the Mac's Linux sandbox.
set -e
R=~/mnt/HermesReveal
cd $R/edit
mkdir -p $R/comp $R/video
# composite in 4 parallel workers
for w in 0 1 2 3; do
  python3 -c "
import sys; sys.argv=['comp.py']; exec(open('comp.py').read().split(\"if __name__ == '__main__':\")[0])
import os
for f in range($w, TOTAL, 4):
    p=f'{OUT}/{f:04d}.png'
    if not os.path.exists(p): frame(f).save(p)
" &
done
wait
V=(-c:v libx264 -preset slow -crf 16 -pix_fmt yuv420p -profile:v high -movflags +faststart)
ffmpeg -y -v error -framerate 24 -i $R/comp/%04d.png -i $R/edit/sfx_only.wav "${V[@]}" -c:a aac -b:a 256k -shortest $R/video/Hermes_Spearhead3_Reveal_16x9_SFX.mp4
ffmpeg -y -v error -framerate 24 -i $R/comp/%04d.png -i $R/edit/temp_mix.wav "${V[@]}" -c:a aac -b:a 256k -shortest $R/video/Hermes_Spearhead3_Reveal_16x9_TempMusic.mp4
ffmpeg -y -v error -framerate 24 -i $R/comp/%04d.png -i $R/edit/sfx_only.wav -vf "scale=1080:-2,pad=1080:1350:0:(oh-ih)/2:black" "${V[@]}" -c:a aac -b:a 256k -shortest $R/video/Hermes_Spearhead3_Reveal_4x5_SFX.mp4
ls -la $R/video
