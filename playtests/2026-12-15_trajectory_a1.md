# Verdict 2026-12-15: creative plan phase A (Pixelland a1)

**Status: rejected by the developer the same day: still "blocks and blocks".** It is not recorded whether the verdict
came from playing the level or from the pictures (`runs/phase_a/pixelland_40_80.png`, `_80_160.png`). Bars of phase A:
CREATIVE_PLAN §9 (all measurable bars met).

**Level:** `artifacts\generated\pixelland_a1_s0\pixelland_a1.gdlvl`, SHA-256
`c6120ea028ffb6b6261002d4fd0cce0a4c2469cec5a581d508f7af11c14cf227`; song ID 1600005.

## The developer's point, in our words

Stereo Madness is plainly the better design, and why:
- its ship part is not a predictable up-down-up-down; it has terrain;
- it has small single platforms (one block wide);
- it has gameplay on the ground and gameplay in the sky;
- it has good patterns.

## Side by side (agent, 2026-12-15)

Pictures, 20 s at a time, same scale: `runs/phase_a/vs_sm/compare_0.png` ... `compare_4.png`
(`scratchpad sm_compare.py`; Stereo Madness read in place from the game's `Resources\levels\1.txt`).
Counts (`scratchpad sm_numbers.py`; cube and ship parts split at the mode portals):

| | Stereo Madness | Pixelland a1 | RAIZHELL a1 |
|---|---|---|---|
| Cube: solid blocks per second | 7.1 | 19.2 | 20.1 |
| Cube: solid cells per occupied column (median / mean) | 1 / 1.5 | 3 / 2.9 | 2 / 2.9 |
| Cube: hazards per second | 6.5 | 6.0 | 5.8 |
| Ship: hazards per second | 8.8 | **0** | **0** |

What the pictures show:
1. **Thin pieces, not masses.** Stereo Madness gives a jump the least it needs: a slab, a one-block pillar, a
   one-tile platform. Pixelland a1 uses almost three times as many blocks, in towers and terraces filled to the ground.
2. **Patterns that repeat with a twist.** Pillars that rise one block each, five in a row; a hanging block with spikes
   under it, four times, three spikes then one; a staircase of one-tile platforms into the air. In a1 every jump gets
   its own shape, so nothing reads as a pattern.
3. **Layers.** Stereo Madness climbs from the ground into the sky, plays up there for seconds, comes down; the end
   has three floors at once. a1 stays two to five rows up and bounces.
4. **Quiet and busy.** Stereo Madness opens with about 50 blocks of nearly bare ground and single spikes, and rests
   between ideas. a1 has a spike carpet from block 37 onwards.
5. **Ship.** Stereo Madness's ship parts are obstacles of different kinds (spike-lined bars at mid height, spike
   strips, hanging pillars, tunnels with shaped walls). a1's ship parts are the baseline corridor, never changed:
   a long ceiling with a stub every 20 blocks and a floor stub between, no hazards at all.
