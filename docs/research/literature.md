# Literature review (M0 research spike)

Date: 2026-11-22. Scope: prior work on audio-conditioned rhythm-game chart generation, level-generation ML, and generate-then-repair, read for what transfers to gd-maker (music in, original playable Geometry Dash level out, rule-based baseline first, small learned model later on free Kaggle/Colab compute).

Labelling: `[REPORTED <URL>, accessed 2026-11-22]` means the source says so and I read the text myself (arXiv abstract page, or the full PDF converted with `pdftotext`, or the GitHub README). `[ASSUMPTION]` is my hypothesis. Nothing here is `[VERIFIED]` in the CLAUDE.md sense, because I did not run any of this code.

## 0. Identifier check

| Item | Claimed | What arXiv actually shows | Verdict |
|---|---|---|---|
| 1703.06891 | Dance Dance Convolution, Donahue, Lipton, McAuley | Same title and authors (ICML 2017; v3 revised 21 Jun 2017) | OK |
| 2311.13687 | "tempo-informed Transformer chart generation" | Title is **"Beat-Aligned Spectrogram-to-Sequence Generation of Rhythm-Game Charts"**, Jayeon Yi, Sungho Lee, Kyogu Lee, ISMIR 2023 late-breaking demo. The abstract does say "tempo-informed preprocessing", so the description is a fair paraphrase, but the title differs from what was supplied. | OK, title corrected |
| 2607.09095 | Zhang, Hsueh, Ikeda 2026, "Event-Based Token Sequences for Audio-Conditioned Music-Game Level Modeling" | Same title and authors (Ke Zhang, Chu-Hsuan Hsueh, Kokolo Ikeda), arXiv submitted 10 Jul 2026, ICMR '26 (Amsterdam). The ID is in the future relative to my own training knowledge, but the arXiv page and PDF resolve and match. | OK |
| 2302.05981 | MarioGPT | "MarioGPT: Open-Ended Text2Level Generation through Large Language Models", Sudhakaran et al., NeurIPS 2023 | OK |
| 1702.00539 | PCGML survey, Summerville et al. | "Procedural Content Generation via Machine Learning (PCGML)", Summerville, Snodgrass, Guzdial, Holmgard, Hoover, Isaksen, Nealen, Togelius (v3 7 May 2018; IEEE Trans. Games 2018 per the 2607.09095 reference list) | OK |
| 2010.06627 | MILP level repair | "Video Game Level Repair via Mixed Integer Linear Programming", Zhang, Fontaine, Hoover, Togelius, Dilkina, Nikolaidis (PDF copyright line says AAAI 2020; I did not confirm the venue further) | OK. Note: its games are **Zelda and Pac-Man, not Mario**. |
| Mapperatorinator | OliBomby, GitHub | https://github.com/OliBomby/Mapperatorinator resolves; MIT licence | OK |
| Extra: 2202.12823 | GenéLive! (found via citations) | "GenéLive! Generating Rhythm Actions in Love Live!", Takada et al., AAAI-23 | OK. Note: the two papers that cite it list different page numbers (5266-5275 vs 14477-14484) and 2311.13687 lists a different author set; I did not resolve that, use the arXiv ID. |

`[REPORTED https://arxiv.org/abs/1703.06891 ; https://arxiv.org/abs/2311.13687 ; https://arxiv.org/abs/2607.09095 ; https://arxiv.org/abs/2302.05981 ; https://arxiv.org/abs/1702.00539 ; https://arxiv.org/abs/2010.06627 ; https://arxiv.org/abs/2202.12823, accessed 2026-11-22]`

---

## 1. Dance Dance Convolution (DDC), arXiv 1703.06891

**Problem.** Given raw audio, generate a Dance Dance Revolution step chart, conditioned on a requested difficulty. `[REPORTED https://arxiv.org/abs/1703.06891, accessed 2026-11-22]`

**Decomposition (the key idea).** Two subtasks: *step placement* (when to put a step; close to onset detection) and *step selection* (which arrow combination). The authors motivate the split by sparsity: a measure has up to 192 grid positions but about 6 steps on average, which makes one end-to-end sequence model over mostly empty frames hard. `[REPORTED https://arxiv.org/pdf/1703.06891, accessed 2026-11-22]`

**Step placement.** Mono audio, multi-scale STFT (23, 46, 93 ms windows, 10 ms stride), 80 Mel bands, log-scaled, giving a 15x80x3 patch (150 ms context). A CNN, and a better C-LSTM (conv encoder, then 2-layer 200-unit LSTM), output one sigmoid per frame. Difficulty is a one-hot appended to the features. Inference: probabilities at 10 ms frames, Hamming smoothing, peak picking with a per-difficulty threshold, tolerance +/-20 ms for scoring. `[REPORTED https://arxiv.org/pdf/1703.06891, accessed 2026-11-22]`

**Step selection.** Conditional LSTM (2 layers x 128) over the sequence of steps, using a bag-of-arrows encoding (on/off/hold/release per arrow). Extra conditioning that helped: time since previous step, beats since previous step, and beat phase (fraction of a beat). It beat n-gram (KN5) and fixed-window MLP baselines on perplexity and accuracy. Feeding audio features into the selector overfit quickly and never matched the LSTM without audio. `[REPORTED https://arxiv.org/pdf/1703.06891, accessed 2026-11-22]`

**Data and compute.** Two small datasets released by the authors: Fraxtil (90 songs, 5 difficulties each) and ITG (133 songs), about 35 hours of annotation and 350k steps in total; 4x augmentation by mirroring. Songs of one chart set are kept in one split. Compute is small by modern standards (CNN/LSTM, GPU-hours scale; the authors thank XSEDE for compute). `[REPORTED https://arxiv.org/pdf/1703.06891, accessed 2026-11-22]`

**Evaluation.** Placement: per-chart F-score, micro F-score, AUC-PR. Selection: perplexity and next-step accuracy. The paper reports a better F-score on harder charts (Fraxtil C-LSTM 0.844 on the hardest vs 0.389 on the easiest), attributed to class imbalance at low difficulty. No playability metric is needed because every arrow combination is legal; there is no human study in the text I read. `[REPORTED https://arxiv.org/pdf/1703.06891, accessed 2026-11-22]`

**What transfers to gd-maker.**
- The onset-then-choice split is the right default when the second stage has strong structure (here: GD object type, y/lane, vehicle mode). Our music analysis already supplies stage one (beats, events), so we do not need to learn onset detection from audio at all. `[ASSUMPTION]`
- Beat-relative features (beats since last event, beat phase) were the most useful conditioning for the selector; use them as inputs to any GD pattern model. `[REPORTED https://arxiv.org/pdf/1703.06891, accessed 2026-11-22]`
- Difficulty as an explicit conditioning input works, but low-difficulty (sparse) charts are the hardest case for the placement model. Expect the same for "easy" GD levels. `[REPORTED https://arxiv.org/pdf/1703.06891, accessed 2026-11-22]`
- Audio fed into the selector overfit on ~100 songs: with small data, keep audio out of stage two and pass only derived symbols (section label, energy bucket). `[ASSUMPTION, extrapolated from the DDC finding above]`

---

## 2. Beat-Aligned Spectrogram-to-Sequence Generation of Rhythm-Game Charts, arXiv 2311.13687

**Problem.** Chart generation recast as conditional sequence generation (not per-frame binary classification), on osu!mania 4-key. The authors argue frame classification suffers from class imbalance caused by temporal sparsity. `[REPORTED https://arxiv.org/pdf/2311.13687, accessed 2026-11-22]`

**Representation.** Each chart event is two tokens: a *time token* 0-95 (position within the 2-beat window, i.e. 1/48 beat resolution) and an *action token* (80 acceptable player actions); a separator token and EOS. Audio is mono log-Mel (80 bins, FFT/window 512) with hop = **1/48 of a beat**, so a 400-beat song is a 19200x80 matrix regardless of tempo. Training samples are four beats long and aligned to beat boundaries. `[REPORTED https://arxiv.org/pdf/2311.13687, accessed 2026-11-22]`

**Model.** Encoder-decoder Transformer, 3 layers, width 256 ("larger models did not yield any increase in performance"). Encoder sees four beats of spectrogram; decoder sees the last 7 tokens from the previous two beats plus a 48-d difficulty embedding, and generates tokens for the next two beats, then slides. `[REPORTED https://arxiv.org/pdf/2311.13687, accessed 2026-11-22]`

**Data and compute.** osu!mania 4K: 14,648 charts / 3,166 songs collected; after filtering (4K only, no off-beat tempo changes, no parts above 25 events/beat) 6,781 charts / 2,004 songs; train set 5,494 charts (219 h), 2.24M four-beat samples. Fraxtil and ITG from DDC used for benchmarking. Training: 10 epochs, Adam lr 2e-4, batch 32, label smoothing 0.02; finetuning 4 epochs at lr 2e-5. Small enough that GPU-hours, not GPU-weeks, are plausible `[ASSUMPTION: paper does not state hardware]`. `[REPORTED https://arxiv.org/pdf/2311.13687, accessed 2026-11-22]`

**Evaluation.** Micro-F1 on event times (30 ms tolerance for unaligned model). osu!mania: 84.6 vs 83.9 (C-LSTM from DDC). Fraxtil: 70.5 (ours from scratch) vs 75.6 baseline, 78.9 with osu!mania pretraining; ITG 68.7 vs 72.1 baseline, 74.3 pretrained. So the Transformer loses on small data and wins with pretraining on a large set. `[REPORTED https://arxiv.org/pdf/2311.13687, accessed 2026-11-22]`

**Beat-alignment ablation.** Unaligned training samples gave drifting, time-shifted outputs; on osu!mania per-subdivision F1 aligned vs unaligned: 8th notes 87.9 vs 70.0, 16th 64.0 vs 47.6, 12th (triplet) 59.2 vs 9.2. The authors conclude beat alignment is "vital". `[REPORTED https://arxiv.org/pdf/2311.13687, accessed 2026-11-22]`

**Limitations stated.** Fails catastrophically on low-difficulty Fraxtil/ITG charts (rare in osu!mania training data). No playability or human evaluation. This is a 2-page late-breaking abstract, so evidence is thin. `[REPORTED https://arxiv.org/pdf/2311.13687, accessed 2026-11-22]`

**What transfers to gd-maker.**
- Quantising time as a position within the beat (here 1/48) and making everything beat-aligned is a strong, cheap trick. Sonora gives beats, so we can express GD x as (beat index, sub-beat tick) and convert to x at export through speed and BPM. `[ASSUMPTION: needs the GD x-per-second table for each speed portal; not looked up here]`
- Small models (3 layers, d=256) are enough for event tokens; model size is not the bottleneck, data coverage across difficulty is. Matches our Kaggle/Colab constraint. `[REPORTED https://arxiv.org/pdf/2311.13687, accessed 2026-11-22]`
- Pretraining on a large related corpus (osu!mania) helped small ones; for us this suggests pretraining a pattern model on all GD levels' object streams, then finetuning on the cleaner subset. `[ASSUMPTION]`
- Watch for the same failure on easy levels: our filter and sampling must keep sparse levels represented. `[REPORTED https://arxiv.org/pdf/2311.13687, accessed 2026-11-22]`

---

## 3. Mapperatorinator (OliBomby, GitHub)

Source read: README at https://github.com/OliBomby/Mapperatorinator (a code repo, not a peer-reviewed paper; claims below are the author's). `[REPORTED https://github.com/OliBomby/Mapperatorinator, accessed 2026-11-22]`

**Problem.** Generate osu! beatmaps for all four game modes from audio spectrograms, plus MaiMod, a tool that flags likely problems in existing maps. Builds on osuT5 and osu-diffusion. MIT licence. `[REPORTED https://github.com/OliBomby/Mapperatorinator, accessed 2026-11-22]`

**Representation.** Beatmaps converted to an intermediate *event* representation (hit objects, hitsounds, slider velocity, new combo, timing points, mania/taiko scroll speed). Time quantised to **10 ms absolute**; positions to a 32-pixel grid (V32 adds a ~2 px refinement token). Events are emitted only when objects occur. Absolute time, not beat-relative, because the tokens carry timing points separately. `[REPORTED https://github.com/OliBomby/Mapperatorinator, accessed 2026-11-22]`

**Model.** Modified Hugging Face Whisper (custom embeddings and loss, RoPE, variable-length Flash Attention); about 219M parameters; mel frames in, softmax over an event vocabulary out. An optional diffusion model refines coordinates (last 10% of the noise schedule). `[REPORTED https://github.com/OliBomby/Mapperatorinator, accessed 2026-11-22]`

**Conditioning.** Metadata tokens placed before the start token: gamemode, difficulty, mapper ID, year, circle size, slider velocity, style descriptors. Randomly replaced by an "unknown" token in training, so any subset can be supplied at inference. Classifier-free guidance (`cfg_scale`) strengthens mapper ID and descriptors; `negative_descriptors` steer away from styles (only when cfg_scale > 1). `[REPORTED https://github.com/OliBomby/Mapperatorinator, accessed 2026-11-22]`

**Windowed generation.** Context window 16.4 s; songs are generated in windows overlapping by **90%**, run sequentially; each later window pre-fills the decoder with earlier tokens, a logit processor blocks time tokens in the early part of the window, and tokens in the last 40% are treated as end-of-window. Each token sees at least 4 s of past and 3.3 s of upcoming audio. Random time offsets during training reduce drift. Timing points inferred by averaging 20 runs ("super timing"). `[REPORTED https://github.com/OliBomby/Mapperatorinator, accessed 2026-11-22]`

**Compute.** About 5,700 GPU-hours over 261 runs (4060 Ti and rented 4090s). LoRA finetuning supported. `[REPORTED https://github.com/OliBomby/Mapperatorinator, accessed 2026-11-22]`

**Evaluation / playability.** The README states a goal of "rankable" maps and describes post-processing (resnap time events to ticks, correct slider length, convert mania columns). It describes no in-game playability test and no quantitative benchmark. `[REPORTED https://github.com/OliBomby/Mapperatorinator, accessed 2026-11-22]`

**What transfers to gd-maker.**
- Overlapping-window generation with prefilled context and a blocked early/late region is a direct recipe for generating a whole level from a window-limited decoder. In our case, the validator can reject a window before its tokens become context for the next. `[ASSUMPTION]`
- Metadata dropout ("unknown" token) gives one model that works with partial controls (difficulty only, or difficulty + style). Cheap to copy, and it also covers cfg-style guidance. `[REPORTED https://github.com/OliBomby/Mapperatorinator, accessed 2026-11-22]`
- Deterministic post-processing (snap to grid, fix lengths) is a first, cheap repair layer. `[REPORTED https://github.com/OliBomby/Mapperatorinator, accessed 2026-11-22]`
- 219M parameters and ~5,700 GPU-hours is far outside our budget: treat as an upper bound on what *not* to attempt; use as a design reference, not a baseline to reproduce. `[ASSUMPTION: our budget is a few Kaggle/Colab sessions]`

---

## 4. Event-Based Token Sequences for Audio-Conditioned Music-Game Level Modeling, arXiv 2607.09095

Zhang, Hsueh, Ikeda, ICMR '26. Read in full (PDF text). `[REPORTED https://arxiv.org/pdf/2607.09095, accessed 2026-11-22]`

**Problem.** Generate a level segment from an audio excerpt plus metadata. Argues frame-based formulations (DDC and successors) make events implicit, so event-to-event timing, phrasing and long-range regularity are not modelled. Target game: maimai (touch rhythm game; data from the commercial game, not redistributed). `[REPORTED https://arxiv.org/pdf/2607.09095, accessed 2026-11-22]`

**Representation.** Token sequence alternating **beat-shift tokens** and **event tokens**. A beat-shift advances the cursor by 1/8 beat (N=8 units per beat); events are tap, hold start/end (paired by most-recent-unmatched rule), slide, double, break. Alternation is not enforced during training. Positional attributes (lanes) are deliberately excluded in this study. Segments are a fixed 80 beats; segmentation in beat space. Sequences average 120-260 tokens, 54% shift tokens, 1,024 max. `[REPORTED https://arxiv.org/pdf/2607.09095, accessed 2026-11-22]`

**Conditioning.** Metadata = BPM and skill rating (scalars via linear projections), difficulty tier (5-way embedding). Fused by concatenating one global metadata vector to every encoder frame (not as prefix tokens). Metadata dropout 0.2. Audio via a pretrained encoder (Whisper-base or MERT, about 50 Hz frames); no explicit beat-frame alignment, the decoder cross-attends. `[REPORTED https://arxiv.org/pdf/2607.09095, accessed 2026-11-22]`

**Model, data, compute.** 12-layer Transformer decoder, d=768, 8 heads; encoder fine-tuned jointly. 4,187 levels / 1,018 songs, split 70/15/15 **by song**; 21,595 / 2,808 / 2,669 excerpts. Adam, lr 4e-5, 800 warmup steps, max 4,096 target tokens per batch, 40-80 epochs. Hardware and wall-clock are not stated in the text I read. Beam search size 5 or greedy; hard stop when cumulative beat-shift exceeds the excerpt length. `[REPORTED https://arxiv.org/pdf/2607.09095, accessed 2026-11-22]`

**Evaluation.** Event-level F1 (multi-class, tolerance 1 beat as stated in the Table 2 caption) plus frame-level onset F1 as diagnostic. Average event F1: DDC-style 0.254, GenéLive!-style 0.298, theirs 0.527 (Whisper); per difficulty, theirs falls from 0.651 (Beginner) to 0.457 (Remaster). Ablations: no-audio 0.266; zero-metadata 0.498; MERT 0.502 vs Whisper 0.527. New **Audio Contribution Score**, ACS = (S_true - S_shuf) / (S_forced - S_shuf), comparing correct audio, shuffled audio, and teacher-forced; reported 0.58 (full) and 0.67 (zero-meta). Degeneracy diagnostics: extreme density (windows over 40 events per 8 beats) 2.1% and loop collapse (a 16-token pattern repeated 4x) 0.4% for the full model, vs 5.9% and 4.3% for the zero-audio model. `[REPORTED https://arxiv.org/pdf/2607.09095, accessed 2026-11-22]` Caveat: the baselines are the authors' re-adaptation of frame-level methods to a 6-way classification with peak picking, which they acknowledge is a mismatch; the headline gap is partly a task-formulation artefact. `[ASSUMPTION: my reading of their "mismatch" remark]`

**Failure modes (stated).** Phase drift after long beat-shifts (accumulating error in autoregressive decoding), limited diversity of event types at high difficulty, ergonomically impossible simultaneous actions at high BPM ("purely symbolic sequence modeling ... does not explicitly account for ... physical constraints"), weak anchoring to specific instruments. No playability evaluation; the authors list "perceptual and playability constraints" as future work. `[REPORTED https://arxiv.org/pdf/2607.09095, accessed 2026-11-22]`

**What transfers to gd-maker.**
- Event + beat-shift tokens in beat space is the closest published template for our token stream. Cursor advance of 1/8 beat is coarse for fast GD spam sections; choose the unit from data (eg 1/12 or 1/16 beat plus triplet support) `[ASSUMPTION]`.
- Their failure list is our validator's job: impossible simultaneous actions and phase drift are exactly what constrained decoding plus a physics check can reject. `[ASSUMPTION]`
- ACS (audio vs shuffled audio vs teacher-forced) and the two degeneracy rates are cheap to compute and should be pre-registered; shuffled-audio control is the clearest test that our model actually uses the music. `[REPORTED https://arxiv.org/pdf/2607.09095, accessed 2026-11-22]`
- Splitting by song and conditioning on BPM + skill rating + tier maps onto GD's difficulty faces/stars as a conditioning scheme. `[ASSUMPTION]`

---

## 5. MarioGPT, arXiv 2302.05981

**Problem.** Text-prompted generation of tile-based Super Mario Bros levels, plus open-ended diversity via novelty search. `[REPORTED https://arxiv.org/pdf/2302.05981, accessed 2026-11-22]`

**Representation.** Levels as strings of tile characters from the Video Game Level Corpus, split by column and flattened into one sequence, tokenised with GPT-2 BPE (each tile gets its own token). Only 37 path-annotated levels (SMB and Lost Levels), stitched into one long level; all enemy types collapsed into one token. Path information is in the data as extra tiles. Context window of 50 previous columns (700 tokens). `[REPORTED https://arxiv.org/pdf/2302.05981, accessed 2026-11-22]`

**Conditioning.** Text prompts such as "many pipes, some enemies, little blocks, high elevation", with quantile keywords (none/little/some/many) computed by counting tiles, encoded by frozen BART and fed through cross-attention. `[REPORTED https://arxiv.org/pdf/2302.05981, accessed 2026-11-22]`

**Model and compute.** Fine-tuned DistilGPT2, 96M parameters (86M + 10M cross-attention), 50,000 steps x 4 slices = 200,000 samples, one RTX 2080 Ti. `[REPORTED https://arxiv.org/pdf/2302.05981, accessed 2026-11-22]`

**Evaluation and results.**
- Tile prediction accuracy: MarioGPT 93% vs LSTM 46%, from-scratch 31%, adapter 21% (pretraining mattered). `[REPORTED https://arxiv.org/pdf/2302.05981, accessed 2026-11-22]`
- **Playability measured by an agent**: Baumgarten's A* agent completes 88.4% of 250 generated levels (5 runs each); the LSTM baseline about 31%. `[REPORTED https://arxiv.org/pdf/2302.05981, accessed 2026-11-22]`
- Path consistency: generated path vs agent path MAE 1.15 tiles in playable vs 4.56 in unplayable levels; the paths in training data came from a solver and ignore gravity, which explains unplayable cases. `[REPORTED https://arxiv.org/pdf/2302.05981, accessed 2026-11-22]`
- Controllability: prompted vs actual accuracy 81% (pipes), 68% (enemies), 92% (blocks), 76% (elevation); rare-class features (enemies) control worst. `[REPORTED https://arxiv.org/pdf/2302.05981, accessed 2026-11-22]`
- Novelty: temperature 1.0 reproduces near-exact training levels; they use temperature 2.4-2.7 to diversify; novelty search over predicted-path behaviour descriptors fills ~78% of path space after 300 archived levels. `[REPORTED https://arxiv.org/pdf/2302.05981, accessed 2026-11-22]`

**What transfers to gd-maker.**
- A path-aware representation: have the generator emit the intended player path (or per-beat vehicle/lane state) with the objects, then verify with the real simulator. Their solver-path vs real-agent mismatch shows why the check must use the game's physics, not a proxy. `[REPORTED https://arxiv.org/pdf/2302.05981, accessed 2026-11-22]`
- Summary-statistic prompts (counts of hazard types, density buckets) are a cheap controllability mechanism; we can derive them automatically from any level. Expect weak control for rare classes. `[REPORTED https://arxiv.org/pdf/2302.05981, accessed 2026-11-22]`
- The gd-levelgen "too-sparse" result is the memorisation/mode-collapse mirror image: check novelty against nearest training level and report it, rather than relying on sampling temperature alone. `[ASSUMPTION]`
- 96M params on a single consumer GPU is a realistic scale for us, and a pretrained backbone (not from scratch) did most of the work on a 37-level dataset. Caveat: GD object streams are not text, so a pretrained LM's benefit is uncertain. `[ASSUMPTION; test cheaply]`

---

## 6. PCGML survey, arXiv 1702.00539

Only the platformer and playability material was read in detail. `[REPORTED https://arxiv.org/pdf/1702.00539, accessed 2026-11-22]`

- **Playability is structural, not stylistic.** "most game content has strict structural constraints to ensure playability"; unlike text or music, games must be evaluated by interaction. `[REPORTED https://arxiv.org/pdf/1702.00539, accessed 2026-11-22]`
- **Representations.** Sequences, grids and graphs; platformer levels have been represented all three ways. Platformers (Super Mario Bros) are the most common PCGML target. `[REPORTED https://arxiv.org/pdf/1702.00539, accessed 2026-11-22]`
- **Playability tricks surveyed.** (i) Include a simulated player-path tile in the training strings so the LSTM learns passable vs impassable terrain (Summerville and Mateas); (ii) MCTS over learned n-gram probabilities with a designer objective, which allows "playability guarantees" and difficulty bias (Summerville et al.); (iii) constraints applied after generation or at each sampling step (Snodgrass and Ontanon); (iv) autoencoder window repair (Jain et al.) that replaces illegal windows by a nearby window seen in training. The survey states path-informed approaches bias generators toward playable levels but "do not ensure playability". `[REPORTED https://arxiv.org/pdf/1702.00539, accessed 2026-11-22]`
- **Evaluation.** No agreed standard for generator "goodness"; benchmarks exist for Mario generators (Horn et al.) and general metrics (Canossa and Smith). `[REPORTED https://arxiv.org/pdf/1702.00539, accessed 2026-11-22]`
- **Data.** Games are "likely to always be data-constrained"; small data and style transfer are listed as open problems. `[REPORTED https://arxiv.org/pdf/1702.00539, accessed 2026-11-22]`

**What transfers to gd-maker.**
- Guarantees come from a checker or constrained sampler, never from the model: matches our golden rule that physics decides playability. `[REPORTED https://arxiv.org/pdf/1702.00539, accessed 2026-11-22]`
- MCTS or rollout scoring with a designer objective is a plausible search-time wrapper on a small generator (sample N segments, keep the validator-passing ones nearest the density target). `[ASSUMPTION]`
- Report playability, style similarity and diversity as separate numbers, since the survey says there is no single accepted goodness test. `[REPORTED https://arxiv.org/pdf/1702.00539, accessed 2026-11-22]`

---

## 7. MILP level repair (arXiv 2010.06627) and generate-then-repair neighbours

**Problem.** GAN-generated levels look human-like but are often unplayable. Proposed "generate-then-repair": a GAN (trained on 50 human Zelda levels) produces a level; a mixed-integer linear program with playability constraints repairs it with minimum edits. `[REPORTED https://arxiv.org/pdf/2010.06627, accessed 2026-11-22]`

**Method.** Each grid cell has a one-hot object type. Constraints: node uniqueness; reachability encoded as a network flow from a source set to a target set, with flow only through passable cells (so e.g. key and door are mutually reachable and walls block); exact object counts (one player, one key, one door); an occupancy limit. Objective: minimum **Hamming** distance to the GAN level, or a weighted edit distance cast as a **minimum-cost network flow** (moving a tile costs 1, deleting an enemy 10). `[REPORTED https://arxiv.org/pdf/2010.06627, accessed 2026-11-22]`

**Results (Zelda).** Playable levels: GAN alone 24.3% vs GAN+MIP 100%; a published constrained GAN (CESAGAN) is quoted at 58%. The MIP takes 0.13 s per Zelda level (6,858 variables, 2,777 constraints); 3.22 s for Pac-Man (65,352 variables, 26,252 constraints), where only small changes to the constraints were needed. About 77% of the unique playable levels came directly from the GAN with no repair needed (reading of the paper's sentence). Repaired levels kept tile-pattern KL divergence close to human levels. They also trained the GAN end-to-end through a differentiable relaxation of the MIP (a limited version). `[REPORTED https://arxiv.org/pdf/2010.06627, accessed 2026-11-22]` I did not extract the paper's unique-level column cleanly from the PDF table; do not quote it.

**Related approaches cited there.** Constraint programming (Smith, Whitehead, Mateas 2011) and answer set programming (Smith and Mateas 2011) to define the legal level space; Horswill and Foged (2012) path-constraint modelling; Torrado et al. 2020 (CESAGAN) bootstrapped GAN training with a playability checker; the paper's discussion says MIP scales better than generic CP solvers. `[REPORTED https://arxiv.org/pdf/2010.06627, accessed 2026-11-22]` Searching for GD-specific ML beyond gd-levelgen was not done in this pass.

**Limits for us.** MILP reachability needs a *static* graph of passable cells. Geometry Dash reachability is a trajectory problem under continuous physics (gravity, speed portals, 8 vehicle modes, timing), so the playable set is not linear in a cell-assignment variable. `[ASSUMPTION: GD physics is not expressible as a flow problem; gdforge's rule-based path and gd-levelgen's simulator both treat it as simulation]`

**What transfers to gd-maker.**
- The *principle*: minimise edit distance from the model output subject to a validity check, and report how many edits were needed. Concretely: "local search repair" (nudge/remove the object that kills the simulated run, re-simulate), logged as edit-count per level. `[ASSUMPTION]`
- Reporting "pass rate before repair" and "after repair" separates model quality from repair power. Only the pre-repair rate says whether the learned model has any playability knowledge. `[REPORTED https://arxiv.org/pdf/2010.06627, accessed 2026-11-22]`
- Weighted edit costs (delete a hazard costs more than move it) encode preserving musical alignment: moving an object off its beat should cost more than removing a filler decoration. `[ASSUMPTION]`
- Pac-Man was adapted with small changes, so a per-vehicle-mode set of constraints is a reasonable way to extend a repair step. `[REPORTED https://arxiv.org/pdf/2010.06627, accessed 2026-11-22]`

---

## 8. Extra: GenéLive!, arXiv 2202.12823

Takada et al., AAAI-23, deployed at KLab for Love Live!. Described on arXiv as a deep generative model that "takes musical structure into account through beats and temporal scales", and the official repo names a *beat guide* and a *multi-scale conv-stack* (so it is convolutional, not a Transformer; the search result did not confirm any Transformer). The company reports it reduced chart-generation business cost "by as much as half". The abstract gives no numbers. `[REPORTED https://arxiv.org/abs/2202.12823 ; https://github.com/klab/aaai-23.6040, accessed 2026-11-22]`

Transfer: shows a beat-guided frame model reaching production use, i.e. the frame-based route is a viable cheap fallback; also an example where a human-in-the-loop workflow (generate, then designers edit) is the real deployment mode. `[REPORTED https://arxiv.org/abs/2202.12823, accessed 2026-11-22]`

---

# Implications for gd-maker

## (a) Onset-then-choice decomposition vs end-to-end

- DDC splits placement from selection because sparse frames make end-to-end hard; the 2023 and 2026 papers instead go end-to-end *in token space* (time token or beat-shift plus event), which removes the sparsity problem without a separate onset model. Both views agree: do not predict per-frame. `[REPORTED sources 1, 2, 4 above]`
- Recommendation: a **three-layer pipeline** `[ASSUMPTION]`:
  1. *Placement from music (no learning needed at first)*: sonora beats/sections/events decide which beat slots are candidates and how dense each section should be (rule-based planner).
  2. *Choice (learned later)*: a small model picks object type / y / vehicle-mode transitions for each slot (DDC "selection" analogue).
  3. *Validate and repair*: simulator pass or local repair.
- Why: it matches our baseline-first plan, lets the baseline and the learned model share stage 1 so the comparison is clean (the model must beat the baseline on *choice*, not on onset detection), and avoids learning onset detection from ~100s of songs, where DDC found audio-fed selectors overfit. `[REPORTED https://arxiv.org/pdf/1703.06891, accessed 2026-11-22]` Keep an end-to-end event-token model as a second experiment, to test whether a joint model (as in the 2026 paper) beats the staged one. `[ASSUMPTION]`

## (b) Time representation for tokens

- Evidence favours **beat-relative** timing: beat-aligned training gave large gains, especially on triplets (12th: 59.2 vs 9.2 F1) and removed drift (2311.13687); the 2026 paper uses beat-shift tokens at 1/8 beat. Mapperatorinator uses 10 ms absolute time but pairs it with explicit timing points and a 90% overlap. `[REPORTED sources 2, 3, 4 above]`
- Recommendation: tokens = `[SHIFT_k]` (advance k ticks) and `[OBJ ...]` events, with ticks defined against sonora beat times; store absolute x only at export. Choose tick resolution from data (candidates: 1/8, 1/12, 1/16; check GD objects per beat). Provide a section-start anchor token so phase drift cannot accumulate across a whole song, and keep the window small enough to re-anchor on bars (Mapperatorinator's overlapped windows). `[ASSUMPTION]`
- Risk: GD speed portals change x-per-second mid-level, so "beat to x" is piecewise; the tokeniser must work in time/beat and let the exporter do the x mapping. Unverified; needs the physics table (`docs/` M1). `[ASSUMPTION]`
- Risk: constant BPM is assumed by both beat-aligned papers (they filtered off-beat tempo changes). Sonora beats are individual (CLAUDE.md fact), so variable tempo is handled only if we tokenise in "beat index" space, not "seconds". `[REPORTED sources 2, 4 above; ASSUMPTION for our handling]`

## (c) Difficulty / density control

Options seen in the literature, in order of cost:

1. **Explicit scalar/categorical conditioning** (difficulty embedding in DDC and 2311.13687; BPM + skill rating + tier in 2607.09095; difficulty/mapper/descriptors in Mapperatorinator). Works, but easy levels were the failure mode when training data lacked them (2311.13687). `[REPORTED sources 1-4]`
2. **Metadata dropout + guidance**: randomly replace conditions by "unknown" (0.2 dropout in 2607.09095; Mapperatorinator), enabling partial control and classifier-free guidance. `[REPORTED]`
3. **Quantile summary prompts** (MarioGPT): derive buckets like "many/some/little hazards" from counts. Accuracy 68-92% by feature; weakest for rare classes. `[REPORTED]`
4. **Planner-level density**: since sonora gives loudness and sections, set target events per beat per section, then constrain the sampler to that count (hard control, no learning). Natural for the baseline. `[ASSUMPTION]`
5. **Search-time objective** (MCTS with a designer objective, PCGML survey) to bias toward a target. `[REPORTED source 6]`

Recommendation: use (4) for the baseline, then (1)+(2) with density and hazard-mix buckets derived from the data (3) for the model. Define difficulty from measurable features (events/beat, min gap in ms, hazard types, vehicle changes) and evaluate control by whether realised density tracks requested density, because GD's star difficulty labels are noisy. `[ASSUMPTION]`

## (d) Constraint-aware decoding and generate-then-repair

- None of the music-game papers checks playability in the game itself; the 2026 paper lists ergonomic violations among its failure modes. MarioGPT and the MILP paper show the two patterns that do: **post-hoc agent test** (88.4% completed) and **generate-then-repair** (24.3% -> 100%). `[REPORTED sources 4, 5, 7]`
- Recommended order of defence `[ASSUMPTION]`:
  1. *Grammar / mask during decoding*: forbid illegal token sequences (portal ordering, overlap on the same grid cell, hazard directly on a beat with no landing space). Cheap and exact for static rules.
  2. *Simulator-in-the-loop sampling*: validate each window (like Mapperatorinator windows) against the physics simulator before committing it as context; resample on failure. Needs the validator to be fast and modelled exactly for the pinned version (CLAUDE.md).
  3. *Local repair*: move/remove the offender, then re-simulate, with edit costs weighting music alignment.
  4. *Reject*: if repair cost exceeds a threshold, drop the level and count it as a failure in the metrics.
- Do not use MILP for the core reachability: GD physics is a trajectory problem (see section 7). Reserve MILP-style constraint modelling for static layout rules (counts, spacing, portal pairing). `[ASSUMPTION]`
- A level counts as "playable" only if the validator passes it and only validated mechanics are used (CLAUDE.md rule). Mechanics not modelled by gd-levelgen's simulator (rotate/follow/scale/area/keyframe triggers) must be excluded from tokens or flagged unvalidated. `[REPORTED in CLAUDE.md facts; not from the papers]`

## (e) Metrics to pre-register

Choose before the first model run, with thresholds written into `docs/MODEL_DESIGN.md`. Every metric has a baseline (rule-based) and an ablation (shuffled audio).

| Dimension | Metric | Source / note |
|---|---|---|
| **Music alignment** | Event F1 against beat/onset grid at tolerances (e.g. 30 ms and 1 beat); fraction of hazards/orbs on beat or sub-beat; section-density correlation (events/beat vs sonora loudness per section) | F1 tolerances: 1703.06891 (20 ms), 2311.13687 (30 ms), 2607.09095 (1 beat). Section correlation is `[ASSUMPTION]` |
| **Audio dependence** | Audio Contribution Score: score with true audio vs shuffled audio vs teacher-forced | 2607.09095. Run for any learned model that takes sonora features |
| **Playability** | % of generated levels passing the simulator **before** repair and **after** repair; mean edits per repaired level; level length completed; only validated mechanics counted | MarioGPT (88.4%), MILP paper (24.3% -> 100%). gd-levelgen's 18% on featured levels is the human-level reference `[REPORTED in task brief]` |
| **Controllability** | Realised vs requested density/difficulty (rank correlation, MAE per bucket); prompt-attribute accuracy for hazard-mix buckets | MarioGPT prompt accuracy 68-92%; DDC difficulty conditioning |
| **Degeneracy / sparsity** | Fraction of windows with extreme density (> p99 of human levels); loop collapse (16-token pattern x4); **object-class coverage** (hazards, orbs, portals per 100 beats vs humans) | 2607.09095 diagnostics; the coverage metric targets gd-levelgen's reported failure |
| **Human-likeness** | Distribution match to human levels (KL of n-gram/tile-pattern statistics, spacing histograms) and a small blinded A/B with a few human players, logged in `playtests/` | MILP paper tile-pattern KL; human study is `[ASSUMPTION]` since none of the read papers did one |
| **Novelty / diversity** | Nearest-training-level distance (edit or n-gram), duplicate rate across generations, diversity of player-path or pattern descriptors across outputs | MarioGPT (temperature vs memorisation, novelty search); MILP paper duplicate-level rate |
| **Cost** | Generation time per song and GPU-hours per training run | Mapperatorinator's ~5,700 GPU-hours as the thing to avoid |

Pre-registration notes `[ASSUMPTION]`: split train/valid/test **by song** (2607.09095 and DDC both do); fix tolerance values and the density thresholds now; report every metric for the baseline, the learned model, and the learned model with shuffled audio; report playability pre- and post-repair so a strong repair step cannot mask a weak model.

## Open questions

- Neither beat-aligned paper handles variable tempo, but sonora gives per-beat times; do we tokenise in beat-index space and accept uneven seconds-per-tick? (design decision for `docs/MODEL_DESIGN.md`)
- No source reports human playtests for generated charts; we have to design our own protocol.
- I did not search for GD-specific ML beyond what the project already lists (gd-levelgen, gdforge), nor for osu!/Beat Saber systems with playability constraints. Candidates for a later pass: Beat Sage, TaikoNation (Halina and Guzdial 2021, cited in 2311.13687), osu-diffusion. `[ASSUMPTION: relevance not checked]`
