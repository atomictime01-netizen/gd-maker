# Creative generator: working plan (revised 2026-12-15; approved by the developer the same day)

Labels as elsewhere: `[VERIFIED <date> <how>]`, `[REPORTED <source>]`, `[ASSUMPTION]` (with how it will be tested).
Decision record: **D-024, approved 2026-12-15** ("Yes, start B1"): decision B and the T4 bar are replaced as in §7,
and the order is B1 before A.

This is the plan we work from. The design is the one in Gemini's two documents, which the developer adopted on
2026-12-15: [CREATIVE_ARCHITECTURE.md](CREATIVE_ARCHITECTURE.md) (three layers: design knowledge mined from rated
levels, a phrase composer, a clean-grid builder checked by the simulator) and
[BLUEPRINT_MINING_SPEC.md](BLUEPRINT_MINING_SPEC.md) (how to mine that knowledge on the CPU). This file adds what
those two leave open: what was checked against our own data, the order of work, and a decision point at every step.
It replaces the first draft of the same day (a path model and a layout model trained on Kaggle); the useful parts of
that draft are folded in below.

## 1. Why

- **Playtest of Pixelland s1b (2026-12-15):** livelier than s1, but rigid, "blocks and blocks" with no gameplay design,
  ship the same (`playtests/2026-12-15_trajectory_s1b.md`).
- **The developer's direction:** stop tuning hand-made rules; learn from the rated levels what good gameplay design is.
- **Run R (2026-11-29) is why we do not simply train a model to draw levels:** a transformer writing whole sections
  as rectangles made only 11.5% beatable samples that needed a press (bar 30%), and half the data did as well as all
  of it (M5_REDESIGN §18). It never knew physics. In this plan the knowledge is mined from data, and physics stays
  with the trajectory engine, which already builds playable, on-beat stretches every time.

## 2. Gemini's documents checked against our data

| Claim | Check | Verdict |
|---|---|---|
| `data/sections/s1/` holds 45,647 rated levels from Easy to Demon | 45,677 level records: 44,172 rated + 1,505 from the unrated reference subset. Bands: auto 769, easy 778, normal 2,132, hard 12,151, harder 14,028, insane 6,554, demon 9,265. Sections: cube 876,077, ship 383,882, UFO 254,691, ball 230,074, wave 157,479, robot 120,365, spider 96,140, swing 8,568 `[VERIFIED 2026-12-15 count over all part files]` | **About right.** Use 44,172 rated. Easy and normal together are only 6.5% of the levels, so easy-band statistics rest on about 2,900 levels |
| Seams: overlapping `ID 1` blocks draw double white lines | `terrain.column_centres` covers a floor "flush at both ends, the last overlapping" `[VERIFIED 2026-12-15 terrain.py]` | **True.** Every floor whose width is not a whole number of blocks has an overlapping last block |
| The `T4 ≥ 150` bar caused the filled brick walls | Terraces are filled down to the ground because of **decision B** (the developer's choice in slice 0, "filled platforms"); T4 was set afterwards to fit decision B (TRAJECTORY_PLAN §7) | **Cause is decision B, not T4.** The fix is the same: D-024 replaces decision B and retires T4 as a bar |
| Snapping to the 30-unit grid costs at most ±48 ms at 1x and sync still holds | The shift is right (15 units at 311.58 units/s). But the on-hit replay only checks that a press *on* the hit survives, not how close the hit sits to its window's edge; with a 100 ms window a 48 ms shift can leave the hit 2 ms from death | **Needs a margin rule:** after snapping, every hit at least 25 ms inside its window, else the other grid neighbour or no snap for that floor `[ASSUMPTION: tested in phase A]` |
| 42% of rectangles and objects in s1 are off the path | CLAUDE.md gotcha from the copy index | **True;** the mining filters to what lies near the path, as the spec says |
| Blueprints are safe to commit and to host publicly | Aggregated counts and step patterns seen in at least 3 creators' levels contain no level geometry | **Safe to commit to this private repository.** Public hosting stays the developer's decision (CLAUDE.md: levels are other players' work) |
| Difficulty ladder: Demon `min_window` 28 ms, Insane 42 ms ... | Our measured median windows: normal 296 ms, hard 258, harder 250, insane 233, demon 167 `[VERIFIED 2026-12-15 26,174 sections]`. The table's limits are not measured | **Mine the limits per band** (phase B) instead of using the table; phase D needs a new playability band per difficulty, which is a change to the `sm` rule and needs the developer |
| New objects (slab 40, half spike 39, small spike 103, pink orb 141, colour trigger) need an in-game check first | CLAUDE.md golden rule; playtest-ok today: block 1, spike 8, yellow orb 36, yellow pad 35, pink pad 140 | **True.** One calibration level before any of them is used |

What rated levels do that s1b does not `[VERIFIED 2026-12-15; RESEARCH "Rated cube sections against s1b"]`:
presses per second are similar (rated 0.81-0.88, s1b 0.98), but rated levels mix quick doubles (24-25% of gaps under
0.35 s; s1b 3%), beats and pauses, and use 10-12 blocks of height per section (s1b's path: 5-6 rows).

## 3. The design in one picture

```text
Layer 1  design knowledge   mined from 44,172 rated levels (train split): move steps, phrases, support topologies,
                            ceilings, cadence, flying corridors, per star band  ->  configs/blueprints_s1.json
Layer 2  phrase composer    4-16 beat set-pieces on the song's phrases; contrast between neighbours; repeated
                            sections (sonora clusters) repeat their phrase sequence with an escalation
Layer 3  builder + physics  airy topologies on a clean grid (floating deck, pillars, bridged deck, slabs, sparing
                            filled terrace), ceiling tunnels; every press calibrated, chained and replayed on the hit
```

Where the learning is: layer 1's statistics and the sequences layer 2 draws from them. The first version draws
phrases from counted patterns (CPU, no Kaggle). If that still plays like a template, a learned sequence model
(the "path model" of the first draft, trained on Kaggle on the same mined steps) replaces the counts: that is
decision point B3 below, not the starting point.

## 4. Order of work and decision points

Every step ends with a written result and pictures. Nothing after a failed decision point starts without the developer.

| Step | What | Decides |
|---|---|---|
| **B1** Measure first (CPU, hours) | The first part of `scripts/mine_blueprints.py`: replay each rated cube section's stored presses, label every press as a mined step (action, height change, gap, support topology, ceiling, pit) as in the spec §2.1-2.2. Report per band: support topology mix, ceiling rate, height use, gap mix, how many sections give clean steps | at least 15,000 cube sections with clean steps; the topology mix and ceiling rate set phase A's weights (we build what rated levels actually use, not what we guess) |
| **A** Clean, airy builder | D-024 in the builder: floors whole blocks on the grid with the 25 ms margin rule (no overlapping blocks); the five topologies and ceiling tunnels in `terrain.py`, drawn from B1's mix; inverted ceiling spikes only where the calibrated jump keeps its window; T4 replaced by the structural measures of §5. Composer unchanged | Pixelland blocks 40-80 before and after; T1-T3, T5-T7 pass on Pixelland and RAIZHELL; no overlapping blocks |
| **B2** Phrase blueprints | Rest of the miner: phrase signatures (3-6 steps, seen in at least 3 creators' levels), transitions, cadence and window limits per band, flying-corridor profiles; `configs/blueprints_s1.json` | the library has enough phrases per band and mode to fill a song without repeating a phrase more than twice per stretch |
| **C1** Phrase composer, cube | `phrases.py`: phrases on the song's phrases, contrast rule, cluster repeat with escalation; steps realised by the existing calibrated motifs plus the new topologies; a step that cannot fit degrades alone | T1-T7 (T4 replaced); closer to rated levels than s1b on gap mix, height use and topology mix (§5); **the developer plays Pixelland: "designed, not a template"** |
| **B3** Only if C1's playtest says "template" | Learned sequence model on the mined steps (Kaggle, at most 2 GPU-hours; numpy inference here) in place of the counted phrases | the same bars as C1 |
| **C2** Modes | Ship (floating islands, corridor profiles from B2), then wave, UFO, ball, and 0.5x/2x; one calibration level for the new objects first | T1-T7 per mode; developer plays RAIZHELL |
| **D** Difficulty ladder | Per-band profiles from B2's mined limits; new playability bands beyond `sm` | needs a separate developer decision (it changes the `sm` rule) |

Rough time: B1 and A, about a day each of work here; B2 and C1 a few days; no Kaggle before B3.

## 5. Measures (replacing T4)

Fixed before any run, computed on gameplay only (blocks, hazards, orbs, pads, path), generated against rated
sections of the same band from the **val** split (the miner reads train only):

1. **Gap mix:** shares of press gaps under 0.35 s, 0.35-0.6 s, 0.6-1 s, 1 s or more.
2. **Height use:** height span per section and the distribution of standing rows.
3. **Topology mix:** shares of floating deck, pillar, bridged deck, slab, filled terrace, ground; ceiling rate.
4. **Interaction mix:** sections with orbs, pads; orb and pad presses per minute.
5. **Variety:** distinct phrase signatures per minute; the share of a level taken by its most repeated phrase.
6. **Originality:** no stretch longer than 8 blocks matches a training section cell for cell.

Each is reported as the distance between generated and rated; the bar for C1 is "closer than s1b on 1-3".
T1-T3 and T5-T7 stay as they are.

## 6. What stays

Copy mode (tag `copy-c1`, untouched); `plan.py`, `baseline.py` untouched; the trajectory engine (calibration, chains,
on-hit replay, pad and orb bypass rules) as layer 3; the `sm` band until step D; sonora untouched; the miner reads
the train split only and writes no level IDs, names or geometry.

## 7. Decisions needed from the developer

1. **D-024:** replace decision B (filled terraces) with the airy topologies and ceiling tunnels; floors on the grid
   with no overlapping blocks; T4 retired as a bar in favour of §5.
2. The order: **B1 (measure) before A (build)**, so the builder's topology weights come from rated levels.
   Gemini's order is A first; B1 is a few hours and keeps us from guessing.
3. Commit slice 1b, the playtest log and these documents (including Gemini's two) on the branch `trajectory`.
