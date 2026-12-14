# Trajectory generator — plan for a new venture (2026-12-15)

Status: **slice 0 built and passed in the simulator (2026-12-15, §9); decisions A, B (option 2) and C taken by the
developer the same day (§5, D-022).** Work is on the branch `trajectory`; the tag `copy-c1` marks the last commit before
it. Written after reviewing `gemini_advice.md` (this repo, the workspace root and
`..\sonora`) against the code. Every Gemini claim used here was checked in the code or docs; where it was wrong
or untested, this plan says so. Labels follow `CLAUDE.md`.

## 1. What this is, in one paragraph

A new, separate way to build cube (and later flying-mode) stretches: **original** levels made of plain grid blocks,
spikes, orbs and pads, laid as terraces at several heights, with every required press placed so the centre of its
timing window falls on a musical hit. It is the M3 baseline's proven method (calibrate an obstacle in the simulator,
put its window centre on the beat; accepted in the game as synced) scaled up from single obstacles on flat ground to
calibrated **terrain motifs**. It does not replace copy mode. Copy mode (D-018) stays exactly as it is and remains
the fallback.

## 2. Keeping copy mode as the fallback (hard requirement)

| Guarantee | How |
|---|---|
| Copy mode's code does not change | No edits to `gdmaker/generate/copy.py`, `credits.py`, `configs/generate_copy_c1.json`, `build_copy_index.py`, `build_mode_index.py`. Gemini's Part 2.1/2.2 fixes to `copy.py` are **not** done in this venture (see §6). |
| Shared code does not change behaviour | `gdmaker/plan.py`, `baseline.py`, `validate.py`, `playability.py`, `sync.py` are read and called, never edited. If the new generator needs a different planner (multi-speed), it wraps `make_plan` in its own module. |
| One switch point | `scripts/generate_level.py` gets one new `elif placement == "trajectory":` branch. Every existing config takes the same path as today. |
| A known-good point to go back to | Before any code: tag the current `master` HEAD (`67e3e03`) as `copy-c1`, and do all new work on a branch `trajectory`. Merge only when the developer says so. |
| Proof it still works | The existing suite (125 tests on 2026-12-01) must stay green on every commit of the branch; add a test that each existing config still dispatches to the same generator class. |
| The web tab is untouched | sonora keeps passing `generate_copy_c1.json`. Offering the new generator in the tab is a later sonora change that needs the developer's approval of that specific change (§7). |

New files only:

```text
configs/generate_trajectory_v1.json
gdmaker/timemap.py                      # song time <-> level x (single speed in slice 0, speed portals in slice 2)
gdmaker/generate/trajectory/
    __init__.py
    terrain.py       # floors and spike beds -> plain grid objects (built in slice 0)
    motifs.py        # motif definitions (terrace transitions, pits, orbs, pads) as grid-cell recipes
    calibrate.py     # simulate a motif alone from a standing start; window centre, width, exit row, length; cached
    compose.py       # choose a motif per musical hit, place it so the window centre is on the hit
    generator.py     # TrajectoryGenerator(Generator): build(), repair(), expected_route()
scripts/traj_slice0.py                  # slice 0 bars (built)
scripts/traj_eval.py                    # bars T1-T7 below on the five test songs
tests/test_timemap.py
tests/test_trajectory.py
```

## 3. Gemini's advice: what holds, what changes

Checked 2026-12-15 by reading the cited code `[VERIFIED 2026-12-15 code read]` unless stated.

**Holds**

- The M5 post-mortem citations are accurate: `section_tokens.py:38-39` (`X_BASE = -120`, absolute heights plus
  `Y_BASE`), `kaggle/m5r_section_model.py:126` (EOS only once `reach >= end - eos_reach`), `sections.py:266`
  (`cover >= 0.5`), and the run R numbers (M5_REDESIGN §18: 11.5% and 9.1%; half matched all). Useful as a record of
  why the learned generator stopped; it does not change the decision to stop it.
- The double validation in copy mode is real: `cube_segment` validates in its loop, then `repair()`
  (`copy.py:792-800`) validates the same stretch again "for the report". It is a cost, not a wrong result.
- `playability._Engine` (`playability.py:68`) can step any level from saved states with the C++ core. It is the right
  tool for measuring motifs.
- Using only full-grid blocks (never a block stretched past one block) matches the falling-through-floors lesson.
- Aggregate statistics mined from `data/sections/s1/` (no geometry, no IDs) are a safe way to borrow human pacing later.

**Changed**

1. **Sync needs the window centre on the hit, not only a minimum window.** Gemini's `±margin_ms` envelope guarantees a
   window of at least `2 × margin`, but the window can be much wider and lopsided, and `sync.measure` judges the
   window *centre* against the target (D-012: every tap on the beat, median |offset| ≤ 50 ms). The baseline already
   solves this: `templates.calibrate()` simulates an obstacle alone and places it at `x(beat) − press_dx`. This plan
   generalises that to motifs and also caps the window (a step onto a 1-block terrace can be pressed almost anywhere;
   a press that is optional in time is not felt as a beat). Window band per press: at least 100 ms (`sm` is 70),
   at most a configurable cap `[ASSUMPTION: 400 ms, near Stereo Madness's median of 392 ms; tune after a playtest]`.
2. **Motifs are composed between rest spots.** A cube standing on a floor at a known row has no memory of how it got
   there, so a motif calibrated once from a standing start behaves the same wherever it is placed, up to the 240 Hz
   phase (≤ 4.2 ms) `[ASSUMPTION: test in slice 0 by comparing a composed stretch's windows with the calibrated
   ones]`. Chains that never rest (stairs, orb chains) are calibrated as one multi-press motif. This replaces
   Gemini's per-action incremental world-building with a cache, and keeps generation fast and deterministic.
3. **Only objects the game has confirmed, in v1.** Gemini's vocabulary uses the slab (40), half spike (39), pink orb
   (141) and robot portal (745); the allow-list marks all four `unverified`. v1 uses block 1, spike 8, yellow orb 36,
   blue orb 84, yellow/pink pad 35/140, the five checked mode portals and speed 0.5x/1x/2x (all `playtest-ok`). Each
   new class joins after it passes a calibration level in the game (the lesson of the copy calibration level).
4. **Two developer rules conflict with parts of the advice; they need a decision (§5), not a workaround.**
   Gemini's overhead framing exists to raise density "with zero risk" because it never touches the path, which is
   exactly what the rule "every object needs a gameplay purpose" forbids for anything the generator adds itself. And
   the rule "dataset fidelity before novelty: no invented shapes by default" is what this whole venture sets aside.
   RESEARCH §2.20 already showed the cost: removing purposeless objects took f1 back to 20 objects per
   100 blocks.
5. **Speed and pass-rate claims are untested.** "< 50 ms per 120 s trajectory", "~95–100% first-build pass" and
   "≤ 120 s per song" are `[ASSUMPTION]`. Historically most generation time went to whole-level simulator searches
   over ship sections, which this plan does not remove. The bars below use numbers we can defend.
6. **Flying modes cannot be called "beat-locked" with today's checks.** `sync.measure` and timing windows only judge
   tap modes (cube, ball, robot, spider); ship, wave and UFO are judged structurally (`flying_gaps`). Flying-mode
   music fit stays a claim about placement until a measure exists.
7. **Part 2.4 (multi-speed in `plan.py`) would change copy mode's plans.** Done instead inside the new package.
8. **Part 2.3 (black d2):** `CLAUDE.md` already records that a pulse trigger aimed at a colour channel has no key 52
   in rated levels, so that suspect is weaker than stated; d2 is set aside by the developer anyway (D-021). Not part
   of this venture.

## 4. How a cube stretch is built

1. **Hits.** Reuse the accent picker the baseline uses (`cube_segment_accents`, gap fill, `max_empty_s`).
2. **Motif per hit.** From a vocabulary of calibrated motifs, choose one whose press count, length and exit row fit
   the time to the next hit and the current row (rows 0–6). v1 chooses by rules and a seeded RNG; slice 3 replaces
   the rules with transition counts mined from s1.

   | Motif | Presses | Row change | Shape (grid cells) |
   |---|---|---|---|
   | `pit` | 1 | 0 | gap of 2–3 blocks between terraces at the same row, spike bed on the ground |
   | `spike_on_terrace` | 1 | 0 | 1–2 spikes on the terrace (2 only at 1x and 2x) |
   | `step_up` | 1 | +1 / +2 | wall of the next terrace, with a pit or spike in front to narrow the window |
   | `step_down` | 1 or 0 | −1 / −2 | jump off over a pit onto a lower terrace; 0 presses when no hit is due |
   | `stairs` | 2–4 | +1 each | consecutive steps at the beat interval, calibrated as one motif |
   | `orb_lift` | 1 | +2 / +3 | yellow orb over a pit, landing on a high terrace |
   | `pad_launch` | 0 | +2 / +3 | pad on the terrace, pit under the arc; no hazard on or above the arc |

3. **Calibration** (cached per motif, parameters and speed): simulate from a standing start on a run-up terrace at
   the entry row; record window centre `press_dx`, width, exit row, where the player stands again, and whether the
   motif dies with no input (it must, or the press is optional). Motifs outside the window band are discarded.
4. **Placement:** anchor at `x(hit) − press_dx`; terraces are continuous from one motif's exit to the next motif's
   entry, filled down to the ground (see decision B).
5. **Readability rules as tests,** from the c7 playtest: no hazard over a pad's arc, no jump over a pad, a drop of
   more than 2 rows lands on a terrace at least 5 blocks wide, no grid triple spike, portal entries keep the
   baseline's ceiling guard and exit funnel.
6. **Check:** each stretch with `validate(band="sm")`, then the whole level with timing on (copy mode had to switch
   whole-level timing off; this generator should not need to) and `sync.measure` against the aimed hits.
   On a failure, downgrade the motif nearest the failure (as the baseline's `DOWNGRADE` does).

Flying modes in slices 1–2 start from the baseline's corridors (known to pass) and add shaped floor and ceiling from
`intensity(t)`; ship first, then wave and UFO.

## 5. Decisions the developer needs to make before slice 1

- **A. Invented shapes.** This venture makes shapes nobody built. Proposed D-022: "The trajectory generator may build
  original shapes from allow-listed, in-game-checked objects; the fidelity rule of 2026-11-26 keeps applying to
  copy mode." Recommended: yes (the whole point of the venture).
- **B. What counts as purpose.** Options: (1) strict as today (only objects whose removal changes presses or
  landings), which history says gives about 20–90 objects per 100 blocks; (2) terraces are filled down to the ground
  and the fill counts as part of the terrace (a pit's walls and floor are what the player sees and dies on), no
  free-floating decoration; (3) also allow ceilings and hanging blocks that stay clear of the path (Gemini's
  framing). Recommended: **(2)** for v1; (3) only after the developer has seen (2) in the game.
- **C. Speed.** Single speed (1x) until slice 2; multi-speed is new behaviour players will feel. Recommended: yes.

## 6. What is deliberately not done

- No change to copy mode, its configs, indexes or report format (including Gemini's two `copy.py` fixes; they can be
  done later on master as their own change, after the copy-mode playtests the ROADMAP still lists as open).
- No PyTorch, no Kaggle run, no new downloads.
- No sonora change.
- No work on decoration.

## 7. Slices and pre-registered bars

Bars are fixed before the runs. The five test songs are the copy-mode set (RAIZHELL, Werq, Volatile Reaction,
Pixelland, synthetic 128 BPM).

| Slice | Scope | Passes when |
|---|---|---|
| **0** | `timemap.py` (one speed), `calibrate.py` with `pit`, `spike_on_terrace`, `step_up`, `step_down`; a 20 s synthetic 128 BPM cube stretch; tests on CPU | stretch passes `validate(sm)` on the first build; every required tap on the beat and median \|offset\| ≤ 25 ms; composed windows within 5 ms of their calibrated ones; ≥ 100 gameplay objects per 100 blocks (counted under decision B); generation of the stretch ≤ 60 s |
| **1** | full cube vocabulary, `generate_level.py` branch, baseline ship corridors for the flying parts | bars T1–T7 on the five songs |
| **2** | shaped ship, then wave and UFO; ball; multi-speed inside the package | T1–T7 again, ≥ 3 modes per song |
| **3** | `scripts/mine_motifs.py` → `configs/motif_grammar_s1.json` (counts only) | height histogram and motif entropy closer to s1 than slice 1 (measure defined before mining) |
| **4** | developer playtest of two songs in GD 2.2091 | developer's verdict: in time, readable, fair, looks built |

| # | Bar (slices 1–2) |
|---|---|
| T1 | 5/5 songs playable (sm), whole level with timing on, ≥ 90% of stretches pass on the first build |
| T2 | 5/5 synced by D-012 (every tap on the beat, median \|offset\| ≤ 50 ms) |
| T3 | longest empty stretch ≤ 3.5 s on every song (`metrics.empty_stretches`) |
| T4 | cube stretches ≥ 150 gameplay objects per 100 blocks under decision B (baseline 31.9, terrain t1 87.7, real 382) |
| T5 | 0 copied pieces; only `playtest-ok` object classes; no block scaled past one block |
| T6 | ≤ 10 min per song on the dev PC `[ASSUMPTION: whole-level ship search dominates; measure in slice 1]` |
| T7 | 0 pads with a hazard on or above their arc, 0 jumps over a pad, 0 grid triple spikes |

"Playable" in every report means "playable (sm) in the simulator" until slice 4.

## 8. Docs to update in the same change as the code

`docs/RESEARCH.md` (D-022 and decision B), `docs/ROADMAP.md` (new milestone section, risks), `docs/ARCHITECTURE.md`
(new package, dispatch), `docs/MODEL_DESIGN.md` (generator family), `CLAUDE.md` (`generate-j` command, gotchas),
`HANDOVER.md` §6 once slice 1 passes.

## 9. Slice 0 result (2026-12-15)

`[VERIFIED 2026-12-15 scripts/traj_slice0.py, seeds 0-4, artifacts/trajectory/slice0_s*/report.json]`. Simulator only:
"playable (sm) in the simulator"; nobody has played these in the game.

| Seed | Motifs (beats free) | S0-1 validate(sm) | S0-2 taps on hit, median / max offset | S0-3 max window diff | S0-4 objects / 100 blocks | S0-5 compose + validate |
|---|---|---|---|---|---|---|
| 0 | 18 (17) | pass | 18/18, 2.5 / 5.3 ms | 4.7 ms | 295.1 | 4.5 + 26.3 s |
| 1 | 18 (17) | pass | 18/18, 3.1 / 3.8 ms | 4.7 ms | 353.0 | 4.6 + 26.6 s |
| 2 | 18 (17) | pass | 18/18, 3.1 / 5.5 ms | 4.7 ms | 320.9 | 4.5 + 26.1 s |
| 3 | 18 (17) | pass | 18/18, 3.2 / 5.0 ms | 4.3 ms | 285.6 | 4.6 + 25.0 s |
| 4 | 18 (17) | pass | 18/18, 3.1 / 5.5 ms | 4.7 ms | 333.7 | 4.6 + 28.1 s |

All five bars passed on every seed, each level built once with no repair. For scale: baseline 31.9, terrain mode t1
87.7, real rated levels 382 objects per 100 blocks (counted the same way). The 4.7 ms window difference is one
simulator tick (4.17 ms) plus rounding: it is where the 240 Hz ticks fall, as calibrate.py's docstring expected.

- **What was built:** `gdmaker/timemap.py`, `gdmaker/generate/trajectory/{terrain,motifs,calibrate,compose}.py`,
  `configs/generate_trajectory_v1.json`, `scripts/traj_slice0.py`, `tests/test_timemap.py`, `tests/test_trajectory.py`.
  Copy mode, `plan.py`, `baseline.py` and `generate_level.py` are unchanged.
- **Calibration** of the 14-motif vocabulary at 1x takes about 1.3 s for every case together (cached afterwards).
  Windows: 1 spike 238 ms, 2 spikes 142 ms, 2/3/4-block pits 350/250/154 ms, a 1-row step 392 ms, a 2-row step 242 ms.
  It rejected, on its own, the drops a cube crosses by falling (2-block pit one row down; 2- and 3-block pits two rows
  down) and a 4-block pit one row down onto the ground (96 ms, under the 100 ms floor).
- **Composed windows match calibration** to within one simulator tick (max 4.7 ms difference, under the 5 ms bar):
  a motif measured once really does behave the same after any rest. This is what lets the generator place terrain
  without a search.
- **Your three notes, applied:** (1) floors start at any x and are laid with full blocks flush at both ends, the last
  column overlapping (`terrain.column_centres`), never a gap or a sliver; (2) the composer climbs off the ground
  early and keeps the player on rows 2-5, so the ground shows up as spike beds (density 286-353 objects per 100
  blocks over seeds 0-4, without ceilings or decoration); (3) at 128 BPM only every second beat can take a
  rest-to-rest motif (about half the beats stay free; nothing was placed on them). Chains for close beats are slice 1.
- **What it does not show yet:** a real song (accents, sections, portals), flying modes, how it plays in the game,
  and whether a 392 ms window on a 1-row step still feels like a beat.

## 10. Slice 1, refined after slice 0

1. **Chains for close hits** (developer note 3): when the next hit is under about 0.65 s away, build a multi-press
   chain (stairs of 1-row steps, a jump onto a yellow orb over a pit, spikes between pits) and simulate it for this
   song's actual hit times with `_Engine`, the same way `calibrate.py` measures a single motif: try every press tick
   for press k with presses 1..k-1 at their centres, keep the chain if every press has a window inside the band
   with its centre within a few ms of its hit, else fall back to the single motif on the stronger hit. No rest
   spot is forced and no BPM table is baked in.
2. **Hits from the music:** the baseline's accent picker (`cube_segment_accents` logic: strength, downbeats, gap fill,
   `max_empty_s`) instead of "every beat".
3. **Orbs and pads** (`yellow_orb`, `yellow_pad`, `pink_pad`: `playtest-ok`) as motifs, with the readability rules
   (no hazard on or above a pad's arc, no jump over a pad) as tests.
4. **Portals and the rest of the song:** `TrajectoryGenerator(Generator)` in `generator.py`, wired into
   `generate_level.py` with one `elif`; a cube stretch ends back on the ground before a portal; flying stretches use
   the baseline's ship corridor for now.
5. **Then** bars T1-T7 on the five songs (`scripts/traj_eval.py`), and an in-game check of one level before slice 2.
