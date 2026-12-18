#!/bin/bash
cd /Users/jayden/Talaria/HermesReveal
until grep -aq 'ALL DONE' final.log; do sleep 30; done
STUDIO_HAZE=0 /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P scripts/ig_stills.py > ig.log 2>&1
echo QUEUE_DONE >> ig.log
