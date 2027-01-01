# gd-maker

**A song goes in, a playable Geometry Dash level comes out.**

🌐 **Live Interactive Showcase (Screenshots, Benchmarks & 240 Hz Physics Demo):** [https://gd-maker-ai.netlify.app](https://gd-maker-ai.netlify.app)

`gd-maker` is an experimental Python + C++ research platform for **music-driven, simulator-verified Geometry Dash level generation**. It combines:
- a **lossless Geometry Dash level IR & `.gdlvl` exporter** verified in GD `2.2091`,
- a **240 Hz C++ physics simulator & human-playability validator** (checking 4-tick tap windows, hold-only traps, and timing margins — not just naive `beatable: bool`),
- **multiple generation tracks** (curated copy-mode baseline, procedural/Flow composers, whole-block beat builders, and a **pure-NumPy structural Transformer** trained on 8,554 audited rated Cube sections), and
- a **documented blueprint** for scaling the structural AI model with beat conditioning, GPU fine-tuning (custom Transformer or LoRA/Unsloth), and simulator-rewarded DPO/GRPO.

> **Project Status (December 2026 — Open-Source Release):**
> Active research checkpoint frozen at **`TASK-017`**. The end-to-end toolchain, 240 Hz simulator, `cube_struct` structural representation (`97.2%` held-out route fidelity), and CPU-trained proof-of-concept Transformer (`lm_100`, 780k params) are built, tested (**418 passing non-slow unit tests**), and documented for contributors to pick up and scale on GPU.

---

## 🧭 Navigation — Start Here

| If you want to… | Go to |
|---|---|
| **Browse the interactive project showcase website** (generated level screenshots, charts, 240 Hz physics demo) | [gd-maker-ai.netlify.app](https://gd-maker-ai.netlify.app) · [docs/index.html](docs/index.html) |
| **Understand the big picture & next-gen AI roadmap** (GPU scale-up + beat sync + DPO/GRPO) | [docs/OPEN_SOURCE_ROADMAP.md](docs/OPEN_SOURCE_ROADMAP.md) |
| **Contribute code, notebooks, or experiments** (good first tasks, guardrails, repo layout) | [CONTRIBUTING.md](CONTRIBUTING.md) |
| **See the module architecture & data contracts** | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| **Read the full experimental log** (what worked, what failed, and exact numbers from `TASK-001`–`TASK-017`) | [docs/LEARNED_DESIGN_PLAN.md](docs/LEARNED_DESIGN_PLAN.md) |
| **Check milestone history & current pause state** | [docs/ROADMAP.md](docs/ROADMAP.md) |
| **See dataset statistics, filtering, and rebuild commands** | [docs/DATASET.md](docs/DATASET.md) |
| **Read in-game playtest verdicts** (GD `2.2091`) | [playtests/](playtests/) |
| **Inspect CLI commands & Windows/local environment notes** | [CLAUDE.md](CLAUDE.md) |
| **Review third-party attributions & data/copyright rules** | [THIRD_PARTY.md](THIRD_PARTY.md) |

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    subgraph Input["1. Audio & Analysis"]
        A["Audio file (.mp3 / .wav)"] --> S["sonora analyse_file.py<br/>(beats, onsets, sections, loudness)"]
        S --> MA["gdmaker.music<br/>MusicTimeline"]
        MA --> P["gdmaker.plan<br/>GameplayPlan (modes, intensity, beats)"]
    end

    subgraph Generators["2. Level Generators (4 Tracks)"]
        P --> G1["Copy Mode (Fallback)<br/>gdmaker/generate/copy.py<br/>Tag: copy-c1"]
        P --> G2["Procedural / Flow<br/>gdmaker/generate/design/<br/>& trajectory/"]
        P --> G3["Beat-Anchored Whole-Block<br/>gdmaker/learned/whole_block_v3.py"]
        P --> G4["Structural AI Model (Frontier)<br/>cube_struct.py + cube_struct_lm.py<br/>+ best-of-N sampler"]
    end

    subgraph Verify["3. Physics & Human-Playability Gate"]
        G1 & G2 & G3 & G4 --> IR["gdmaker.ir<br/>LevelIR + allow-list"]
        IR --> SIM["240 Hz C++ Simulator<br/>gdmaker.sim (simcore)"]
        SIM --> VAL["gdmaker.validate + playability<br/>4-tick tap windows (>= 70 ms),<br/>0 hold-only traps, beat sync"]
        VAL -. "reject / resample / repair" .-> Generators
    end

    subgraph Output["4. Export"]
        VAL --> EXP["gdmaker.export.gdlvl<br/>.gdlvl + preview PNG + report.json"]
        EXP --> GD["Import manually into<br/>Geometry Dash 2.2091"]
    end
```

---

## 🔬 Evolution of Approaches (Read This Before Building!)

One of the most valuable parts of this repo is **what we already tested and ruled out** on 45,647 rated Geometry Dash levels. Contributors can skip months of dead ends by starting from where the experiments landed:

```mermaid
flowchart TD
    R["Run R: Raw per-object coordinate LM<br/>❌ 11.5% playable — fails to learn jump physics"]
    C["Copy Mode (tag: copy-c1)<br/>✅ Simulator-passing fallback, pastes rated sections<br/>⚠️ Not original generation"]
    F["Trajectory / Design / Flow<br/>✅ Clean beat-aligned procedural layouts<br/>⚠️ Repetitive shapes, handcrafted rules"]
    S7["s7 Two-Stage Path + 2D Pixel Grid (0.67 GPU-h)<br/>❌ Draws floating lumps & 17 ms hold-only traps"]
    WB["whole_block_v3 (Beat-Anchored Builder)<br/>✅ 97.1% beat sync, 0 hold-only, fun in-game<br/>⚠️ Only a few repeating obstacle patterns"]
    CS["cube_struct.py (TASK-015) + cube_struct_lm.py (TASK-016/017)<br/>✅ 97.2% held-out route fidelity; 780k CPU Transformer<br/>invents original stepping-stones/pads/orbs (0 code obstacles)<br/>⚠️ Too small (780k), sparse (69% bare ground), no beat input yet"]
    NEXT["NEXT FRONTIER (Open-Source Roadmap)<br/>🚀 Beat-conditioned cube_struct tokens<br/>+ GPU Scale-Up (15M-25M Transformer or Qwen LoRA)<br/>+ 240 Hz Simulator-Rewarded DPO / GRPO"]

    R --> C
    C --> F
    F --> S7
    S7 --> WB
    WB --> CS
    CS --> NEXT
```

### Current Generator Tracks at a Glance

| Track | Key Modules | Status | Measured Reality |
|---|---|---|---|
| **Structural AI (Current Frontier)** | `gdmaker/learned/cube_struct.py`, `cube_struct_lm.py`, `scripts/cube_struct_lm_preview.py` | **Proof-of-concept complete (`TASK-015`–`017`)** | Representation keeps **97.2%** same-route survival & **99.97%** hazard F1 on 457 unseen sections. Tiny **780k-param CPU Transformer** beats n-gram on **96.9%** of held-out sections (`ppl 3.93` vs `6.50`), low copying (`0.10` Jaccard), and produced a playable 33.2 s Pixelland preview with **0 code-invented obstacles** (`16` taps, `0` hold-only, tightest `79.2 ms`). Needs GPU scale-up, beat conditioning, and RL/DPO to cure sparseness (`69%` bare ground) and add music sync. |
| **Beat-Anchored Whole-Block (`wb_v3`)** | `gdmaker/learned/whole_block_v3.py`, `scripts/wb_v3_report.py` | **Playtested baseline (`TASK-014`)** | **97.1%** beat sync (`100%` half-beat), `0` hold-only, completed cleanly in GD 2.2091 ("solid & synced, but too simple/repetitive"). |
| **Copy Mode (`copy-c1`)** | `gdmaker/generate/copy.py`, `configs/generate_copy_c1.json` | **Frozen fallback** | Pastes real rated sections aligned to beats (Cube, Ship, Ball, UFO, Wave, Robot). Never upload outputs to GD servers. |
| **Procedural / Flow** | `gdmaker/generate/design/`, `gdmaker/generate/trajectory/` | **Benchmark** | Rule-based beat-guided Cube + Ship layouts (`scripts/generate_level.py --flow`). |
| **`s7` Path + Pixel Grid** | `gdmaker/learned/pathgrid.py`, `infer_v2.py`, `song_v2.py` | **Archived research** | Proved pixel-grid generation produces ragged terrain lumps (`2–16%` standable surface runs vs `79–84%` in designed levels). Kept for reproducibility and diagnostics (`scripts/s7_tap_windows.py`). |

---

## 💡 Five Hard-Won Lessons for Contributors

1. **Don't predict raw object coordinates (`B 0 0 | S 1 0`) or 2D pixel grids.** Both fail structurally (`Run R` hit `11.5%` playable; `s7` drew ragged lumps). Predicting **structural primitives** (platforms, pillars, ceilings, spike beds, orbs, pads via `cube_struct.py`) gives `97.2%` exact replay fidelity in compact token streams.
2. **Naive `beatable: bool` BFS gets reward-hacked immediately.** A plain BFS search happily approves 17 ms frame-perfect jumps, hold-only cheese, and empty flat floors. Always gate on **4-tick normal tap windows (`≥ 17` ticks / `70.8 ms`)**, zero hold-only traps, structure interaction, and tap density (`scripts/s7_tap_windows.py`, `gdmaker/playability.py`).
3. **Blindly snapping to a 30-unit grid breaks ~25% of real rated levels.** Use `g30_fine1` (30u grid + explicit fine offsets when `> 1` unit, `docs/LEARNED_DESIGN_PLAN.md §21.3`), which improves survival from `73–80%` to `97.2%` held-out at only `+5%` token cost.
4. **Level star-rating ≠ section difficulty.** Easy, Normal, and Hard levels all have nearly identical per-section median press rates (`1.04–1.05` presses/s). Condition models on **measured local difficulty** (and target beat/tap offsets), not just level band labels.
5. **Windows Smart App Control blocks unsigned local PyTorch DLLs.** That is why inference in `gdmaker/learned/cube_struct_lm.py` and `infer_v2.py` is written in **pure NumPy** (while GPU training runs on Kaggle/Colab/Linux).

---

## 🗂️ Repository Map

```text
gd-maker/
├── gdmaker/
│   ├── ir/                   # LevelIR dataclasses, codec, allow-list, invariant checks
│   ├── export/               # Native GD 2.2091 .gdlvl writer/reader
│   ├── sim.py                # Bridge to 240 Hz C++ simulator (simcore)
│   ├── playability.py        # Comfortable paths & human timing-window analysis
│   ├── validate.py           # Full playability + structural band validator
│   ├── metrics.py            # Gameplay metrics (hazard runs, densities, segments)
│   ├── sync.py               # Required-tap vs musical-beat alignment checks
│   ├── music/ & plan.py      # Audio timeline adapter (sonora) & section planner
│   ├── render.py & look.py   # Debug strip renderer & in-game sprite renderer
│   ├── data/                 # Dataset filtering, section extraction, chunking
│   ├── generate/
│   │   ├── copy.py           # Copy-mode fallback (tag: copy-c1)
│   │   ├── design/           # Procedural & Flow composers
│   │   └── trajectory/       # Trajectory-first builders
│   ├── learned/              # ⭐ ACTIVE FRONTIER
│   │   ├── cube_struct.py    # Frozen structural token language (97.2% fidelity)
│   │   ├── cube_struct_lm.py # Pure-NumPy causal Transformer + Kneser-Ney n-gram
│   │   ├── whole_block_v3.py # Beat-anchored whole-block Cube builder
│   │   └── pathgrid.py, ...  # Archived s7 two-stage grid pipeline
│   └── vendor/gdlevelgen/    # Vendored MIT codec & GD 2.2081 object tables
├── scripts/                  # CLI entrypoints, evaluation, audits, preview builders
├── kaggle/                   # GPU training scripts (PyTorch, Kaggle/Colab ready)
├── configs/                  # Allow-lists, playability bands, generator configs
├── tests/                    # 418+ fast unit tests (no dataset download required!)
├── docs/                     # Architecture, open-source roadmap, full research log
└── playtests/                # Real Geometry Dash 2.2091 human playtest logs
```

> Folders **git-ignored by design** (never committed): `data/` (raw/processed datasets), `runs/` (checkpoints/evals), `artifacts/` (generated `.gdlvl`/PNGs), `external/` (pinned third-party clones), and `.agent-workflow/`.

---

## ⚙️ Setup & Quickstart

### Prerequisites
- **Python 3.12** (Windows primary; pure-Python & NumPy tests also work on Linux/macOS)
- **C++ compiler** for the 240 Hz simulator core (`simcore`):
  - Windows: **Microsoft C++ Build Tools 2022** (built via `scripts/build_simcore.ps1` into `%LOCALAPPDATA%\gdmaker\simcore\`)
  - Linux/Colab: compile `external/gd-levelgen`'s `gdsim.cpp` with `g++ -O3 -shared -fPIC` (great contributor task — see [CONTRIBUTING.md](CONTRIBUTING.md))
- *(Optional, for full-song audio analysis)* Sister project `sonora` cloned at `../sonora`, or any `MusicTimeline`-compatible beat JSON
- *(Optional, for playtesting)* **Geometry Dash `2.2091`** (Steam)

### 1. Install & Build Simulator (Windows PowerShell)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install --no-deps -r requirements-lock.txt
.venv\Scripts\python.exe -m pip install --no-deps -e .
.venv\Scripts\python.exe scripts\fetch_external.py
powershell -ExecutionPolicy Bypass -File scripts\build_simcore.ps1
```

### 2. Run the Fast Test Suite (No Dataset Required)

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
.venv\Scripts\python.exe -m pytest -m "not slow" -q -p no:cacheprovider
```

All **418 non-slow tests** run locally without needing the 27 GB dataset or any GPU.

### 3. Generate a Level

**Flow (procedural Cube + Ship, no dataset needed):**
```powershell
.venv\Scripts\python.exe scripts\generate_level.py "C:\music\song.mp3" --flow --seconds 60 --name "First listen" --song-id 1600010
```

**Copy Mode (requires section dataset in `data/sections/s1/`):**
```powershell
.venv\Scripts\python.exe scripts\generate_level.py "C:\music\song.mp3" --config configs\generate_copy_c1.json --name "My Song c1" --song-id 1600010
```

**Structural AI Preview (`lm_100`, requires local checkpoint from `cube_struct_lm_eval.py`):**
```powershell
.venv\Scripts\python.exe scripts\cube_struct_lm_preview.py build
```

**Importing into Geometry Dash:**
1. Close Geometry Dash.
2. Link the song locally (preview first without `--yes`):
   ```powershell
   .venv\Scripts\python.exe scripts\install_song.py "C:\music\song.mp3" --id 1600010 --yes
   ```
3. Launch GD → **Create → My Levels → Import** → select the `.gdlvl` file in `artifacts/generated/`.

*(To rebuild the 45,647-level dataset from Hugging Face `yusp48/geometry-dash-levels`, see [docs/DATASET.md](docs/DATASET.md) and the `build-data` / `sections` commands in [CLAUDE.md](CLAUDE.md).)*

---

## 🚀 Next-Generation Open-Source Roadmap

We have a clear, concrete 4-step path to turn `lm_100` into a genuinely fun, music-synced, multi-mode AI level generator — documented in full in [docs/OPEN_SOURCE_ROADMAP.md](docs/OPEN_SOURCE_ROADMAP.md):

1. **Beat-Conditioned Structural Prompts (`<taps=...>`)** — Extract required-tap offsets from the 8,554 screened Cube sections using the 240 Hz simulator and prepend them to `cube_struct.py` headers so music sync is learned natively.
2. **GPU Scale-Up SFT (`1–2` GPU-hours)** — Train either a **15M–25M custom Transformer** or **`Qwen2.5-0.5B/1.5B` + LoRA (Unsloth)** on the beat-conditioned `cube_struct` corpus.
3. **240 Hz Simulator-Rewarded DPO / GRPO** — Pair winning vs. failing generations using our **human-playability rubric** (4-tick taps `≥ 70.8 ms`, beat sync, structure usage, low bare ground, anti-copying) to push raw good-section yield from `19%` → `70%+`.
4. **Multi-Mode Expansion** — Reuse the same pipeline across Ship, Ball, UFO, Wave, Robot, and Spider sections already indexed in the dataset.

Want to help build any of those? Check [CONTRIBUTING.md](CONTRIBUTING.md)!

---

## 📜 Rules, Ethics & Licensing

- **Never upload copied/generated levels to Geometry Dash servers** (especially Copy Mode outputs, which assemble other creators' sections).
- **Never commit or redistribute** raw datasets (`data/`), decoded third-party levels, or copyrighted audio files.
- **Third-party code & attributions:** The vendored codec and object tables in `gdmaker/vendor/gdlevelgen/` come from [gd-levelgen](https://github.com/kholkink/gd-levelgen) (MIT). Full attributions and non-commercial notes (e.g., sonora's Essentia models under CC BY-NC-SA 4.0) are listed in [THIRD_PARTY.md](THIRD_PARTY.md).
- **Project License:** Licensed under the [MIT License](LICENSE). Nothing in this license grants rights in third-party datasets, creator levels, song audio, or RobTop Games' Geometry Dash assets.

Geometry Dash belongs to RobTop Games. This project is independent and not affiliated with or endorsed by RobTop Games.
