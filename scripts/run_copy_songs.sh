#!/usr/bin/env bash
# Generate the five M5 test songs in copy mode, one after another (parallel runs can hit the search's wall-clock
# limits). Usage, from the repository root:  bash scripts/run_copy_songs.sh [config] [tag]
set -u
CFG=${1:-configs/generate_copy_c1.json}
TAG=${2:-c1}
PY=.venv/Scripts/python.exe
run() {   # audio, name, song id
  echo "=== $2 $(date +%H:%M:%S)"
  $PY scripts/generate_level.py "$1" --config "$CFG" --name "$2 $TAG" --song-id "$3" 2>&1 | grep -E "^(music|plan|validation|sync|longest|done)"
}
run "C:/Users/atomi/Downloads/RAIZHELL - Faster Phonk NCS - Copyright Free Music.mp3" "RAIZHELL" 1600001
run "../sonora/backend/test-audio/werq.mp3" "Werq" 1600002
run "../sonora/backend/test-audio/volatile_reaction.mp3" "Volatile Reaction" 1600003
run "data/audio/pixelland.mp3" "Pixelland" 1600005
run "data/audio/synthetic_128.wav" "Synthetic 128" 1600004
echo "=== all done $(date +%H:%M:%S)"
