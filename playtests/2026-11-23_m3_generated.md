# Playtest 2026-11-23 — M3 generated levels

- **Levels:** `artifacts/generated/raizhell_faster_phonk_s0` (song ID 1600001) and `werq_s0` (1600002); the developer installed all five songs (1600001–1600005) with `scripts/install_song.py`.
- **Game version:** Steam 2.209x (exact build not reported).

## Results
- **Song linking works.** After `install_song.py` copied the audio to `%LOCALAPPDATA%\GeometryDash\<id>.mp3`, the imported level played the song.
  - **Before installing,** with only the `.gdlvl`, there was no song: expected, because the file only carries the ID.
  - This confirms D-008 option A on 2.209x, and custom ID 1600001 is usable. `[VERIFIED developer]`
- **Structure follows the music.** "During the climax it does transition to the rocket" (the ship section starts on the section change).
- **Beat sync could not be judged.** "The level is too simple and the spikes might have been random": with an obstacle only every 2–4 beats, the player can't hear whether the jumps hit the beats.
- **Completion:** not reported (to ask).

## Follow-ups
- **Sync check:** `scripts/make_sync_check.py` builds self-playing pad levels on the synthetic 128 BPM track, at five blind timing offsets, to measure GD's audio offset (R11).
- **Feedback for the generator:** levels feel too simple and the obstacles don't feel musical. It needs denser, accent-driven patterns where the music has them (a normal band, M6 controls, a learned "choice" model at M5).

## Sync check (2026-11-25)

- **Levels:** `artifacts/m3_sync/sync_A…E.gdlvl`: self-playing pad levels on the synthetic 128 BPM track, launches on every 2nd kick, shifted by a hidden offset.
  - Key (revealed after the answer): A -30 ms, B +0 ms, C -60 ms, D +30 ms, E +60 ms.
- **Developer:** "they all feel the same... the song has a constant beat so the bouncers seem to be at the same area at a regular pace."
- **Reading:**
  - no perceivable difference between −60 and +60 ms, so any GD audio-start offset is not noticeable at gameplay scale;
  - **no correction is applied** (D-012 stands; R11 accepted);
  - the test itself showed that a steady pulse is a weak probe. Sync is felt through rhythm *patterns* (accents, syncopation, busy vs quiet parts), so the generator should follow those (next step).

## RAIZHELL sync check (2026-11-25)

- **Levels:** `artifacts/m3_sync/raizhell/sync_A…E.gdlvl`. Self-playing pads on every 2nd detected beat of RAIZHELL (song 1600001), at hidden offsets.
- **Developer:** "B I guess, though they all feel the same; the jump pads are still at a fixed distance from one another."
- **Key:** B = 0 ms, the beat times from our analysis with no shift.
- **Reading:**
  - the tentative pick is the unshifted version, and there's no perceivable difference within ±60 ms, so **no correction is applied**;
  - the "fixed distance" remark is expected, because the song's tempo is steady, so beats are evenly spaced. It confirms that what feels musical is following accents and the song's busy/quiet patterns, not the beat grid.

## Musicality v2 (2026-11-25)

- **Decision:** the developer chose "improve musicality first".
- **Built:** `artifacts/generated/raizhell_v2_s0/raizhell_v2.gdlvl`, with obstacles on the music's accents (RESEARCH §2.13).
- **Measured:** 100% of required taps on detected hits (v1: 44%); playable (easy) and synced in the simulator.
- **In-game replay:** pending.

## RAIZHELL v2 replay (2026-11-25)

- **Developer:** "it feels more musical, except that the first transition to the rocket was done at the start of the first buildup instead of the drop; the next 2 transitions were done at the drop so that's good."
- **Reading:** accent placement works (musicality ✔).
  - The first ship started at sonora's section boundary (0:16), where loudness only begins to climb. It reaches its plateau at about 0:26.
  - The other two ship starts (0:55, 1:35) were right.
- **Fix (v3):** `gdmaker.plan.refine_drops`. A ship segment that opens with a build-up now starts at the drop, about 0:24.1 on a downbeat; the build-up stays cube. On RAIZHELL it flags only the first ship.
- **v3 generated:** playable (easy), 34/34 taps on their hit. In-game replay pending.

## RAIZHELL v3 replay (2026-11-25)

- **Developer:** "yup, seems good". The first ship now starts on the drop; the level felt musical and fine. `[VERIFIED developer]`
- **Result:** RAIZHELL counts as playtested, synced and playable for M3 exit criterion 3.
- **Next:** the other four songs regenerated with v3 (accents + build-up/drop rule). Werq v3 is the second in-game check.

## Werq v3 (2026-11-25) — M3 closed

- **Developer:** "feels musically, just some parts there are no obstacles for an extended period of time; take note of this and later ensure that there are obstacles at every part; we can move on to M4." `[VERIFIED developer]`
- **Measured:** Werq v3 has two 20.4 s stretches with no obstacle (ending 1:02.4 and 2:32.7). In those cube sections few hits pass the accent threshold. Longest gaps elsewhere: RAIZHELL 7.9 s, Volatile Reaction 5.6 s, Pixelland 5.5 s.
- **Follow-up (backlog B-1):** a maximum empty-stretch rule. No more than ~4 s without something to play; where the music has no strong accents, fall back to light obstacles on beats.


## Werq v4 (2026-11-26) — backlog B-1, built overnight

- **Change:** gaps longer than 4 s in cube sections get single spikes on beats (`Generator._fill_gaps`); section ends get half the allowance.
- **Measured:** longest stretch with nothing to play 3.9 s (v3: 20.4 s, twice); 43/43 required taps on their musical hit; playable (easy) in the simulator. 17 of the obstacles are fills.
- **File:** `artifacts/generated/werq_v4_s0/werq_v4.gdlvl` (song ID 1600002).
- **In-game replay:** pending (checklist in ROADMAP).

## RAIZHELL, Volatile Reaction, Pixelland v4 (2026-11-26) — same rule, built overnight

| Level | File (under `artifacts/generated/`) | Song ID | Longest empty stretch (v3 → v4) | Taps on their hit | Fills | Simulator |
|---|---|---:|---:|---:|---:|---|
| gdmaker RAIZHELL v4 | `raizhell_v4_s0/raizhell_v4.gdlvl` | 1600001 | 7.8 s → 3.6 s | 39/39 | 5 | playable (easy) |
| gdmaker Volatile Reaction v4 | `volatile_reaction_v4_s0/volatile_reaction_v4.gdlvl` | 1600003 | 5.6 s → 3.4 s | 44/44 | 8 | playable (easy) |
| gdmaker Pixelland v4 | `pixelland_v4_s0/pixelland_v4.gdlvl` | 1600005 | 5.5 s → 3.7 s | 87/87 | 3 | playable (easy) |

- **In-game replay:** not played yet (optional; Werq v4 is the important one).
