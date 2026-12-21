# HAG-56 — Static Prep: Frozen 10-Section Holdout Regression

- **Work ID:** `HAG-56` (`conv-6a65a9`)
- **Status:** **STATIC PREP COMPLETE — HELD PENDING DIRECT MIRA HAG-55 CPU RELEASE.** Zero Python/simulator processes executed while Mira holds CPU; zero tuning, zero edits to `HAG-54/whole_block_v1.py`, zero repo/workflow/sealed touches.
- **Unchanged Frozen Builder:** `C:\Users\atomi\HarnessAgents\hive\agents\jim-mxuujmdq\scratch\HAG-54\whole_block_v1.py` (pre-run SHA-256 asserted `0390c2da0b615180a8a9e812f668825868247d8299fee3095821c5d41d47a6ea` before AND after execution).
- **Stage-1 Weights (Read-Only):** `gd-maker/runs/s7_v2/trained/stage1_weights.npz` (asserted `55c724fc56f64fd8041a6d57a0fa70b0b248dd8519d56bc9ba089bc2f746b869` before AND after).
- **Target Scope:** Strictly the `10` remaining `HAG-50` cached cubes (`pixelland s00, s01, s03, s04, s06, s07` + `werq s00, s01, s02, s03`), `4` deterministic Stage-1 candidates per section (`40` candidates total, `BASE_SEED = 20261219`, `song_offset = {pixelland: 0, werq: 100}`), per-section atomic checkpoints (`checkpoints/<sec_key>.json` + `metrics.json`), equal-scale before/after PNGs (`pngs/<sec_key>_compare_{clean,annotated}.png`), repeated-layout SHA-256 detection, height-diversity metrics, ignored-token tallies, and separate intended-replay vs fresh-fairness reporting.
- **Staged Serial Execution Command (run ONLY after direct Mira HAG-55 CPU release & RAM check):**
  ```powershell
  python "C:\Users\atomi\HarnessAgents\hive\agents\jim-mxuujmdq\scratch\HAG-56\run_hag56.py" 2>&1 | Tee-Object -FilePath "C:\Users\atomi\HarnessAgents\hive\agents\jim-mxuujmdq\scratch\HAG-56\run_hag56.log"
  ```
