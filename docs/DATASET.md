# DATASET — data card

Status: **M0 probe only; no training dataset built yet (M4).** Full evidence, commands and manifest: [research/datasets.md](research/datasets.md).

## 1. Sources

| Source | Revision | Status | Licence | Use |
|---|---|---|---|---|
| `yusp48/geometry-dash-levels` (Hugging Face) | `e85bb2c` | **Primary** | None stated | Research and training only. Never redistributed, never committed |
| `aqi-punks/geometry-dash-levels` | — | **Does not exist.** No user or org of that name on the Hub (authenticated and anonymous checks, 2026-11-22) | — | — |
| `kuzheren/*` (327-level set, 5k set, retro fork, tensor/tokenized sets) | various | Not used. Redundant or lossy. The retro-tokenized-v2 **dedup/split method** is worth copying | None, or self-declared over unlicensed data | Methods only |
| `EditorAI-Geode/editorai-training-data` | `70b50b3` | Not used | None | Weak supervision at most |
| `YLMJprojectadminister/GeometryDashEdition` | — | **Do not use** (unlicensed song audio) | None | — |

## 2. yusp48 subsets `[VERIFIED 2026-11-22 m0_dataset_probe.py]`

| | `2024_300k` | `2026_50k_rated` |
|---|---|---|
| Records | 330,925 | 53,183 |
| Size (full / `_nodata`) | ~43 GB / 273 MB | ~19 GB / 29 MB |
| Ordering | By likes, descending | Roughly by descending `level_id` (shard position ≈ era) |
| Rated | 12.2% | ≈100% (82.6% featured) |
| Era share | 2.1 53%, 2.0 28%, 1.7–1.9 14%, 2.2 4% | 2.1 50%, 2.2 35%, 2.0 8% |
| Platformer (`length == 5`) | 3,454 | 3,066 |

- **Overlap:** 39,888 of the 2026 level IDs (75%) are also in 2024. Together there are 344,220 unique levels.
- **No audio anywhere.** Levels reference songs only by ID (83–95% use custom songs).

### Schema differences (both verified on the full `_nodata` files)

- **2024:**
  - uses `level_name`, typed numbers, `difficulty_numerator`/`_denominator`;
  - has extra fields `password`, `extra_string`, `editor_time*`, `demon_difficulty`.
- **2026:**
  - uses `name`, numbers as strings (except `level_id`, an int), `difficulty_num`/`_den`;
  - `description` is base64;
  - has no `demon_difficulty`.

### Known data problems

- In 2024, `demon`, `auto`, `two_player`, `verified_coins` and `is_gauntlet` are **false for every record**. Demon status = `stars == 10`; demon tier = `demon_difficulty` where `stars == 10`.
- Metadata `objects` is 0 for almost all pre-2.1 levels and capped at 65,535. **Count objects after decoding.**
- `game_version` reflects the uploading client, not always the era: 47 levels have version ≤ 19 but ID > 60M.
- Upload dates are relative strings ("8 years"), measured from the scrape date.

## 3. Encoding

`level_string` = `urlsafe_base64(gzip(raw_level_text))` for all 7,399 decoded levels, including 146 from GD 1.0–1.6. There were 0 zlib, 0 plain-text and 0 decode errors. `[VERIFIED 2026-11-22 two full shards]`

## 4. Gameplay vs decoration

In a shard of 1,023 rated levels, **76% of objects are decoration**:
- solids 15%;
- hazards 3.7%;
- orbs, pads and portals together about 0.5%.

`[VERIFIED 2026-11-22]` The gameplay/decoration split for M4 uses the object table's types. Text and particle objects (914, 1586, 1700, 2065, 1615), which gd-levelgen labels as triggers, are overridden to decoration.

## 5. Simulator-friendliness (structural screen, not a pass rate)

Each tier is a stricter filter than the one before:
- **A:** no trigger the simulator doesn't run, no dual, not platformer.
- **A2:** like A, but unsupported triggers are allowed if they don't touch gameplay objects.
- **B:** the conservative estimate that gd-levelgen's simulator models the gameplay exactly.
- **C:** gameplay fully static.

Tier definitions: [research/datasets.md §7](research/datasets.md).

| Tier | 2026 rated shard (1,023) | 2024 shard (6,376) |
|---|---:|---:|
| A strict | 10.4% | 54.3% |
| A2 | 24.7% | 58.3% |
| **B conservative** | **12.5%** (featured 10.6%; 2.2-era only ~4%) | **45.7%** |
| C static gameplay | 1.8% | 36.0% |

- **Main blockers in rated levels:**
  - unsupported triggers acting on collidable groups (67%);
  - touch-triggered movers (52%);
  - logic triggers (35%);
  - **dual portals (29%)**.
- gd-levelgen's simulator code does **not** model dual mode, although its README says it does (`collide.py`, `gdsim.cpp`).
- These shares match gd-levelgen's reported 18% simulator completion on featured levels.

**Implication.** Rated 2.1/2.2 levels are mostly not simulator-friendly. A B-filtered, gameplay-only training corpus would be roughly 10–16% of rated levels (~6k from the 2026 subset `[ASSUMPTION — extrapolated from one mid-2.1 shard]`), plus a larger share of older and unrated 2024 levels. The real pass rate must be measured with the simulator at M2/M4.

## 6. Filters (draft for M4)

1. Exclude platformer (`length == 5`).
2. Deduplicate the two subsets on `level_id`. Group near-duplicates by `copied_id` and Jaccard similarity, and keep each group within one split (the kuzheren tokenized-v2 method).
3. Ignore metadata `objects`. Recount after decoding.
4. Keep tier B (or C for the strictest corpus). Strip decoration.
5. Split by creator / level ID so near-duplicates don't leak across splits.

## 7. Licence and ethics

- No licence is stated on any level dataset. They are other players' work.
- Use them for research and training only. Never commit, redistribute or surface level content or `password` fields.
- Song audio is copyrighted and is never stored from datasets.

## 8. Rebuild commands

M0 probe (from `gd-maker\`, project venv):
```text
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py fetch-meta
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py meta-stats
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py fetch-shards
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py scan-shards --workers 6
```
Full list and download manifest (sha256 per file): [research/datasets.md §10](research/datasets.md). The M4 build script replaces these.

## 9. Real levels vs our allow-list (M1)

Our generator allow-list is deliberately narrow: two solids (1, 40) and three spikes (8, 39, 103). Real levels mostly use other IDs with similar hitboxes, for example:
- solids 507, 94, 508, 468, 547, 579, 143, 583;
- hazards 61, 216, 1725, 218.

So only a few percent of real levels have *all* their gameplay inside the allow-list (1.9% of a 1,000-level random sample across both shards; 4.7% of the first 300 levels of the 2024 shard) `[VERIFIED 2026-11-22 scripts/m1_roundtrip_real.py]`.

For M4, map gameplay-equivalent objects (same category and hitbox) onto allow-listed ones instead of dropping those levels `[ASSUMPTION — check hitbox equality from the object table]`.

## 10. Playability study data (M2, 2026-11-22)

- **Extra downloads:** three more shards of `2026_50k_rated` (`levels-v2-00024`, `-00028`, `-00032`, about 500 MB each) were downloaded to `data/raw/yusp48/` at the same revision, for more easy levels.
  - Their sha256 values are in `runs/m2_playability_study/20261122-214408/manifest.json`.
  - Total local data is now about 3 GB.
- **Rated easy levels are scarce.** The four 2026 shards hold 57 easy (2★) and 155 normal (3★) non-platformer levels; the 2024 shard holds none.
- **Results:** RESEARCH.md §2.10.

## 11. Statistics still to compute (M4)

Mode mix, density, length and per-difficulty metrics on the filtered corpus; measured simulator pass rate on tier-B/C samples; one early (2.2-heavy) and one late (≤2.0) 2026 shard to test the shard ↔ era mapping.
