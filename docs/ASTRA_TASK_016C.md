# TASK-016C · Physics and movement learning

Experimental, CPU only. No level templates, inserted geometry, training on validation creators, game exports or default changes. The first experiment fine-tuned the existing designer. The second trained a separate predictor that selects among unchanged outputs of the original model. Keep both experiments out of production.

## 1. Fine-tuning the designer

The dataset records starting height but lacks a reliable continuous incoming velocity. I used ground, elevated support crossing the entry boundary, or neither as three categories. This is a benchmark using the source boundary, an approximation of the information a preceding section would supply. Grounded status and velocity are not guaranteed by this category.

I sampled 900 fit and 120 development sections from the original creator-disjoint split. For each, the C++ simulator tested the first complete structural phrases up to 96 words for 80 ticks at 240 Hz, with release or a four-tick jump. Outcomes were death, grounded, or one of three vertical displacement bins. The truncated prefix can omit later objects. The extra prediction tasks appear after the prefix and are masked out of generation. Neither outcome was fed to the model. The context-only control used the same rows and three epochs without the extra prediction loss.

The movement model got 120/240 development outcomes right. Always predicting the most frequent training outcome for each action got 118/240. Prediction loss on development prefixes improved from 1.320 to 1.279, slightly behind context-only at 1.276. The training subset was Hard-heavy (688 Hard, 150 Normal, 62 Easy). Neither model improved raw generation. Fine-tuning short prefixes may damage longer outputs. The small auxiliary loss, missing incoming state and band imbalance are possible causes to test.

## 2. Predicting movement separately

I trained a 64-hidden-unit neural network on 2,000 fit sections plus a height-perturbed version of each. It reads a player-relative occupancy grid of solids, hazards, interactive objects and other geometry. Six simulator targets represent half-second survival, either releasing or starting a four-tick jump at tick 0, 15, 30, 45 or 60. The score is mean predicted survival. It receives no search labels or level identifiers at selection time.

On 180 unmodified development sections, survival classification accuracy was 84.6% versus 77.4% for the most common training result per action. Mean squared probability error was 0.124 versus 0.176. These measure the first half-second only.

## 3. Generation results

Thirty Normal validation requests, ten per local activity tier, excluded prior TASK-016 and 016B generation headers. Each fine-tuned model drew once per request using the same seed as the original. The follow-up reused those 30 requests and added two original model draws each. The fair selection comparison uses the same 90 candidates for both policies. All candidates were audited separately from selection.

| Policy | Route | Active short taps | Raised landing | Raised and ≥70 ms | Extra screen |
|---|---:|---:|---:|---:|---:|
| Original first draw | 9 | 8 | 5 | 3 | 1 |
| Entry context fine-tune | 4 | 2 | 2 | 0 | 0 |
| Entry plus movement fine-tune | 3 | 2 | 0 | 0 | 0 |
| First decodable of three | 11 | 8 | 5 | 3 | 1 |
| Movement predictor of three | 12 | 9 | 6 | 5 | 1 |

Each row is out of 30. An active success needs a required input, short-tap replay and Cube exit. Raised means at least one airborne-to-ground contact above the floor. It can precede a long bypass. The extra screen requires active success, minimum measured route window of 70 ms, game-checked IDs and no near-copy among 3,244 fit cases. It does not guarantee good gameplay. No search timed out.

The movement predictor changed 14 choices relative to the first draw. Against first decodable it halved searches stopping before 10% (10 to 5), gaining one completion and losing none. This is exploratory and too small to establish a reliable full-section gain. Across all three draws, only 15 requests contained any successful route and 12 contained any active success. Selection alone cannot rescue the rest. [Visual comparison](../runs/astra/task016c/examples.png) includes a route that bypasses most structures on the floor.

## Decision and reproduction

Keep the original weights. Test movement prediction at successive landing points with actual simulator states, including vertical speed and input history. Compare reachability of the next landing and continued active traversal with simply surviving. Reject sections where the intended content is bypassed. Keep all design choices learned. Reserve fresh requests before tuning.

From gd-maker, use local Python with the C++ simulator configured. The final script snapshots are under scripts. Run astra_016c.prepare() once before astra_016c.py, then astra_016c_eval.py original physics context, astra_016c_motion.py, astra_016c_pool.py, astra_016c_checks.py and astra_016c_report.py. Use a clean output folder for independent runs because generation resumes existing records. [Results and selections](../runs/astra/task016c/report.json). Targeted integrity checks passed. No full test suite or in-game playtest for these experiments.
