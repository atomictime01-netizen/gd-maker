# Sonora • Desktop handover • 20 December 2026

## Open this project

Use C:/Users/atomi/OneDrive/Documents/ClaudeCodePro/sonora-root/gd-maker in Desktop. This is the generator repository inside Sonora. Branch trajectory last pushed at 7ac28754bcfb7327a1b81ebc4cdcf0943b9ebd77. Leave existing HANDOVER.md, local .agent-workflow/, runs/, simulator builds and user levels intact. This handover and the companion desktop-evidence folder are local additions. No worker session is needed to read them.

**Decision.** TASK-011 report 13 approved. TASK-012 report 14 remains HUMAN_INPUT_REQUIRED. Keep the learned readability ranker experimental. The strongest next direction is to build full squares and properly grounded spikes directly from the intended route while preserving musical timing. Later pilots ran outside the repository and have not changed defaults.

**Player feedback.** The user weakly preferred B. Both variants still looked jagged and unpredictable. Thin rectangles where a square should be, floating fragments, malformed triangles and unclear safe landings make hazards difficult to read. Aim for consistent silhouettes, readable spacing, familiar repeated forms and purposeful differences. Do not infer general player approval or identify a winning model from one preference. Original recording on this PC is Downloads/Recording 2026-12-19 210533.mp4.

## First Desktop session

Open desktop-evidence/sonora56.html in a browser for 12 comparisons including annotations. These show the earlier direct builder. Read the latest pilot below separately. Ask Desktop to compare whole_block_v2.py with whole_block_v1.py, locate the selected triggers and compare required presses against music targets. First reproduce the two development sections. Freeze the candidate policy before any wider evaluation. Preserve all rejected examples. No model retraining is required for this experiment.

Read CLAUDE.md, SPEC.md, HANDOVER.md, docs/ROADMAP.md, docs/LEARNED_DESIGN_PLAN.md §17 onward and docs/RESEARCH.md §2.35 onward. Consult .agent-workflow/task.md, claude-report.md, gemini-review.md and state.json for the formal requirements. Use the local .venv and existing simulator. The previous full non-slow test command was .venv/Scripts/python.exe -m pytest. Keep large steps serial, checkpoint sections, and check available memory and disk before starting. Earlier low commit memory stopped a joined-level comparison.

## Who did what

HAG numbers identify office tasks. Local originals live under C:/Users/atomi/HarnessAgents/hive/agents/<owner>/scratch/HAG-<number>/. Selected later scripts and reports are copied under desktop-evidence. Rebase hard-coded scratch paths to a new local working folder before rerunning. Old script comments may refer to an earlier pilot. Do not overwrite prior results.

| Owner | Work and outcome |
|---|---|
| Tom Boss | HAG-1 onboarding, scheduling, review separation and CPU coordination. Recorded player feedback, preserved sealed evaluations, built the gallery and checked whether choosing another existing layout could close the rhythm gap. |
| Pam, pam-mxtvz716 | HAG-2 reproduced TASK-010 evidence. HAG-19 built the TASK-012 feature extractor, synthetic pair generator, rule baselines, learned ranker, diagnosis and matched evaluation. Fixed review findings, archived the withdrawn freeze and trained the corrected model once. Report 14 documents a partial result. |
| Ellis, ellis-mxtw2jmx | HAG-4/5 recovered generator context and implemented TASK-011 tap and ship diagnostics. Fixed portal-crossing holds, four-tick normalization, obstacle versus sequence windows and statistical reporting in revision 13. |
| Independent temporary reviewers | worker-sonora-review11 approved TASK-010 and issued TASK-011. worker-sonora-review12 required revision. worker-sonora-review13 approved the rerun after 289 tests passed and four were deselected. worker-sonora-structure12 issued TASK-012 in HAG-18. |
| Phyllis, phyllis-mxtzhqtc | HAG-20 original 96 pairs had no proven common routes. Withdrawn, never use invented routes. HAG-23 built 24 new matched pairs with identical verified simulator trajectories. These are design judgements. The author had seen the feature list. |
| Mira, mira-mxtw2kso | HAG-27 identified flat classification, ship height and hazard separation errors. HAG-28 independently sealed corrected scores. HAG-35 pushed the checkpoint. HAG-37 reviewed report 14, repeated 325 passing tests with four deselections and held deployment. HAG-40/42/45/46/48–52 traced geometry issues, built and evaluated repairs, then designed direct generation. |
| Jim, jim-mxuujmdq | HAG-54 implemented whole_block_v1 from Stage 1 routes. HAG-56 tested unchanged code on ten more sections, saved all outcomes and rendered comparisons. |
| worker-sonora-pace60 | HAG-60 explored improving required jump counts on the two development sections. Its isolated version is not an accepted replacement. |

## Evidence and limitations

**TASK-011.** Six of eight levels survive four-tick cube taps when ship-crossing holds are retained. Both s7 v2 levels require a hold. All eight have some windows under 70 ms, including the enjoyed Hybrid level. Compare shares and distinguish the obstacle from the fixed next input. Pixelland v1 press zero has 320.8 ms on its obstacle and only 4.2 ms in sequence. Ship tests on 48 shared paths rule out pin order as the main explanation. Both path choice and grid weights are implicated. Saved epoch and training confounds remain open.

**TASK-012.** Preserve .agent-workflow/deliverables/TASK-012/frozen_ranker. Corrected weights e3de36c91fb8ec95deec341d129aca73e52c29fb7db4e476ac174f69c5323262 and manifest 72e41beed70ae0eda0b784f9e64534b223fb63749e0c1a5a2a798cc2dcf6a73a. Feature version 3, 16 hidden units, seed 0, data seed 20261219. Never score the superseded first freeze. Keep private labels, keys and per-case scores separate from training. Synthetic agreement was 97.5% internal and 98.5% on excluded families versus 93.6% for the composite rule. Exploratory challenge score 23/24 versus 24/24 for the rule. Flat filler still beat generated cube sections in 26% and 52% of Pixelland v2 and v1 comparisons, 18% and 67% for Werq. Keep the active-content requirement ahead of scoring. On 20 matched sections, eight cube choices changed with mixed landing and hazard results. Ship candidates were too sparse. All six joined levels passed the simulator but failed the short-tap check. No player test.

**Geometry.** HAG-40 traced quarter-block fragments and preview shape errors. HAG-42 snapping broke a replay and exposed a shortcut. HAG-45/46 retained landing supports and corrected edges. HAG-48 lost 51/113 hazards on ten sections. HAG-50 kept 89/133 across twelve, with 262 whole blocks, 12 fresh fair routes and 11 original replays surviving to rest. HAG-51 found no general repair for all three problem cases. Inspect Pixelland 00, Werq 00 and 03.

**Direct builder.** HAG-54 used Stage 1 routes without Stage 2 raster or fallback. Eight candidates on Pixelland 02/05 passed. HAG-56 produced 31/40 passing candidates and ten unique selected layouts. Four builds lacked usable events, two were inactive, three skipped triggers. All ten selections passed intended replay and independent fairness with resting exits. None had ordinary taps below 17 ticks. Nine survived all four-tick taps. These are new intended inputs, not exact original-level replays. Mean minimum window improved from 199.2 to 298.4 ms. The ten selections lost spikes from 75 to 44, peaked at one or two blocks high, and missed required press targets by 2.22 on average versus 1.15. Eight of ten could not meet the 1.5 maximum gap by reranking. Of 142 ignored events, 76 were outside margins and 35 too close. The ten sections have been examined previously and cannot serve as fresh unseen songs.

## Roadmap

1. Preserve whole 30-unit blocks, grounded standard spikes, two-block minimum landings, active orbs and pads, safe exits and no dormant triggers. Recover beat-aligned presses by improving event placement near boundaries and spacing. Avoid empty bridges, passive shortcuts and forced repetition.
2. Compare frozen policies on the same seeds with four candidates per section. Count failed builds and fallbacks separately. Require intended survival and rest, independent fair active routes, zero ordinary taps below 17 ticks, mean absolute press gap at most 0.75 and maximum 1.50, and at least four spikes on steady or busy sections. Inspect height variety, hazard spacing and whether each jump is necessary.
3. Evaluate truly unseen songs and full transitions, including ships. Verify simulator parity in the target game. Prior simulator used 2.2081 physics against target 2.2091. Present equal-scale clean screenshots before annotations and ask the player about safety, predictability and musical sync. Record the human decision separately from technical tests.
4. If accepted, add an opt-in builder at assemble_v2.generate and song_v2.model_sampler with logged fallback. Preserve existing validation and default behaviour until reviewed. Recheck all tests and original level exports. Do not mark TASK-012 approved merely because the new experiment passes.
5. Continue the M5 learned generator roadmap, revisit ship training and cadence controls, then M6 conditioning and controls, M7 backend and M8 frontend. Reconcile earlier codec, validator, music, dataset and outstanding game playtest checklists in docs/ROADMAP.md before release.

## Final experiment before desktop migration

HAG-60 completed in 124.83 seconds. The new builder schedules retained events and supplemental jumps on a half-beat grid, balancing route displacement against timing error. All eight pilot candidates passed the local gates. Both Pixelland 02 and 05 now have a five-press option with minimum window 291.7 ms and absolute press gaps 0.4383 and 0.1307 respectively. Some alternatives still require just three presses. Check the four PNGs under desktop-evidence/HAG-60/pngs and inspect metrics.json. Compare route identity, skipped tokens and whether supplemental jumps still express the music. This pilot revisited two known sections. No ten-section v2 validation, unseen-song validation or in-game confirmation yet. Start there before changing defaults.
