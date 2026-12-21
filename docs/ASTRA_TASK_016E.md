# TASK-016E · Learning from simulator feedback

## Experiment

The frozen TASK-016 designer drew 96 layouts from 48 Normal training requests, two per request, equally spread across the three local activity tiers. The project simulator judged the untouched draws. A strong positive needed a route with required input, a Cube exit, four-tick replay, a raised landing, at least two required press windows and at least 70 ms in the tightest recorded window. These are quality measurements. They specify no obstacle types, spacing or level designs.

Seven generated samples passed that criterion. The 70 training comparisons penalized 66 unsuccessful searches, two passive layouts and two weaker playable alternatives. Seven pairs preferred another generated layout from the same request. The other 63 preferred the source creator's section as an imitation reference. The source examples come from the earlier screened cohort and were not all independently verified against the stricter target. Nineteen draws were skipped, including cases without a suitable comparison. Search failure is evidence about this solver and budget, not a proof of impossibility.

For a blocked sample, the trainer finds the structural phrase near the furthest point reached. It scores a local token window around that position with earlier words as context. Other comparisons use the end of the sequence. The preference loss compares average log probabilities relative to the frozen model and is added to a real-section imitation loss. Both new checkpoints started from the original weights and used two passes, 140 updates and the same real anchors in the same order. The imitation-only control omits the preference gradient. No hand-authored obstacle sequence, post-generation repair, resampling or in-game export was used.

## Evaluation protocol

Use 23 Normal validation requests disjoint from training creators and previous generation requests. This leaves eight low, twelve mid and three high activity targets. Each arm gets the same two seeds per request. Count both draws, including invalid sentences. The unit of generalization is the request. Averages across successful outputs alone can hide declining yield.

Active success requires input, successful short taps and a Cube exit. The stronger gameplay measure adds the raised landing, two-press and timing criteria above. The additional export screen requires an active success, the timing floor, game-checked object IDs and no near-copy against the 3,244 fitted sections. It cannot verify appearance, scale, rhythm or in-game behavior.

## Reproduction

From gd-maker, use the local Python environment with the C++ simulator configured and one BLAS thread. Run scripts/astra_016e.py feedback original, then scripts/astra_016e_train.py, scripts/astra_016e_report.py and scripts/astra_016e_check.py. Use a separate clean output location for an independent rerun. Existing sample logs resume by request and draw. Weights and raw rows stay under runs/astra/task016e.

## Results and decision

**Retain the original checkpoint.** Neither fine-tune improved generation. Columns below count independent draws by policy on the same 23 requests and two seeds each. No searches timed out.

| Of 46 draws | Original | Imitation only | Feedback |
|---|---:|---:|---:|
| Decoded | 44 | 40 | 41 |
| Route found | 18 | 15 | 12 |
| Active short-tap success | 14 | 11 | 9 |
| Raised landing | 9 | 8 | 6 |
| Raised, two required presses and timing floor | 6 | 4 | 4 |
| Extra export screen | 6 | 3 | 3 |
| Both stronger gameplay and export screen | 1 | 0 | 0 |
| Active near-copy flags | 1 | 0 | 1 |
| Search stopped before 10% | 11 | 15 | 16 |

At least one active success occurred for 11, 10 and 7 requests respectively. Feedback gained three active draws over the original and lost eight. It gained two stronger gameplay draws and lost four. Median required presses among active successes were 7, 6 and 7. Median structural element counts were 17, 20 and 10. The latter suggests a risk of simplification, though element count can also reflect clutter. These are small samples and the sets of successful cases differ.

On 58 Normal development sections, token loss fell from 1.17554 to 1.16827 with imitation and 1.16817 with feedback. This small gain did not transfer to playability. Both variants regressed, so the data cannot isolate the cause. Only seven pairs had a generated winner. A local loss near the stopping point can also penalize structures whose failure was caused by an earlier takeoff.

Next test a single change on training creators. Branch from the same viable prefix and sample multiple continuations. Compare siblings only where the simulator finds a clear difference in reachable landings or active gameplay at comparable complexity. Keep a separate failure-analysis set. Reserve new creators before evaluating any new checkpoint since the current Normal generation pool has now been used. Avoid repeated tuning on these 23 requests.

[Per-case metrics](../runs/astra/task016e/report.json) · [Qualifying feedback draws](../runs/astra/task016e/comparison.png) · [Lost qualifying draws](../runs/astra/task016e/regressions.png). The route diagrams use simplified symbols. No in-game playtest. Targeted checks passed for frozen hashes, creator separation, loss gradient, sequence masking, finite weights, paired headers, absence of inserted designs and deterministic regeneration. The full repository suite was not rerun.
