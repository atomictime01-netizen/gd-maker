# ARCHITECTURE — system design

Status: **M1 in progress (2026-11-22).** The module map below is the target shape from SPEC §NFR-2.
- **Implemented:**
  - `gdmaker.ir` (IR, codec, taxonomy, checks, builder, comparison);
  - `gdmaker.export` (`.gdlvl`);
  - `gdmaker.sim` (simulator bridge);
  - `gdmaker.render` (debug PNG);
  - `gdmaker.manifest` (run manifests).
- **Not yet built:** the rest.

## Module map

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
| `gdmaker.playability` | Human timing windows: per required input, the widest survivable range of press times (ms) | M2 | built (tap modes only) |
| `gdmaker.boundaries` | Check a level against a band's limits (`configs/playability_<band>.json`): structure + timing | M2 | built (easy band) |
| `gdmaker.validate` | `validate(level_ir, band, expected_route) -> ValidationReport`: IR checks + search + replay (route, death) + band limits + metrics | M2 | built |
| `gdmaker.music` | sonora adapter: `result.json` → `MusicTimeline`; schema check; supplementary onsets/downbeats | M3 | built |
| `gdmaker.plan` | Music → plan: `PlanSegment`s (time span, mode cube/ship, stride, intensity, drop) | M3 | built |
| `gdmaker.generate` | Plan → `LevelIR`: calibrated obstacle templates placed so presses land on beats, ship corridors, per-segment validate-and-repair (`baseline.py`, `templates.py`) | M3 (learned: M5) | built (baseline) |
| `gdmaker.sync` | Music sync of a validated level: required taps vs beats (on-beat share, offsets) | M3 | built |
| `gdmaker.data` | Training data: level flags (`filters.py`), gameplay-only records with canonical objects and song-time mapping (`extract.py`); built by `scripts/build_dataset.py` from both yusp48 subsets. Song side: `scripts/m4_song_pilot.py` (lookups, download → `gdmaker.music.supplement.standalone` features → delete audio, level↔song alignment) | M4 | built (v1; song pilot run) |
| `gdmaker.api` | Local service (M7) | M7 |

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
validate(level, band="easy", expected_route=None, time_limit=900) -> ValidationReport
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
