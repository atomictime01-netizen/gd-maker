# Creative generator: working plan (revised 2026-12-15; approved by the developer the same day; B1 passed, §8)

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
0.35 s; s1b 3%), beats and pauses. (A first version of this line also compared height: "10-12 blocks per section
against s1b's 5-6 rows". That compared the height of everything in a rated section, scenery included, with the height
of s1b's path, and is withdrawn; B1 below measures height changes along the path instead.)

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

## 8. Step B1 result (2026-12-15): passed

`[VERIFIED 2026-12-15 scripts/mine_blueprints.py steps + report -> data/blueprints/s1_steps.jsonl.gz,
runs/blueprints/b1_report.json; gdmaker/data/steps.py; tests/test_steps.py; 12 random sections drawn and checked by eye
in runs/blueprints/b1_check/]`

**How:** every played cube section with presses in the rated levels (45,053, all speeds) was replayed with its stored
comfortable presses; each press was labelled from the replay (`gdmaker/data/steps.py`): jump or orb (the simulator's own
list of activated rings), standing height before and after, gap to the next press, what the player lands on, headroom,
hanging hazards, pit and hazards below; pads apart. 2.5 minutes with 4 workers.

| Outcome | Sections |
|---|---:|
| Labelled | 21,311 (train 19,160) |
| Mini or upside down at the start (not labelled yet) | 15,545 |
| Stored presses die on replay | 8,147 (27% of those tried; the copy index saw the same effect) |
| Not every stored press used | 50 |

**Decision point: met.** 17,356 train sections are clean (every landing found on a rectangle) against the bar of
15,000; 9,163 of them at 1x. Thin spots: easy 240 and normal 846 clean sections, so easy-band numbers rest on few
levels; sections that die on replay are left out, which may favour simpler sections `[ASSUMPTION: not measured]`.

**What rated cube gameplay is made of** (train split, per press unless stated; "s1b" from Pixelland s1b's report):

| | normal | hard | harder | all bands | s1b |
|---|---|---|---|---|---|
| Presses per second (median section) | 0.78 | 0.92 | 0.99 | 0.97 | 0.98 |
| Gap < 0.30 s / 0.30-0.46 / 0.46-0.75 / 0.75-1.3 / > 1.3 | 16 / 18 / 20 / 29 / 17% | 18 / 18 / 26 / 27 / 12% | 22 / 20 / 28 / 23 / 8% | 21 / 20 / 26 / 24 / 9% | 3 / 0 / 45 / 33 / 18% |
| Press uses an orb | 11% | 19% | 26% | 24% | 3% |
| Height change of a jump: up 1-2 / level / down | 54 / 34 / 11% | 52 / 31 / 15% | 52 / 29 / 17% | 51 / 31 / 16% | 25 / 52 / 23% |
| Jump over a pit (floor drops a block or more) | 44% | 46% | 50% | 48% | |
| Hazards passed over per jump (mean) | 1.8 | 2.1 | 2.2 | 2.3 | |
| Ceiling within 3 blocks of the jump's top | 18% | 23% | 30% | 29% | 0% |
| Hazard hanging within 3 blocks above | 13% | 22% | 30% | 28% | 0% |
| Gravity flipped (blue orb/pad, portal) | 2% | 4% | 8% | 8% | 0% |

What the player lands on (easy to hard, 0.5x and 1x, landings on structures only, 17,740):
pillar or narrow step 25%, ground 22%, deck (floating, up to 1.6 blocks thick) 18%, slab 14%, filled terrace 14%,
thick floating block 6%, bridged deck 3%. Pads per section: the median section has none, the upper quarter 10-24 per
minute; blue pads (gravity) are 30-45% of pads, yellow 33-55%.

What this means for phase A (the builder):

- **Filled terraces are 14% of landings, not the rule.** s1b lands almost only on filled terraces (decision B). Phase A
  draws the landing kind from the mix above for the chosen band; "pillar" includes narrow stair steps.
- **Ceilings and hanging hazards are a fifth of easy-to-hard jumps** and a third of harder ones; s1b has none.
- **Climbing is done by presses, falling mostly is not:** half of all jumps go up 1-2 rows and a sixth go down
  (rated players mostly drop by walking off ledges, which needs no press). s1b climbs on a quarter of its jumps.
- **Rhythm:** a fifth of the gaps are under 0.30 s (mostly orb chains and quick doubles) and a fifth 0.30-0.46 s;
  s1b has almost none of either. That is phrase work (C1), but the builder must offer shapes for it.

Defined here differently from BLUEPRINT_MINING_SPEC §2.2: no reach filter is needed (labels come from the replayed
path, not from all geometry); landing kinds add slab, thick floating, into-orb and onto-pad; "pillar" covers narrow
stair steps; height change is from standing height to standing height. Mini and upside-down sections, and the phrase
signatures, come in B2.
