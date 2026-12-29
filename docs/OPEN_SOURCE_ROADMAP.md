# Open-Source Roadmap — Next-Generation Structural AI Level Generator

**Status:** Blueprint ready for contributors (December 2026, following `TASK-017`).

This document captures the technical architecture, empirical lessons, and step-by-step roadmap for taking `gd-maker` from its **780k-parameter CPU proof-of-concept (`lm_100`)** to a **creative, music-synced, multi-mode AI Geometry Dash level generator**.

---

## 1. Where We Stand Today (`TASK-015` – `TASK-017`)

Before spending any GPU hours on a new architecture, we built and validated every core foundation:

| Component | Verified Result | File(s) |
|---|---|---|
| **Audited Cube Dataset** | `8,554` screened Easy/Normal/Hard Cube sections from `45,647` rated levels; creator-disjoint splits; `164` cross-split near-duplicates quarantined | `scripts/cube_struct_audit.py` |
| **Structural Token Language (`g30_fine1`)** | **`97.2%`** same-route survival (`444/457` unseen standard val), **`98.9%`** 4-tick tap retention, **`99.6%`** solid IoU, **`99.97%`** 1:1 hazard F1, `792/792` pads, `348/348` orbs | `gdmaker/learned/cube_struct.py` |
| **Pure-NumPy Causal Transformer (`lm_100`)** | `780,728` params trained on CPU (~39 min); held-out NLL **`1.369`** (`ppl 3.93`) vs Kneser-Ney n-gram `1.872` (`ppl 6.50`), beating n-gram on **`96.9%`** of unseen sections with no plateau; median 8-word Jaccard **`0.10`** (vs human unseen `0.08`) | `gdmaker/learned/cube_struct_lm.py` |
| **Playable End-to-End Preview (`TASK-017`)** | 33.2 s Pixelland Cube level (`5/5` sections from `lm_100`, `0` code-invented obstacles, `0` unverified IDs, `16` required taps, `0` hold-only, tightest `79.2 ms`, median `145.8 ms`, `passes_playtest_checks: true`) | `scripts/cube_struct_lm_preview.py` |
| **240 Hz C++ Physics & Human-Playability Gate** | Calibrated to GD `2.2091`; checks 4-tick tap windows (`>= 17` ticks / `70.8 ms`), hold-only traps, and route fidelity | `gdmaker/sim.py`, `gdmaker/playability.py`, `scripts/s7_tap_windows.py` |

### Why `lm_100` Alone Is Not Finished Yet
Inspecting the `TASK-017` preview (`pixelland_lm100_30s`) revealed three clear bottlenecks — and **none of them require abandoning `cube_struct.py`**:
1. **Model is tiny & undertrained:** `780k` params on CPU hits only **`19.4%`** (`7/36`) raw good-section yield and leaves **`69%` bare ground** (with a `7.2 s` quiet gap).
2. **No audio / beat conditioning:** `lm_100` only saw `(band, local_difficulty)` — so required taps land on beats at **chance level (`12%` vs `14%` chance)**.
3. **Supervised imitation ≠ playability optimization:** SFT alone produces sections where the player runs *under* floating blocks (`7/25` solid structures actually stood on) or dies within 2 blocks of spawn (`23/30` early failures in `TASK-016`).

---

## 2. Why This Architecture Beats Naive "LLM on Raw GD Strings"

A common clean-slate ML proposal is to fine-tune a small LLM (e.g. `Qwen2.5-Coder`) on raw compact object strings (`B 0 0 | S 1 0 | O 2 1 | P 3 0`), snap coordinates to a 30-unit grid, and filter with a Python BFS `beatable: bool` simulator.

Our experiments already tested every single piece of that idea and showed why **combining our existing `gd-maker` core with GPU scale-up + DPO/GRPO** is vastly stronger:

| Design Choice | Naive Clean-Slate Approach | `gd-maker` Proven Upgrade |
|---|---|---|
| **Token Representation** | Raw per-object stream (`B 0 0 \| S 1 0`) — failed as **Run R** (`11.5%` playable); burns context drawing individual bricks | **`cube_struct.py` (`g30_fine1`)** — whole platforms, pillars, ceilings, spike beds, orbs, pads (`97.2%` held-out route fidelity) |
| **Grid Snapping** | Blind 30-unit grid snap — breaks **20–27%** of real rated sections (`LEARNED_DESIGN_PLAN §21.3`) | **30u grid + explicit fine offsets when `> 1u`** (`+5%` tokens, `97.2%` survival) |
| **Playability Verifier** | Plain BFS `beatable: bool` — immediately reward-hacked into `17 ms` frame-perfect / hold-only cheese (`s7` failure) | **240 Hz C++ `simcore` + 4-tick tap windows (`>= 70.8 ms`) + structure-usage rubric** |
| **Music Sync** | Deferred as a late "optional add-on" | **Baked into the prompt header (`<taps=...>`) before GPU SFT** |
| **Optimization** | SFT only (`19%` raw good yield) | **SFT + Simulator-Rewarded Iterative DPO / GRPO** |

---

## 3. Target Next-Gen Pipeline

```mermaid
flowchart TB
    subgraph S1["Step 1: Beat-Conditioned Structural Corpus (0 GPU)"]
        D["8,554 Screened Cube Sections<br/>(creator-disjoint, deduped)"] --> SIM1["240 Hz C++ Simulator<br/>Extract exact required-tap offsets"]
        SIM1 --> TOK["Prepend &lt;diff&gt; &lt;speed&gt; &lt;taps=x1,x2,...&gt;<br/>to cube_struct.py tokens"]
        TOK --> CLEAN["Verify top ~15 object IDs in GD<br/>(unlocks richer sections like ID 39)"]
    end

    subgraph S2["Step 2: GPU Scale-Up SFT (1-2 GPU-h on T4/Colab)"]
        CLEAN --> M["Choose Backbone:<br/>Path A: 15M-25M Custom Transformer<br/>Path B: Qwen2.5-0.5B/1.5B + Unsloth LoRA"]
        M --> SFT["Supervised Fine-Tuning<br/>(difficulty-balanced Easy/Normal/Hard)"]
    end

    subgraph S3["Step 3: Simulator-Rewarded DPO / GRPO (1-2 GPU-h)"]
        SFT --> GEN["Sample ~20k candidates across<br/>difficulties & target &lt;taps=...&gt; rhythms"]
        GEN --> RUBRIC["240 Hz C++ Human-Quality Rubric:<br/>+ 4-tick taps >= 70.8 ms, 0 hold-only<br/>+ taps match &lt;taps=...&gt; beats<br/>+ player uses drawn structures<br/>+ low bare-ground dead zones<br/>- high Jaccard copy overlap"]
        RUBRIC --> PAIRS["Build (Winner, Loser) Pairs<br/>per prompt"]
        PAIRS --> RL["Iterative Offline DPO<br/>(or Online GRPO once Linux simcore built)"]
        RL -. "repeat 1-2 rounds" .-> GEN
    end

    subgraph S4["Step 4: Playtest Gate -> Multi-Mode Expansion"]
        RL --> GATE{"Human Playtest in GD 2.2091<br/>Pixelland + 1 Unseen Song"}
        GATE -->|Pass| MULTI["Extend to Ship, Ball, UFO,<br/>Wave, Robot, Spider + 0.5x-4x Speeds"]
    end
```

---

## 4. Detailed Step-by-Step Specification

### Step 1 — Beat-Conditioned Prompts & Object Hygiene (Local CPU, 0 GPU)
1. **Extract ground-truth tap positions:** For every training/validation section in the audited `cube_struct` split, record the block offsets of its required taps (`taps = [4, 9, 13, 18, ...]`) using the 240 Hz simulator.
2. **Prepend `<taps=...>` to the section header:**
   ```text
   <diff=normal> <speed=1x> <entry_y=0> <len=50> <taps=4,9,13,18,24,29>
   [cube_struct.py structural phrases...]
   ```
   - At **training time**, real rated sections teach the model how to construct platforms, spike beds, orbs, and pads that force jumps at those exact offsets.
   - At **generation time**, the song's beat / half-beat timestamps (from `gdmaker.music`) are converted to block offsets and passed directly as `<taps=...>`.
3. **Fix spawn safety in context:** Include the exact entry-floor support (`-30u` to `0u`) in the prompt so the model stops placing walls or spikes on top of the spawn spot (`LEARNED_DESIGN_PLAN §22.2`).
4. **Unlock verified structural objects:** Game-test the top ~15 most frequent object IDs (starting with ID `39`) in GD `2.2091` or cleanly map/filter unverified IDs out of training targets so the best-of-N selector stops discarding its richest candidates.

### Step 2 — GPU Scale-Up SFT (`~1–2` GPU-hours)
Two viable backbones — pick one based on deployment priority:

| Criterion | Path A: Custom 15M–25M Transformer *(Recommended)* | Path B: `Qwen2.5-0.5B` or `1.5B` + LoRA (Unsloth) |
|---|---|---|
| **Tokenizer** | Exact 1-to-1 `cube_struct.py` structural vocabulary (~900 tokens) | Pretrained BPE (works on compact text, splits numbers into sub-tokens) |
| **Training** | Fast PyTorch training on free Kaggle T4 / Colab (`~1` GPU-h) | Standard Unsloth LoRA notebook on Colab / Kaggle (`~1–2` GPU-h) |
| **Local Windows Inference** | Exports cleanly to compact NumPy / C++ / ONNX (Smart App Control safe) | Needs GGUF export (`llama.cpp` / Ollama) or cloud inference |
| **Best for** | Cleanest native fit inside `gd-maker` | Contributors wanting standard Hugging Face / Unsloth / TRL workflows |

**Step 2 Exit Bars (must clear before RL):**
- Held-out perplexity drops decisively below `lm_100` (`3.93`)
- Raw unfiltered good-section rate rises from `19.4%` → **`≥ 45%`**
- Tap-to-`<taps=...>` beat alignment rises from `12%` (chance) → **`≥ 60%`**
- Median 8-word Jaccard vs training set stays **`< 0.15`**

### Step 3 — 240 Hz Simulator-Rewarded DPO / GRPO (`~1–2` GPU-hours)
Start with **Offline Iterative DPO** (far easier to debug than online RL, requires zero live C++ bindings inside the GPU loop initially, and captures most of the gain):
1. Generate `20,000+` candidate sections from the Step 2 SFT checkpoint across Easy/Normal/Hard and realistic song beat patterns.
2. Score every candidate with the 240 Hz C++ simulator using a composite **Human-Playability Reward**:
   - **Hard validity gate:** Parses cleanly, exits in Cube mode on a clean landing, `0` hold-only presses, `0` required taps `< 17` ticks (`70.8 ms`).
   - **Beat-sync score:** F1 / recall of required taps landing within `±35 ms` of the requested `<taps=...>`.
   - **Structure-utilization score:** Fraction of drawn solid structures the player actually lands on or jumps around (eliminates decorative floating blocks ignored by the route).
   - **Pacing / density score:** Penalizes long empty bare-ground stretches (`> 3.5 s` without action).
   - **Anti-copy penalty:** Rejects/penalizes high 8-word Jaccard overlap (`> 0.25`) or long verbatim token runs against any training section.
3. Construct `(winner, loser)` pairs per prompt and run 1–2 rounds of DPO (or move to online GRPO once `scripts/build_simcore.sh` compiles `simcore` natively on Linux GPUs).

**Step 3 Exit Bars (Human Playtest Gate):**
- Raw unfiltered good-section rate **`≥ 70%`**
- Beat alignment **`≥ 80%`** within `±35 ms`
- Export two continuous 30–60 s `.gdlvl` tracks (**Pixelland** + **1 unseen song**) and verify in Geometry Dash `2.2091` that they feel varied, readable, fair, and synced.

### Step 4 — Multi-Mode & Full-Song Scaling *(Only After Step 3 Passes Playtesting)*
The section dataset (`data/sections/s1/`) already contains hundreds of thousands of non-Cube sections (`131k` Ship, `91k` Ball, `88k` UFO, `45k` Robot, `34k` Spider, `30k` Wave, plus speed portals in `88%` of levels). Once Cube clears the human playtest gate:
1. Extend `cube_struct.py` with mode-specific structural primitives (e.g. Ship corridors/gates/pillars, Wave slopes/tunnels, Ball/Spider ceiling-floor flips).
2. Add speed-portal & mode-transition conditioning from `gdmaker.plan`.
3. Wire the trained model into `scripts/generate_level.py` alongside `copy-c1` and `flow`.
