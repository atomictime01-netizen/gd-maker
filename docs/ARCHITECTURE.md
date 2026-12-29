# ARCHITECTURE — system design

**Status (December 2026 — Open-Source Checkpoint, `TASK-017`):**
Core engine (`ir`, `export`, `sim`, `playability`, `validate`, `metrics`, `sync`, `music`, `plan`, `render`) is complete and covered by 418+ fast unit tests. Four generation tracks sit on top of it — **Copy Mode** (`copy-c1`), **Trajectory / Flow**, **Whole-Block (`wb_v3`)**, and the **Structural AI Frontier (`cube_struct.py` + `cube_struct_lm.py`)**. See [OPEN_SOURCE_ROADMAP.md](OPEN_SOURCE_ROADMAP.md) for the next-generation GPU + beat-conditioned SFT + DPO/GRPO architecture.

## Current Package Architecture (December 2026)

```mermaid
flowchart TB
    subgraph Core["Core Engine (Shared by Every Generator)"]
        IR["gdmaker.ir<br/>LevelIR + codec + allow-list"]
        SIM["gdmaker.sim<br/>240 Hz C++ simcore bridge"]
        PLAY["gdmaker.playability + validate<br/>4-tick tap windows, bands, routes"]
        EXP["gdmaker.export + render + look<br/>.gdlvl writer, PNG strip, sprites"]
    end

    subgraph Audio["Music Analysis & Planning"]
        MUS["gdmaker.music<br/>sonora adapter -> MusicTimeline"]
        PLAN["gdmaker.plan + timemap + sync<br/>GameplayPlan, beat alignment"]
        MUS --> PLAN
    end

    subgraph Gen["Generation Tracks"]
        COPY["gdmaker.generate.copy<br/>Copy Mode fallback (copy-c1)"]
        FLOW["gdmaker.generate.design & trajectory<br/>Procedural / Flow composers"]
        WB["gdmaker.learned.whole_block_v2/v3<br/>Beat-anchored whole-block builders"]
        STRUCT["gdmaker.learned.cube_struct & cube_struct_lm<br/>⭐ Structural token lang (97.2%) + NumPy LM"]
        S7["gdmaker.learned.pathgrid / infer_v2 / song_v2<br/>Archived s7 2-stage pixel-grid pipeline"]
    end

    PLAN --> COPY & FLOW & WB & STRUCT & S7
    COPY & FLOW & WB & STRUCT & S7 --> IR
    IR --> SIM --> PLAY --> EXP
```

### Active Frontier Modules (`gdmaker/learned/` & `gdmaker/generate/`)

| Module | Role | Status |
|---|---|---|
| `gdmaker.learned.cube_struct` | Frozen `g30_fine1` structural token language & token-only renderer (`97.2%` same-route survival, `99.97%` hazard F1 on 457 unseen Cube sections) | **Active frontier (`TASK-015`)** |
| `gdmaker.learned.cube_struct_lm` | Pure-NumPy causal Transformer (780k params, RoPE, KV cache, finite-diff gradient-checked) + interpolated Kneser-Ney n-gram baseline | **Active frontier (`TASK-016`–`017`)** |
| `gdmaker.learned.whole_block_v2`, `whole_block_v3` | Beat-anchored whole-block Cube builders (`97.1%` beat sync, `0` hold-only, GD 2.2091 playtested) | **Playtested baseline (`TASK-013`–`014`)** |
| `gdmaker.generate.design.*` | Procedural & Flow Cube/Ship composer (`--flow`) | **Benchmark** |
| `gdmaker.generate.trajectory.*` | Trajectory-first terrain & motif builders | **Benchmark** |
| `gdmaker.generate.copy` | Copy Mode fallback pasting rated sections onto beats (tag `copy-c1`) | **Frozen fallback** |
| `gdmaker.learned.pathgrid`, `infer_v2`, `assemble_v2`, `song_v2`, `steplang`, `readability` | Earlier `L1`, `s7` pixel-grid, and offline readability ranker (`TASK-012`) experiments | **Archived research** |

---

## Original Core Pipeline & Module Contracts (M1–M8)

```mermaid
flowchart LR
    A[Audio file] --> S[sonora analyse_file.py<br/>external, read-only]
    S -->|result.json<br/>sonora.analysis/1| MA[gdmaker.music<br/>adapter → MusicTimeline]
    A -.->|supplementary onsets<br/>if needed, M0 decision| MA
    MA --> P[gdmaker.plan<br/>music → GameplayPlan]
    P --> G[gdmaker.generate<br/>plan → LevelIR]
    G --> V[gdmaker.validate<br/>LevelIR → ValidationReport]
    V -->|repair / retry| G
    V --> E[gdmaker.export<br/>LevelIR → level string, .gmd, …]
    V --> R[gdmaker.render<br/>preview PNG/SVG + path]
    IR[(gdmaker.ir + codec<br/>LevelIR ⇄ GD level string)] --- G
    IR --- V
    IR --- E
```

| Module | Responsibility | Milestone | Status |
|---|---|---|---|
| `gdmaker.ir` | Level IR and codec (IR ⇄ raw/encoded GD level string), object taxonomy and allow-list, invariant checks, a grid builder for hand-made levels | M1 | built |
| `gdmaker.vendor.gdlevelgen` | Vendored gd-levelgen codec + 2.2081 object tables (MIT, unchanged) | M1 | built |
| `gdmaker.render` | Debug preview: level strip with the player path overlaid | M1 | built |
| `gdmaker.export` | `.gdlvl` writer/reader (native 2.209 import) | M1 | built; in-game acceptance untested |
| `gdmaker.sim` | Bridge to gd-levelgen's simulator: `search()` (pass/fail/unknown) and `replay()` (path + route) | M1 | built |
| `gdmaker.manifest` | Run manifests (config, seed, git commit, inputs' sha256, game version) | M1 | built |
| `gdmaker.metrics` | Structural gameplay metrics: mode/speed segments, hazard runs (ms at the local speed, orb/pad assists), level summary | M2 | built (first version) |
| `gdmaker.playability` | Human timing windows: per required input, the widest survivable range of press times (ms). `comfortable()` re-times a found path from left to right (press-and-hold in cube mode) and measures the windows along it; the validator and the section dataset use that (D-017) | M2, M5 | built (tap modes only) |
| `gdmaker.data.sections` | Sections of real levels (one mode and speed, at most 8 s): eligibility, settled moved objects, the stored layout (`section_layout`: rectangles on a 0.5-unit grid plus hazards, pads, orbs, portals) and back (`layout_level`) | M5 redesign | built |
| `gdmaker.generate.section_tokens` | Stored section to words and back (`words_of`, `decode`), vocabulary, the grammar check for sampled sequences, and the training file (`training_file`, written by `scripts/export_section_tokens.py`) (M5_REDESIGN §17) | M5 redesign | built |
| `kaggle/m5r_section_model.py`, `scripts/m5r_check_samples.py` | The section model's training and sampling script (runs on Kaggle), and the local check of its samples: grammar, simulator, `sm` limits, rhythm | M5 redesign | written; run A not started |
| `scripts/build_sections.py` | Section dataset: layout of every eligible section and, for tap modes, the simulator's jump list measured on that layout. Output `data/sections/<name>/part-*.jsonl.gz`, schema `gdmaker.sections/1` (M5_REDESIGN §17) | M5 redesign | built; `s1` building |
| `gdmaker.boundaries` | Check a level against a band's limits (`configs/playability_<band>.json`): structure + timing | M2 | built (easy band) |
| `gdmaker.validate` | `validate(level_ir, band, expected_route) -> ValidationReport`: IR checks + search + replay (route, death) + band limits + metrics | M2 | built |
| `gdmaker.music` | sonora adapter: `result.json` → `MusicTimeline`; schema check; supplementary onsets/downbeats | M3 | built |
| `gdmaker.plan` | Music → plan: `PlanSegment`s (time span, mode cube/ship, stride, intensity, drop) | M3 | built |
| `gdmaker.generate` | Plan → `LevelIR`: calibrated obstacle templates placed so presses land on beats, ship corridors, per-segment validate-and-repair (`baseline.py`, `templates.py`). **M5a:** `patterns.py` measures chunks of real levels in the simulator and keeps the pattern library; `assemble.py` (`PatternGenerator`) places library patterns on the music instead of the five templates. **M5c:** `terrain.py` (`TerrainGenerator`) replays runs of consecutive real pieces on built floors. **Copy mode (D-018):** `copy.py` (`CopyGenerator`) pastes real sections of rated levels back to back, presses on the song's important beats, one source level per piece | M3, M5 | built (baseline; pattern library M5a; copy mode) |
| `gdmaker.sync` | Music sync of a validated level: required taps vs beats (on-beat share, offsets) | M3 | built |
| `gdmaker.data` | Training data: level flags (`filters.py`), gameplay-only records with canonical objects and song-time mapping (`extract.py`); built by `scripts/build_dataset.py` from both yusp48 subsets. `chunks.py` cuts the cube stretches of a record into short chunks at flat-floor "rest spots" (M5a; `scripts/m5_patterns.py`). Song side: `scripts/m4_song_pilot.py` (lookups, download → `gdmaker.music.supplement.standalone` features → delete audio, level↔song alignment) | M4 | built (v1; song pilot run) |
| `gdmaker.options` | The user's choices (difficulty, modes, decoration, length, presses, look, ...) checked and turned into generator config; `generate_level.py --options <json>` | M7/M8 | built (first slice) |
| `gdmaker.decorate` | Decoration for a bare level, designed from the song: `design.py` (a design from a language model's brief, checked and repaired, or from rules), `place.py` (gradient fill, seams, outline, glow, supports, horizon, background shapes, colour and pulse triggers; nothing playable is touched; `same_play` proves it). `scripts/redecorate.py` dresses a finished level again in seconds | M8 | built (d2); d1 rejected in the game 2026-11-30; **d2 all black in the game** the same day, cause unknown, set aside |
| `gdmaker.look` | Picture of a level with the game's own sprites (gd-levelgen Renderer); needs the installed game | M5, M8 | built |
| Web tab | Lives in the **sonora** repository (changed with the developer's approval, 2026-11-30): `backend/sonora/gdlevels.py` starts `scripts/generate_level.py` as a process per job; `frontend/src/components/gd/GeometryDashTab.tsx` is the form and the result panel. There is no `gdmaker.api` module | M7/M8 | built (second slice: copied decoration first) |
| `gdmaker.generate.credits` | Which real levels a copy-mode level is built from: pieces in song order, source levels by seconds carried, names from the raw records | M5, M8 | built |

## Contracts between modules

### LevelIR (built, `gdmaker/ir/model.py`)

```text
LevelIR
  settings: LevelSettings          start_mode (kA2), start_speed (kA4), start_mini (kA3),
                                   start_upside_down (kA11), start_dual (kA8, must stay False),
                                   song_offset (kA13, s), fix_gravity_bug (kA32), fix_radius_collision (kA39)
  objects:  [LevelObject]          id (1), x (2), y (3), rotation (6), flip_x (4), flip_y (5),
                                   extra: other keys verbatim, in order
  header_extra: pairs              other header pairs (colours kS38, editor flags), verbatim, in order
  .to_text() / .to_level_string() / LevelIR.from_text(raw or compressed)
  .sim_input() -> (header dict, object dicts) for gd-levelgen's build_level
```

- **Units:** GD level units. 30 per grid block; x grows right; y = 0 is the ground top; (x, y) is the object centre.
- **Round trip, exact:** `from_text(to_text(ir)) == ir`.
- **Round trip, semantic:** `to_text(from_text(t))` equals `t` under `gdmaker.ir.compare.semantic_equal`. Allowed differences: number spelling, default-valued flip/rotation/settings keys, and where the settings keys sit inside the header.
- **Why pairs and not dicts:** real 2.209 headers contain empty pairs.
- **Settings defaults** are what an absent key means. `new_level_settings()` gives a fresh 2.209 editor level (kA32 and kA39 on).

### Allow-list and checks (built)

- **Allow-list:** `configs/objects_allowlist.json` lists the 37 gameplay objects the generator may place. For each it gives the ID, name, category, table type, a `parity` status (in-game check) and an optional editor `snap_y`. It is validated against the object table on load.
- **Checks:** `check_level(ir)` returns `Issue`s:
  - errors: unknown/not-allowed IDs, dual start, non-90° solids, unsupported gameplay keys (groups, scale, no-touch, …);
  - warnings: duplicates, objects outside the play area.

### Simulator bridge (built, `gdmaker/sim.py`)

```text
search(level, goal_x=None, max_frontier=4000, time_limit=120, engine="auto") -> SearchOutcome
    verdict "pass" | "fail" | "unknown" (pruned or timed out), inputs (hold flag per 1/240 s tick),
    max_x, frontier_peak, engine "cpp" | "python", unsupported mechanics seen
replay(level, inputs) -> Trace
    points (tick, x, y, mode, upside_down, speed, mini, held), transitions, dead, death_x; .route()
```

Callers compare `Trace.route()` with the route they planned: "pass" alone only means "alive at the goal x". M2's `validate()` wraps this.

### Validator (built, `gdmaker/validate.py`)

```text
validate(level, band="easy", expected_route=None, time_limit=900, extra_ids=(), extra_keys=()) -> ValidationReport
    verdict    "pass" | "fail" | "unknown"  (simulator; "fail" also when a flying column is narrower than the player)
    playable   verdict pass + no IR errors + route as planned + no band violations
    reasons    why not playable;  death (x, cause, object index/id/name);  route, route_ok
    presses (start, end ticks), ticks, .inputs();  issues;  violations;  metrics (gdmaker.metrics.summary)
```

The band limits come from `configs/playability_<band>.json` via `gdmaker.boundaries`:
- `check_structure`: spike runs per speed, speeds, modes, mode changes, densities;
- `check_flying`: tightest gap per flying section;
- `check_timing`: the tap window of every required input.

CLI: `scripts/validate_level.py`.

### Generation pipeline (built, M3)

```text
scripts/generate_level.py <audio> [--seed] [--config configs/generate_easy.json]
  sonora analyse_file.py --mode deep (cached by audio sha256)  -> result.json
  gdmaker.music.build_timeline(result, audio)                   -> MusicTimeline
  gdmaker.plan.make_plan(timeline, cfg)                         -> [PlanSegment]
  gdmaker.generate.baseline.Generator(timeline, cfg, seed).build(plan)
      per segment: templates (cube) or corridor (ship) -> sub-level validate -> repair (downgrade/remove)
  gdmaker.validate.validate(level, band, expected_route)        -> ValidationReport
  gdmaker.sync.measure(level, inputs, timeline)                 -> SyncReport
  export .gdlvl (k45 = custom song ID), preview.png, report.json, manifest.json -> artifacts/generated/<name>_s<seed>/
```

**Time and space:** one speed per level (config), x = v·t, level time = song time (kA13 = 0).
**Template placement:** each template's press point (window centre) is calibrated in the simulator (`templates.calibrate`), then the anchor is set to x(beat) − press_dx.

`scripts/install_song.py` (run by the developer only) copies the audio to `%LOCALAPPDATA%\GeometryDash\<id>.mp3`, with safety rails.

### Pattern library (built, M5a)

```text
scripts/m5_patterns.py mine      data/processed/<dataset>/train.jsonl.gz (static gameplay, 30-300 s, 100+ objects)
    gdmaker.data.chunks.chunks_of_record(record)      -> chunks between rest spots, heights relative to the entry floor
    -> data/patterns/<name>/chunks.json.gz (distinct chunks, how many levels and creators use each, source level IDs)
    -> data/patterns/<name>/reference.json (shape statistics of real cube stretches, validation split)
scripts/m5_patterns.py measure   each distinct chunk alone on flat ground:
    gdmaker.generate.patterns.measure(cells)          -> playable (easy)? press points, timing windows, length
    -> data/patterns/<name>/library.json (schema gdmaker.patterns/1), rejected.json, manifest.json
scripts/m5_patterns.py prune     every press pattern: remove object groups without effect on play, re-measure, merge
    gdmaker.generate.patterns.prune(cells)            -> remaining cells, measurement, groups removed
    -> data/patterns/<name>/library_purpose.json (same schema; the library of configs/generate_patterns_f1.json)
scripts/generate_level.py <audio> --config configs/generate_patterns.json
    gdmaker.generate.assemble.PatternGenerator        -> same plan, ship sections, repair and validation as M3
scripts/m5_eval.py                                    -> the pre-registered M5a measures, baseline vs model

M5c (terrain mode):
scripts/m5_patterns.py mine                           also -> data/patterns/<name>/runs.json.gz
    gdmaker.data.chunks.sequence_of_region / runs_of_items   ordered items: chunk, height change, following floor
scripts/m5_patterns.py prune                          also -> data/patterns/<name>/prune_map.json (raw chunk -> pattern, "" = flat)
scripts/generate_level.py <audio> --config configs/generate_terrain_t1.json
    gdmaker.generate.terrain.load_runs                runs whose pieces are all placeable
    gdmaker.generate.terrain.TerrainGenerator         hits -> pieces of a run in order, at the run's heights;
        floors of blocks filled to the ground; each section validated, rebuilt up to `retries` times,
        else single patterns on flat ground

M5b (chunk model, trained on Kaggle because PyTorch cannot run on the dev PC):
scripts/m5_patterns.py export-tokens                  -> data/patterns/<name>/kaggle/chunk_tokens.json
    gdmaker.generate.chunk_tokens                     chunk <-> integers: BOS OK|NOK P<presses> W<columns> (O X Y)* EOS
kaggle/m5b_chunk_model.py  (private Kaggle notebook)  -> generated_chunks.json (new sequences, never seen in training)
scripts/m5_patterns.py measure-generated              -> decode, simulate each one, pass rate
    -> data/patterns/<name>/kaggle/generated_library.json (same schema as library.json; n_creators = 0)
```

- **A pattern** = cells `(object id, dx, dy, rotation, flip)` relative to its left edge on the ground, plus the measured press points (distance from the left edge to the centre of each press window), window widths, and length up to the landing.
- **Contract with the generator:** a pattern is only placed where every press lies within `sync_tolerance_ms` of a beat or half-beat after one common shift; its footprint keeps `min_gap_blocks` from its neighbours; the segment is then validated and repaired as before (a pattern that causes a failure falls back to a single spike, then is removed).
- **A run step** = (pattern or "drop", change of floor height after it). The generator keeps the order and the heights and sets the distances itself.
- **Everything under `data/patterns/` is derived from dataset levels:** git-ignored, never redistributed. Tests build tiny libraries by hand instead.

### Copy mode (built 2026-11-29, D-018)

```text
scripts/build_copy_index.py --name s1     data/sections/s1/part-*.jsonl.gz (section dataset, M5_REDESIGN §17)
    filters (cube 1x, sm windows, allowed hitbox twins, no portal inside, ...) + a replay of the stored presses
    -> data/sections/s1/copy_index.json.gz (schema gdmaker.copy_index/1; DATASET §15c)
scripts/generate_level.py <audio> --config configs/generate_copy_c1.json
    gdmaker.generate.copy.CopyGenerator(timeline, cfg, seed, root)   (a baseline Generator; ship stretches unchanged)
        load_pieces(index)             pieces = (section, start at entry or rest, end at a rest), lead/inner/trail empty
        cube_segment: _lay -> _build -> validate(sub-level, sm, extra_ids/keys) -> ban the failing piece, lay again
        copy_log                       per cube stretch: pieces (level, source, time, aimed hits), coverage, important beats
        validate_extra()               {"extra_ids": pending hazard ids, "extra_keys": {"128", "129"}}
    gdmaker.sync.measure_aimed(level, inputs, aimed)  -> AimedReport (only the presses the generator aimed at a hit)
scripts/build_mode_index.py --name s1 --mode <m> --fly   real sections of a portal mode (ship, ufo, wave, ball, spider,
    robot), clipped to the mode's corridor, each flown alone (tap modes also timed)
    -> data/sections/s1/copy_index_<mode>.json.gz (schema gdmaker.copy_index_mode/1; DATASET §15d)
    CopyGenerator.build: cube neighbours merged; every other stretch gets a mode (ship.copy.modes, seeded order)
    CopyGenerator.ship_segment (ship.placement = "copy"): sections moved onto our corridor, back to back, gravity
        put back after sections that can flip it; validated with gdmaker.validate.validate_quick (narrow search
        first), route compared by modes; fallback: the baseline ship corridor
    ship_log (report key ship_copy)   per mode stretch: mode, pieces, bans, fallback
gdmaker/data/source.py SourceLevels                    full copy: a source level's own objects for a stretch
    (collidables settled, decoration, colours resolved at that x), read from data/raw/yusp48 by level id
    CopyGenerator._source_objects -> Placed.export; _finish_export -> export_level (colours as new channels,
    colour triggers per piece); export_checked(inputs, segs): replay, then search, then rectangles for that piece
    generate_level.py writes <name>.gdlvl (export) and <name>_rectangles.gdlvl (validated version)
scripts/render_game_look.py <folder>                  -> game_look.png (gd-levelgen Renderer, game sprites)
scripts/m5_copy_eval.py <folders>                     -> bars C1-C6 (M5_REDESIGN §19)
scripts/make_copy_calibration.py                      -> artifacts/copy_calibration/ (in-game hitbox check)
```

- **A piece is pasted** at level x where the player starts it, moved by dy = (player height now) - (piece entry height); rectangles become one stretched block each (`copy.rect_object`), clipped to the piece; if the original was played on the ground and dy > 0, one more stretched block from y = 0 to dy rebuilds that ground. Flat floor before a piece (at most `max_gap_s`) is a stretched block at the player's height.
- **Validator extras:** `validate(..., extra_ids, extra_keys)` and `check_level(..., extra_ids, extra_keys)` accept classes and keys beyond the allow-list for one call; `boundaries.check_structure(level, limits, trace)` skips the hazard-run limit when there is a passing path (the timing check judges those jumps). Everything else is unchanged for the other modes.

### Web tab (first slice built 2026-11-30, D-019)

The developer asked for the web part after playing RAIZHELL f1 ("some parts may be too difficult, which is why I want you to start building the web portion"). It is a tab of the sonora website, not a service of its own.

```text
browser: sonora frontend, analysis page, tab "Geometry Dash level"   (GeometryDashTab.tsx)
   |  GET  /api/gd/capabilities                 what this server offers (difficulties, modes, decorations, looks)
   |  POST /api/analyses/{id}/gd-levels         start a job with the options
   |  GET  /api/analyses/{id}/gd-levels         the levels made for this analysis so far, newest first
   |  GET  /api/gd-levels/{job}                 status, progress, message, finished levels
   |  POST /api/gd-levels/{job}/cancel
   |  GET  /api/gd-levels/{job}/files/{n}/{name}   .gdlvl, preview.png, look.png, report.json
   |  GET  /api/gd-levels/{job}/levels.zip      every level file of the job
sonora backend: backend/sonora/gdlevels.py      (one generation at a time; each job's state in <job>/job.json)
   |  decoration "ai" only: scripts/decoration_brief.py messages <result.json>  ->  one call to sonora's language
   |  model  ->  <job>/design_brief.txt
   |  per level:  <gd-maker>/.venv python scripts/generate_level.py <audio> --config configs/generate_copy_c1.json
   |              --options <job>/options.json --seed <n> --name <name> --song-id <id> --out <job>/level_<n>
   |              [--design-brief <job>/design_brief.txt]
gd-maker: generate_level.py prints "PROGRESS a/b text" lines; the backend turns them into the progress bar
```

- **Contract between the two repositories:** the command line above, the `PROGRESS` lines, the files in the output folder (`<slug>.gdlvl`, `<slug>_rectangles.gdlvl`, `preview.png`, `look.png`, `report.json`) and `report.json`'s fields `playable`, `sync`, `seconds`, `playable_parts.modes`, `playable_parts.pending_object_classes`, `decoration`, and since the second slice `look`, `credits` (`pieces`, `levels`), `export` (`pieces`, `objects`, `decoration`, `colours`, `skeleton_pieces`, `check`), `music.duration`, `song.install`. sonora never imports gd-maker code; gd-maker never imports sonora code. `sonora.gdlevels.level_report` is the one place that reads these fields.
- **Copied decoration is the main path** (developer, 2026-11-30; D-021). It is the first choice in the form and the default. Its result shows: `look.png` (the exported level drawn with the game's sprites, `gdmaker.look`); how many objects, decoration objects and colours were copied; how the exported level was checked (the validated presses replayed on it, or, when they fail there, a new search by the simulator; the page says which); the song as a strip of copied pieces coloured by mode; the source levels with name, ID, stars, modes and seconds; the grey gameplay map folded away; the command that puts the song into the game; and a line that the level is other creators' work and is not for upload.
- **Jobs are kept:** `job.json` in the job's folder is written when a job starts, after each level and at the end. A restarted server lists them again; one that was running is shown as failed. The page loads an analysis's jobs when the tab opens, shows the newest and follows it if it is still running; earlier ones are listed under the result. While any job of the analysis runs, Generate is off.
- **Options** (`gdmaker/options.py`, one JSON file): `difficulty` (stars of the source levels a section may come from, and a wider timing window for the easier ones), `modes`, `decoration` (`bare` / `copied` / `ai`), `count`, `seed`, `length_s` (0 or the first 30 / 60 / 90 s), `presses` (relaxed / normal / busy), `other_modes` (every 2nd or every 3rd middle section), and for `ai`: `style` (auto or a kit), `amount`, `pulses`. The form also sends a level name and the custom song ID.
- **Where it runs:** on the machine that has gd-maker, its simulator core and the section library (`SONORA_GDMAKER_DIR`, default: a folder `gd-maker` next to sonora). Elsewhere `/api/gd/capabilities` says "not available" and the tab explains why. **Nothing is deployed**; a hosted site would need gd-maker and its data on the server and may offer only `bare` and `ai` (never `copied`: other creators' blocks and art). `copied` is refused when sonora runs in public mode.
- **Smart App Control:** the backend warms up scipy/librosa imports before each run and retries a run that was refused a library (the same intermittent block as in CLAUDE.md).

### Decoration d2 (2026-11-30; d1 was rejected in the game the same day)

`decorate.decorate(level, tl, x_of_t, design, cfg, trace, seed) -> (LevelIR, log)` dresses the validated bare level (the rectangle version). The numbers and the object IDs are in `configs/decoration_d2.json`; the evidence for them is RESEARCH §2.26 and §2.27. `configs/decoration_d1.json` is kept as the record of the rejected version; nothing loads it.

- **Design** (`design.py`): `{source, title, concept, kit, glow, pulse, density, scenes: [low, mid, high]}`; a scene has seven colours (background, ground, fill, outline, glow, accent, danger) and up to three background motifs. `choose(song, cfg, brief, style, amount, pulses)` returns the design from a model's brief if there is a usable one, else from the rules; both go through `clean`: known kit and motifs only, numbers clamped, colours repaired.
- **The colour rule** (`design.repair_scene`, limits in the config): the background's luminance is at most 0.32; blocks and background reach a contrast of 3 (the way round the designer chose is kept: lighter blocks are lightened, darker ones darkened, and a background too dark for dark blocks is brightened); one of the two is vivid (saturation at least 0.45 and value at least 0.4), otherwise the lighter one is saturated; the outline is the lightest thing and reaches 4.5 against the darker of the two; danger does not share the outline's hue. `design.bright_blocks(scene)` says which way round a scene is, and the placer colours the small things accordingly.
- **Scenes follow the music:** every sonora section gets the low, mid or high scene by how its intensity ranks in the song; two neighbours with the same scene differ by an 18 degree hue turn. Colour triggers switch all channels half a second around each section start.
- **Structure:** solid hitboxes are merged into their true outline (`place.outline_of`: no seams between touching blocks). Each shape gets a fill in the block colour's deep tone (object 211 scaled, tiles of at most 8 blocks), the block colour falling in from the top over at most 3 blocks (1011), a faint line at every block seam (1753), a line 2.5 units inside its edge and a glow outside its edges (503, turned to fade away from the solid). A shape thinner than 8 units all the way through (`place.thin_rects`, asked of the shape, not of the rectangles it is cut into) is one bar in the colour that stands off the background best. The drawn shape is exactly the hitbox.
- **Around it:** supports under floating platforms (a beam, or chain 41), left out where the player's path passes underneath; a warning glow under hazards that stand on a surface.
- **Background:** a band of light along the horizon (503, blended, 5 blocks high; weaker on a vivid background); the scene's motifs by layout: `band` (silhouettes side by side on the ground or clouds in a row), `bars` (one large shape on a bar line of the music, every 4, 2 or 1 bars with the design's density, alternating low and high, some with the same shape inside or a ring around), `scatter` (small things; bright ones stay 2.5 blocks clear of the path).
- **Beat:** pulse triggers (1006) on the glow channel on beats (downbeats only in quiet scenes), on the outline in louder scenes, on the blocks' light and the background for the strongest 30% of beats in loud scenes, and a longer flash at each drop.
- **Guarantees checked in code:** every added object is of type Decoration or a colour/pulse trigger; solids only gain a colour key (21) and a layer key (24); nothing is added after the level's last object; `same_play` replays the validated presses on the decorated level and the decoration is dropped if the run differs.
- **Decorating again** (`scripts/redecorate.py <folder> --tag <t> [--look <kit>] [--rules] [--brief <file>]`): reads the bare level, the validated presses (`report.json`) and the cached analysis of an output folder and writes `<slug>_<t>.gdlvl`, `look_<t>.png`, `decoration_<t>.json`. Seconds instead of the minutes a generation takes.
- **Seen in the game so far:** d1's fills, edge lines and glow, in the editor (developer's screenshot). **d2 in play (developer, 2026-11-30): all black** instead of the designed colours; cause unknown, not investigated yet (`playtests/2026-11-30_decoration.md` has the tests to run first). So the picture is no evidence for the game: colour triggers, pulses and the background and ground pictures set by `kA6`/`kA7` are all unconfirmed in play.

### Trajectory generator (slices 0 and 1 built 2026-12-15, D-022; branch `trajectory`)

A separate generator family; copy mode is not touched. Plan, slices and bars: `docs/TRAJECTORY_PLAN.md`.

```text
gdmaker/timemap.py  TimeMap: song time <-> level x (constant speed now; piecewise for speed portals later)
gdmaker/generate/trajectory/
    terrain.py    Floor(x0, x1, row, kind) and Course -> objects: blocks filled to the ground (full 30x30 blocks, flush
                  at both ends, the last column overlapping), a spike bed in every gap, spikes standing on floors.
                  Phase A (D-024): Course.grid = floor edges on the 30-unit grid, no two blocks or spikes in one
                  cell (check); kinds filled / deck / thick / bridged with a spike bed under anything floating;
                  Course.ceilings (blocks) and Course.hanging (upside-down spikes)
    motifs.py     Motif(gap, dh, top): one press between two standing places; VOCABULARY (slice 0: 14 motifs)
    calibrate.py  calibrate(name, low_in, low_out, speed, kind_in, kind_out) -> Calibration (press_dx,
                  early/late_dx, window_ms, late_land_dx): the motif alone, spawned standing (built.spawn_y), every
                  press tick tried; cached. The floor kinds do not change any window (phase A, 2026-12-15)
    compose.py    compose(hits, timemap, x_start, x_end, cfg, rng) -> Composition(course, placed, dropped):
                  anchor = x(hit) - press_dx, kept only if the player stands again before the window opens (slice 0)
    chain.py      ChainSim / measure_chain: the windows of a chain of presses measured as it stands, from where the
                  player last stood, earlier presses at their centres and later ones on their hits; greedy_middle:
                  where the validator's comfortable pass would put a press (slice 1)
    stretch.py    compose_stretch(hits, timemap, x_start, x_end, cfg, rng) -> Stretch(course, pieces, dropped):
                  rest-to-rest motif, else a measured chain, a pad on a drop, a jump-to-orb pair; ground to ground.
                  A chain/orb press must hold its hit wherever the press before it lands (_holds_with_jitter);
                  chain and orb trials are cached across re-compositions of a stretch (_MEMO) (slice 1).
                  Phase A (trajectory.grid / topology / ceiling): anchors on the grid with the margin rule
                  (_Grid), floor kinds drawn per place (_kind_picker), ceilings added at the end; Stretch.notes
                  carries floor kinds, landings and ceiling counts into the report (trajectory[].phase_a)
    ceiling.py    add_ceilings(course, pieces, ...): ceilings and hanging spikes where three replays of the stretch
                  (on the hits, ceiling.spread_ms early and late) leave room; checked by replaying again
    chain.py      ... held_press_crosses(): can one held press clear a jump-to-orb pair (then the pair is not used,
                  trajectory.orb_pairs.no_held_press)
    generator.py  ... repair.whole_level_rounds: the whole level is validated in build(); a cube stretch with a
                  whole-level failure loses the hit nearest it and is composed again
    generator.py  TrajectoryGenerator(baseline.Generator): baseline plan and ship corridors, pick_hits (accent
                  scoring, density target, min_hit_gap_s, fills), cube stretches validated alone and recomposed
                  without the hit nearest a failure (slice 1)
scripts/traj_slice0.py   20 s synthetic stretch -> artifacts/trajectory/slice0_s<seed>/ (bars S0-1..S0-5)
scripts/traj_eval.py     bars T1-T7 from what generate_level.py wrote, plus the on-hit replay (reported, not a bar)
scripts/run_traj_songs.sh  the five test songs, then traj_eval
scripts/measure_structure.py  generated cube stretches labelled press by press like the rated sections of step B1
                         (gdmaker.data.steps.replay_steps + summarise), against rated val sections at 1x
configs/generate_trajectory_a1.json   creative plan phase A: slice 1b's composer on the airy clean-grid builder
gdmaker/learned/steplang.py   step language of the learned design generator (LEARNED_DESIGN_PLAN §4, §8): encode a
                           played rated cube section as steps (12 tokens each, relative to the player), tokens/parse,
                           decode (simulator-guided builder: rectangles + objects on the 30-unit grid), play, fidelity
scripts/learned_l1.py      L1 fidelity check (fidelity -> runs/learned/l1_fidelity.json) and the 12 pictures (pictures)
gdmaker/learned/pathgrid.py   path-windowed 2D grid (LEARNED_DESIGN_PLAN §9-10): solid cells within ±5 blocks of the
                           player's path plus pins at their usual in-cell offset; canonical pins (Vocab: type by
                           hitbox, variant = exact orb/pad/portal/slope or saw radius; at most 40 types);
                           encode, decode, compare (what is kept near the path)
scripts/learned_l1_grid.py  L1-grid tests: offsets, run, pictures, diag, vocab (-> runs/learned/pin_vocab_s7.json),
                           canonical-check (cube + ship, -> runs/learned/l1_grid_canonical.json)
gdmaker/playability.py     _Engine.view(state): player fields on either engine (C++ or Python fallback)
gdmaker/learned/contract_v2.py  two-stage s7 model schema (LEARNED_DESIGN_PLAN §11): conditions, steps, actions, the
                           40x128 path-relative grid, PinIndex (canonical pins as model indices), model sizes
gdmaker/learned/dataset_v2.py   played cube/ship section -> stage-1 steps + stage-2 grid + INT/CAD/TR; creator split;
                           pack/unpack of .npz shards (no IDs, names or creators)
gdmaker/learned/infer_v2.py     pure-NumPy stage 1 (cached sampler) and stage 2 (U-Net, MaskGIT with hard keep-out
                           rules, chunked sections); weight specs = the trainer's; check_parity. Two decoders:
                           decode_chunk(mode="v2") (default; options in DECODE_V2) and "legacy"; load_models()
                           gives stage 2 the facts of its training (training_of: pin weight, focal, mask modes)
gdmaker/learned/assemble_v2.py  stage-2 arrays + path -> pathgrid layout -> simulator check; best of N
kaggle/train_pathgrid_v1.py     Kaggle trainer for both stages (PATHGRID_NO_TORCH=1 imports the contract only); exports
                           stage1/2_weights.npz, model_config.json (with "training"), parity.npz. Its v2
                           settings (mask modes joint/terrain/pins, focal pin loss off, 15 + 65 minutes, patience
                           12, at most 400 epochs: LEARNED_DESIGN_PLAN §14) have not run
scripts/export_pathgrid_data.py, pathgrid_roundtrip.py, pathgrid_cpu_bench.py   export, label round trip, CPU timing
scripts/pathgrid_export_check.py  an export before it may leave the PC: no identities or paths, values inside the
                                  model's classes, counts per condition, a load and one batch per mask mode as the trainer does
gdmaker/generate/design/   design-first generator (D-025, CREATIVE_PLAN §10), cube.placement = "design"
    check.py      check(objects, x_stand, row, goal_x, goal_row): is a piece of level fair from a standing spot
                  (a way through, every required tap >= 70 ms, ends standing on goal_row)
    cube.py       PATTERNS (run, spikes, blocks, pillars, tiles, slabs, chandeliers, ceiling, drop), propose()
                  parameter sets with call-back twists, choose() by layer and loudness, compose() phrase by phrase
    ship.py       flight_line(), band(), design(): five obstacle kinds around the line; overrides from repairs
    generator.py  DesignGenerator(TrajectoryGenerator): cube_stretch / ship_stretch / build with whole-level repair;
                  report["design"] per stretch, trajectory-style logs for traj_eval
  director.py   ranks the compositions of a cube stretch (pace against energy, returning motifs); musical transition labels
  refine.py     edits on a checked design: ship spikes on flat faces, repeated ground spikes into steps, raised ship entrances
  flow.py       Flow: refine + pads/orbs on beats + raised ship exits; what a replay really triggered (activations) and
                the orb-on-the-beat replay (beat_replay). Every edit is provisional until the whole level validates
gdmaker/learned/music_v2.py     a song plan -> s7 conditions and bounded section requests; verified samples -> pace/height cues
gdmaker/learned/song_v2.py      a whole level drawn by the s7 model (TASK-009, LEARNED_DESIGN_PLAN §15): generate_song(tl, plan,
                                model folder, band, speed, seed, candidates) -> level + s7_direct_log. Per section of
                                music_v2.requests: N samples (assemble_v2.generate, top_p 1.0, decode v2, not verified
                                there), cut to the section's stretch of the song (clip_content), solids laid as ordinary
                                blocks (tile_rects -> copy.rect_objects), the join's portals (build_piece: ship portal in,
                                stacks of normal-gravity / normal-size / cube portals out), played alone from the rest
                                state it is entered in and held against the band's limits for one stretch (check_piece),
                                then replayed inside the level built so far. Best passing candidate, one retry with two
                                more samples, else a flat stretch counted in fallback_bridges. The whole level goes
                                through validate_quick; a section it faults may be laid flat (repair_rounds).
                                Imports nothing from generate/design except through music_v2 (transition labels)
configs/generate_s7_direct.json  plan keys + the s7 block (band asked of the model, candidates, time limit, repair rounds)
scripts/generate_level.py --s7-direct <model folder> [--s7-band B] [--s7-candidates N]   that generator on a song:
                                <slug>.gdlvl, preview.png (section starts marked), report.json (s7_direct_log),
                                summary.json, manifest.json; the written file is read back and replayed; exit code 0
                                only when playable in the simulator (band sm). --s7-model (cues for Flow) is unchanged
scripts/refine_design.py        the Flow edits on a saved, verified design run (source left as it is)
scripts/astra_audit.py, astra_validate.py, astra_compare.py   export audit, same-mask checkpoint comparison, design runs side by side
scripts/s7_sample_eval.py       free generation from trained s7 checkpoints: condition grid, simulator, pass/active/empty rates,
                                failure causes by ablation, stage-1 paths alone, sheets next to real validation sections;
                                --decode-mode/--decode-options; ship corridor and framed rates, solid share and texture
docs/ASTRA_RUN.md               record of the 2026-12-18 session by another agent (Kaggle runs, Hybrid, Flow) and its continuation
configs/generate_design_d1.json   the design generator on the a1 plan settings
configs/generate_trajectory_v1.json   slice 0
configs/generate_trajectory_s1.json   slice 1: whole songs (cube.placement = "trajectory")
```

- **Contract:** every rest-to-rest motif's window centre is at x(hit) exactly, every chain press within `chain_tolerance_units` (with `trajectory.grid` on: every press's window holds its hit at least `grid.margin_ms` inside both edges instead, the centre up to half a block off); the composed terrain passes `Course.check` (no overlaps, no floor or gap under its minimum width); only `playtest-ok` objects (block 1, spike 8, yellow pad 35); every cube stretch starts and ends on the ground.
- **`generate_level.py`:** `cube.placement == "trajectory"` builds a `TrajectoryGenerator` and validates the whole level with `validate_quick` (narrow search first); the report gains `trajectory` (per cube stretch: pieces, chains, free hits, repairs). Every other config dispatches and validates exactly as before.

### Planned (not built)

- `MusicTimeline`: beats (s), downbeats (s), accents/onsets (s, with strength), sections (start, end, label), intensity/energy curves (time, value), drops/peaks (s), tempo. See `docs/MUSIC_INTEGRATION.md`.
- `GameplayPlan`: ordered segments with time span, mode, speed, density target, intensity, required-input times.


## Time and space conventions

_Confirmed and written up at M1._ M0 values from gd-levelgen's 2.2081 code `[VERIFIED 2026-11-22 code read; physics provisional for 2.2091]`:
- **Grid:** 30 units per block.
- **Simulation:** 240 Hz steps.
- **x-speed:** 251.16 / 311.58 / 387.42 / 468.0 / 576.0 units/s for 0.5× / 1× / 2× / 3× / 4×.
- **Song time:** song time = level time + `kA13` (song offset, s).
- **Object time is not press time.** `extract.time_map` gives the moment the player's *centre* reaches an object's x. In real levels orbs, pads and portals match the music best about 80 ms earlier than that (the player's front edge touches first) `[VERIFIED 2026-11-26 RESEARCH §2.16]`. The generator avoids the issue by placing calibrated press points, not objects, on hits.

Generation works in **beat/time space**. x positions are computed only at export, by integrating through the speed portals (literature implication (b)).

## File formats

| Format | Shape | Where |
|---|---|---|
| Raw level string | `header;obj;obj;…;`, flat `key,value` lists | `LevelIR.to_text()` |
| Encoded level string | `urlsafe_base64(gzip(raw))` | `LevelIR.to_level_string()` |
| `.gdlvl` (native 2.209 import) | `urlsafe_base64(gzip(plist))`; `k4` = encoded level string. Keys we write: kCEK, k2, k4, k101, k13, k21, k80, k50 = 51, k48, k45/k8 (song), kI1–kI3, kI5, kI6. Variant "minimal" writes kCEK, k2, k4, k13, k21, k50, k48 (+ song) | `gdmaker.export.write_gdlvl` |
| Run manifest | JSON: run, created_utc, gdmaker_version, git_commit, game_version, config, seed, inputs (path + sha256), python, platform | `gdmaker.manifest.write_manifest` |
| Allow-list / default header | JSON configs, schemas `gdmaker.allowlist/1`, `gdmaker.header/1` | `configs/` |

Generated files go to `artifacts/` (exports) and `runs/` (experiments). Both are git-ignored.

## Decision records index

All M0 decisions are recorded in full in [RESEARCH.md §4](RESEARCH.md).

| ID | Decision | Affects |
|---|---|---|
| D-001 | PyTorch/heavy compute on Kaggle/Colab; local = numpy/librosa + MSVC-built simulator core | all |
| D-002 | Pin GD 2.2091 (Steam/Windows); simulator physics (2.2081) provisional until in-game parity | validate, generate |
| D-003 | Export via native `.gdlvl` import; `CCLocalLevels.dat` fallback | export |
| D-004 | Supplementary onset/downbeat step in the music adapter | music |
| D-005 | Wrap gd-levelgen's simulator; verdicts pass/fail/unknown; route check; no dual/mirror/solo/triggers | validate, generate |
| D-006 | Vendor gd-levelgen codec and 2.2081 object tables; M1 allow-list | ir |
| D-007 | Own gameplay-only tokenizer later | M4/M5 |
| D-008 | Song in-game: local file + unused `k45` ID with safety rails (provisional) | export |
| D-009 | Staged generation: planner placement → choice → validate/repair (provisional) | plan, generate |
| D-010 | "Playable (easy)" = simulator pass **and** easy-band limits (every required tap ≥ 100 ms, …) | validate, generate |
