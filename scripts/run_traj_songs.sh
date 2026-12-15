#!/usr/bin/env bash
# Generate the five test songs with the trajectory generator (D-022), one after another, then judge them against
# bars T1-T7. Usage, from the repository root:  bash scripts/run_traj_songs.sh [config] [tag]
# Copy mode's batch (run_copy_songs.sh) is left as it is.
set -u
CFG=${1:-configs/generate_trajectory_s1.json}
TAG=${2:-s1}
PY=.venv/Scripts/python.exe
RAIZHELL=${RAIZHELL:-"C:/Users/atomi/Downloads/Music/Songs/RAIZHELL - Faster Phonk NCS - Copyright Free Music.mp3"}
run() {   # audio, name, song id
  echo "=== $2 $(date +%H:%M:%S)"
  $PY scripts/generate_level.py "$1" --config "$CFG" --name "$2 $TAG" --song-id "$3" 2>&1 | grep -E "^(music|plan|validation|sync|longest|done|Traceback|  File|[A-Za-z]*Error)"
}
run "$RAIZHELL" "RAIZHELL" 1600001
run "../sonora/backend/test-audio/werq.mp3" "Werq" 1600002
run "../sonora/backend/test-audio/volatile_reaction.mp3" "Volatile Reaction" 1600003
run "data/audio/pixelland.mp3" "Pixelland" 1600005
run "data/audio/synthetic_128.wav" "Synthetic 128" 1600004
echo "=== all done $(date +%H:%M:%S)"
T=$(echo "$TAG" | tr 'A-Z' 'a-z')
$PY -I scripts/traj_eval.py artifacts/generated/raizhell_${T}_s0 artifacts/generated/werq_${T}_s0 \
  artifacts/generated/volatile_reaction_${T}_s0 artifacts/generated/pixelland_${T}_s0 \
  artifacts/generated/synthetic_128_${T}_s0 --out runs/traj_eval/${T}.json
