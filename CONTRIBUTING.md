# Contributing to `gd-maker`

Thanks for checking out `gd-maker`! This repo started as a single-developer research project and is now being opened up so anyone interested in **procedural/AI game design, rhythm sync, or RL with physics verifiers** can build on our hard-won foundation instead of starting from scratch.

---

## 🗺️ Where to Focus (Active vs. Archived Code)

Because this repository preserves its full research trail, knowing which folders are **active** vs. **archived** saves hours:

| Zone | Paths | Purpose | Should new PRs build here? |
|---|---|---|---|
| **⭐ Active AI Frontier** | `gdmaker/learned/cube_struct.py`<br>`gdmaker/learned/cube_struct_lm.py`<br>`scripts/cube_struct_*.py` | Structural token language (`97.2%` fidelity) + causal Transformer + preview generator | **Yes — primary target for AI improvements** |
| **⭐ Core Engine** | `gdmaker/ir/`, `gdmaker/sim.py`, `gdmaker/playability.py`, `gdmaker/validate.py`, `gdmaker/export/` | Level IR, 240 Hz C++ simulator bridge, 4-tick tap windows, `.gdlvl` export | **Yes — keep rock-solid & well-tested** |
| **Stable Fallbacks / Baselines** | `gdmaker/generate/copy.py` (tag `copy-c1`)<br>`gdmaker/learned/whole_block_v3.py`<br>`gdmaker/generate/design/` | Working comparison baselines and Copy Mode fallback | Avoid breaking; keep as clean benchmarks |
| **Archived Experiments** | `gdmaker/learned/pathgrid.py`, `infer_v2.py`, `song_v2.py`, `steplang.py`<br>`gdmaker/generate/section_tokens.py` | Earlier `Run R`, `L1`, and `s7` pixel-grid experiments | Keep passing tests, no need to extend |

---

## 🎯 High-Impact Contributions Wanted

Everything below maps directly to [docs/OPEN_SOURCE_ROADMAP.md](docs/OPEN_SOURCE_ROADMAP.md):

### Good First Contributions (No GPU or Dataset Required)
1. **Linux / Colab C++ build script for `simcore`:** We currently have `scripts/build_simcore.ps1` (Windows MSVC). Adding `scripts/build_simcore.sh` (`g++ -O3 -shared -fPIC`) unlocks running the 240 Hz simulator directly inside Linux CI, Colab, and Kaggle notebooks for online RL/DPO!
2. **In-game object verification (GD `2.2091`):** Our structural vocabulary has 114 object types, but only 4 (`1`, `8`, `35`, `36`) were strictly game-tested in `TASK-017` — which caused richer candidates using object `39` to be skipped! Building a tiny calibration `.gdlvl` for the top ~15 structural object IDs unlocks much richer levels immediately.
3. **Structure-utilization scoring in `scripts/cube_struct_lm_preview.py`:** Right now, a candidate passes even if the cube runs *under* floating platforms (`TASK-017` section 1). Adding a simple metric (`structures_used_ratio` + `max_bare_ground_gap_s`) to candidate ranking gives an immediate quality boost with zero retraining.
4. **Richer standalone `librosa` segmentation:** `gdmaker/music/adapter.py` now includes an automatic standalone `librosa` fallback when `../sonora` is absent. Improving its section boundaries (e.g., spectral novelty / self-similarity) makes standalone mode even closer to `sonora`.

### Major ML / Research Missions
5. **Beat-conditioned `cube_struct` dataset (`<taps=...>`)**: Extract exact required-tap block offsets from the 8,554 screened Cube sections using the 240 Hz simulator and add them to the sequence header.
6. **GPU SFT training notebook/script (Kaggle/Colab):** Scale up from our 780k CPU model (`lm_100`) to either a **15M–25M custom Transformer** or **`Qwen2.5-0.5B/1.5B` + LoRA (Unsloth)** on `cube_struct` tokens.
7. **240 Hz Simulator-Rewarded DPO / GRPO:** Generate candidate pools, score them with our human-playability + beat-sync + structure-usage rubric, and run DPO/GRPO to drive raw good-section rate past `70%`.
8. **Multi-mode structural languages:** Extend `cube_struct.py` to Ship, Ball, UFO, Wave, Robot, and Spider (all already present in `data/sections/s1/`).

---

## 🛡️ Engineering & Research Guardrails

Before opening a PR, please follow these project-wide rules (each one came from a real bug we hit):

1. **Never treat `beatable: bool` as "playable."**
   - Always check **4-tick normal taps** (`>= 17` ticks / `70.8 ms` window), **0 hold-only presses**, and actual **structure engagement**.
   - Keep `sim_playable`, `passes_playtest_checks`, and `actual_player_feedback` strictly separate in reports.
2. **Never leak creators across train/val/test splits.**
   - Split strictly by creator hash and quarantine near-duplicate sections (such as RobTop level remakes) with validation priority, as implemented in `scripts/cube_struct_audit.py`.
3. **Measure anti-copying on generated outputs.**
   - Always report 8-word Jaccard overlap against training sections so improvements reflect real generalization, not memorization.
4. **Keep local Windows inference PyTorch-free (or optional).**
   - Windows Smart App Control blocks unsigned `torch` DLLs on some machines. Keep core generation and unit tests runnable with pure Python + NumPy (or GGUF / optional extras).
5. **Never commit copyrighted or bulky files.**
   - Do **not** commit `data/`, `runs/`, `artifacts/`, `.gdlvl`, `.gmd`, audio files, model checkpoints (`.pt`, `.ckpt`, `.safetensors`, `.npz`), or screenshots containing real creator level sections.
6. **Run the fast test suite before submitting:**
   ```powershell
   $env:PYTHONDONTWRITEBYTECODE = "1"
   .venv\Scripts\python.exe -m pytest -m "not slow" -q -p no:cacheprovider
   ```
   *(On Linux/macOS: `PYTHONDONTWRITEBYTECODE=1 pytest -m "not slow" -q`.)*

---

## 📚 Reading Order for New Contributors

1. [README.md](README.md) and [docs/APPROACHES.md](docs/APPROACHES.md) — Overview, and what was already tried
2. [docs/OPEN_SOURCE_ROADMAP.md](docs/OPEN_SOURCE_ROADMAP.md) — Next-generation GPU + beat-sync + DPO/GRPO gameplan
3. [docs/LEARNED_DESIGN_PLAN.md](docs/LEARNED_DESIGN_PLAN.md) (`§21–§23`) — Exact numbers for `cube_struct.py`, `lm_100`, and `TASK-017`
4. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Module contracts and data formats
