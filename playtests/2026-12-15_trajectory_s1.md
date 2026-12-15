# Playtest 2026-12-15: trajectory generator, slice 1 (Pixelland)

**Status: played 2026-12-15, verdict "not bad, just too simple" (below).** This is the in-game check that TRAJECTORY_PLAN §10 item 5 puts before slice 2.

**Level:** `artifacts\generated\pixelland_s1_s0\pixelland_s1.gdlvl`, generated with commit 8ae2763 (branch `trajectory`).
- In-game name: "gdmaker Pixelland s1".
- Song ID: 1600005. Length: 3:54. Speed: 1x.
- Modes: cube, with five ship parts.
- In the simulator (TRAJECTORY_PLAN §11): playable (sm), 90 required presses, every cube stretch survives with each press exactly on its beat.
- Pictures next to the file: `game_look.png` (the whole level) and `game_look_close.png` (game size). Both were drawn by gd-levelgen's renderer, so they are not captures from the game.

**Why Pixelland:** it is the longest and densest of the five slice 1 levels, with the most chains (11 places where presses come under about 0.65 s apart). It is also the one where the old sync measure flagged four taps.

## Checklist

1. **The file.** Use `gd-maker\artifacts\generated\pixelland_s1_s0\pixelland_s1.gdlvl`.
2. **The song.** You installed song 1600005 on 2026-11-23. If the level plays with no music, close the game, then run this from the `gd-maker` folder:
   `.venv\Scripts\python.exe scripts\install_song.py "data\audio\pixelland.mp3" --id 1600005`
3. **Import it.** In the game, go to Create, My Levels, Import, and pick the file. The level is long, so practice mode is fine for the first runs.
4. **Look for these (times are song time):**
   - a. **Presses on the music.** Press on what you hear, not on what you see. Does each jump land on a beat? Listen hardest where presses come quickly one after another (chains). The 11 chains start at about 0:03.4, 0:28.5, 1:32.1, 1:58.2, 2:08.6, 2:11.8, 2:25.3, 2:54.3, 3:25.6, 3:26.1 and 3:30.0. The old sync measure called 4 of the 89 taps off the beat, and they are in these chains; the evaluation does not record which ones. The on-hit replay says pressing exactly on each beat clears every chain. Do they feel on the beat to you?
   - b. **The yellow pad at 1:24.8** (on a drop). Do you see it in time? Does it launch you without a press, and do you land where it looks like you should?
   - c. **Readability.** Terraces are two to five blocks high, with spike pits between them. Can you tell where to jump and where to land? Where two terraces join, the overlapping blocks show a faint vertical seam. Can you see it in the game, and does it bother you?
   - d. **Ship parts:** 0:33 to 0:50, 1:06 to 1:23, 1:39 to 1:54, 2:32 to 2:44 and 3:01 to 3:17. These are the old baseline corridors, unchanged, so only note them if something is broken.
   - e. **Anything unfair.** For example: falling through a floor, a death you can't explain, or a press that feels off the beat. Note the time or the percentage.
5. **Report back:**
   - Did you complete it? How many attempts, or your best percentage in normal mode?
   - One line each for a to e.
   - For every bad spot: the time or percentage, and what happened.

## Not covered by this level

- **Orbs:** none of the five slice 1 levels got a jump-to-orb pair, so orbs are still untested in the game.
- **Pink pads:** none placed. `[VERIFIED 2026-12-15 report.json of all five levels]`
- **Speeds other than 1x, other flying modes, and decoration:** not in slice 1.

## Results

- **Date:** 2026-12-15. **Game version:** not reported (Steam 2.209x as before).
- **Level:** `pixelland_s1.gdlvl`, SHA-256 `af6dc999ffc3493a9e6d9a603c91d00d761c055b8de48b5089acc502035ce19e`, commit 8ae2763. The developer imported it and played it.
- **Verdict (developer, in our words):** not bad; the level is too simple. Nothing was reported as unfair, off the beat or broken. Completion, attempts and items a to e were not reported one by one.
- **Reading:** first in-game look at the trajectory generator. "Too simple" is the open point.

### What "simple" is in numbers `[VERIFIED 2026-12-15 report.json of pixelland_s1_s0]`

| | Pixelland s1 | Stereo Madness |
|---|---|---|
| Required cube presses | 89 in 157 s of cube (0.57 per second) | 77 in a level of about 85 s `[VERIFIED 2026-11-26 M5_REDESIGN §16]` |
| Median tap window | 242 ms (tightest 142) | 392 ms (tightest 71) |
| Time between presses | median 1.56 s (quartiles 1.04 / 2.08) | not measured |

- **The presses are not easy one by one** (median window tighter than Stereo Madness's). **There are few of them, and they all come from a small set of shapes:** 13 motifs, all one-press climbs, steps and pit jumps; 1 pad, no orbs, one speed, and the ship parts are the baseline's plain corridors.
- **The builder is not what holds density down:** it put a press on 89 of the 101 hits the accent scorer offered. The scorer itself is tuned for easy rated levels (0.1 to 0.9 taps per second by loudness, `cube.accents` in `configs/generate_trajectory_s1.json`, from Musicality v2 on 2026-11-25).
- **Levers, for the developer to choose from:** take more hits (raise the accent density target, allow more half-beats); add harder per-press shapes (two-row climbs, spike on the landing, orbs in pairs, more pads); variety (slice 2's shaped ship, wave, UFO, ball, speed changes); or a stricter difficulty band than `sm`.
