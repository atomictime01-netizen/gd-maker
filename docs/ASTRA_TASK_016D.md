# TASK-016D · Evaluating movement throughout a Cube section

**Decision.** Retain the frozen designer and the independent full simulator checks. Whole-section search improved the selection of active layouts over the opening predictor. The learned guidance did not consistently outperform the same search with random pruning. Keep this local experiment separate from the default generator.

## What was learned

The designer generated all structures. No new layout rules or geometry edits were used. A separate 80-hidden-unit network learned from the simulator. Short searches found reference paths in 450 training and 90 development sections from disjoint creators. Seven additional training sections were unresolved and skipped. The evaluator saw 5,966 training states and 1,176 development states. These included ten evenly spaced positions per route where available and some nearby states reached by trying different inputs.

Inputs include a player-relative grid, vertical velocity, previous input, grounded state, gravity, size, speed, height and remaining distance. For waiting, tapping immediately or tapping after 24 ticks, the targets were survival and survival with a landing in the next 120 ticks or until the goal. The forecast spans half a second and is repeatedly applied throughout search. A landing here can be on the ground. Raised platform use is checked separately.

| Held-out probe | Network accuracy | Most frequent result per action | Probability error, network / baseline |
|---|---:|---:|---:|
| Survival | 79.7% | 66.2% | 0.156 / 0.222 |
| Survival with landing | 77.9% | 58.7% | 0.164 / 0.240 |
| Survival in latter half | 80.8% | 69.1% | 0.148 / 0.211 |
| Survival with landing in latter half | 77.2% | 58.6% | 0.171 / 0.238 |

Probability error is mean squared error. Latter-half measurements use 527 states. Multiple probes come from the same route.

## Paired selection

The frozen model produced three draws for each of 18 Normal validation requests unused in previous generation tests, six per local activity tier. Each method picked one of the same three. The simulator expanded wait and four-tick tap actions every 24 ticks, retaining two distinct states. Where pruning was needed it used seeded random selection or the learned forecast. Both ranked layouts by completion, whether doing nothing failed, raised contact and progress. The wider follow-up kept four states with decisions every 12 ticks. The independent TASK-016 audit determined the scores below. The selected layout can have a successful independent route even when the small search misses it.

| Fresh requests, out of 18 | Route | Active short taps | Raised landing | Raised and ≥70 ms | Extra screen |
|---|---:|---:|---:|---:|---:|
| First readable | 7 | 4 | 3 | 3 | 1 |
| Opening model | 7 | 4 | 1 | 1 | 2 |
| Random pruning | 9 | 6 | 3 | 2 | 1 |
| Learned pruning | 9 | 6 | 3 | 2 | 1 |
| Wider random | 10 | 8 | 6 | 4 | 0 |
| Wider learned | 10 | 7 | 5 | 4 | 0 |
| Available in any draw, per metric | 11 | 10 | 9 | 6 | 2 |

The small search itself completed 8 of 54 candidates with guidance versus 7 without, and the wider search completed 12 versus 13. Every returned path replayed to the goal. The prior 30 requests from TASK-016C also showed no advantage. Guided versus random selected 9 versus 10 active sections at the smaller budget and 10 versus 11 at the wider budget. No audit search timed out. These small comparisons use one random seed. The wider trial is exploratory.

Active requires a required press, four-tick survival and Cube exit. The extra screen adds a measured minimum window of 70 ms, checked object IDs and no near-copy among 3,244 fit examples. No player has tested these outputs. [Fresh landing examples](../runs/astra/task016d/landings.png) show why a single raised landing can still allow most structures to be bypassed. Request 11 also has a 50 ms window.

## Next experiment

Freeze a new evaluation set before further tuning. Teach the model the likelihood of reaching a later checkpoint from each candidate state, using successful and failed branches, including off-route and generated training cases. Include a separate measure of meaningful terrain use, such as whether a reachable route bypasses most of the designed section. Compare against repeated random seeds at identical search budgets. Report checked IDs separately. Only two fresh requests had any candidate meeting the extra screen, so improving selection alone cannot produce broad coverage.

## Reproduce

From gd-maker with the local C++ simulator configured, use the project Python with -B. Run scripts/astra_016d.py, scripts/astra_016d_fresh.py, scripts/astra_016d_beam.py fresh prior, the same beam command with --wide, then scripts/astra_016d_report.py. Use a separate clean output folder for independent runs because existing files resume. [Machine-readable results](../runs/astra/task016d/results.json). Hash, creator split, finite weights, sample pairing, choice and replay checks passed. No repository-wide test run or game export.
