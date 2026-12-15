# Playtest 2026-12-15: trajectory generator, slice 1b (Pixelland)

**Status: played 2026-12-15. Livelier, but rigid; the developer asks for a learned generator instead.** Bar B4 of slice 1b (TRAJECTORY_PLAN §12): are the cube parts lively and fair?

**Level:** `artifacts\generated\pixelland_s1b_s0\pixelland_s1b.gdlvl`, SHA-256
`9647a98127cb1f5a91bd902ab5cd31ed4e3ad556267126e1671325bf783c61fb`.
- In-game name: "gdmaker Pixelland s1b". Song ID 1600005 (already installed). 3:54, 1x.
- In the simulator: playable (sm), every cube stretch survives with each press on its hit. 154 required cube presses
  (s1: 89), 0.98 per second of cube; 69 of them chained to the press before; tap windows median 200 ms, tightest 100.
- **New in the game:** yellow orbs (never played in a generated level yet) and tall yellow pads.
- Spare level: `artifacts\generated\raizhell_s1b_s0\raizhell_s1b.gdlvl` (song 1600001; 7 orb pairs, 5 pads).

## Checklist

1. **The file:** `gd-maker\artifacts\generated\pixelland_s1b_s0\pixelland_s1b.gdlvl`.
2. **Import:** Create, My Levels, Import, pick the file. Practice mode is fine for the first runs.
3. **Look for (song time):**
   - a. **Pace.** Do the cube parts now feel lively rather than simple? Too busy anywhere?
   - b. **Orb pairs** (a jump on the beat, then the orb on the half-beat after it, over a wide spike pit):
     0:28.0, 1:26.9, 1:58.2, 2:48.0, 3:38.4. Can you see the orb in time? Does pressing on the music hit it?
   - c. **Pads** (launch you 3-4 rows up a wall, no press): 0:03.4, 1:24.8, 1:55.6, 2:23.8, 2:46.1, 3:18.6, 3:35.3.
     Readable? Do you land where it looks like you will?
   - d. **Quick runs of jumps one beat apart** (up to 6 in a row): do they flow, or does any feel cramped?
   - e. **Anything unfair** (a death you cannot explain, a press off the music): note the time or percentage.
4. **Report back:** completed or best % (attempts), one line each for a to e, and the time or % of every bad spot.

## Results

- **Date:** 2026-12-15. Game version and percentage not reported.
- **Level:** `pixelland_s1b.gdlvl`, SHA-256 `9647a98127cb1f5a91bd902ab5cd31ed4e3ad556267126e1671325bf783c61fb`.
- **Verdict (in our words):** livelier than s1, but rigid: block after block with no real gameplay design behind it, and
  the ship parts the same. Nothing was reported as unfair.
- **What follows:** the developer does not want more tuning of the hand-made rules ("it will always be a fixed
  template"). They want a creative generator that learns from rated levels what makes gameplay design good, with a
  redesigned learned model. Bar B4 of slice 1b: **not met** (lively yes, designed no).
