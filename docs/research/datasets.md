# Level datasets (M0 research spike)

Date: 2026-11-22. Scope: MASTER_PROMPT §3.2 — re-check `aqi-punks`, inspect `yusp48/geometry-dash-levels`
metadata, decode a sample of ~50 levels, estimate how much of the data gd-levelgen's simulator can model,
and survey the smaller alternatives. Everything here was produced by `scripts/m0_dataset_probe.py`
(reproduce commands and the download manifest are at the end).

**Labels.** `[VERIFIED 2026-11-22 <how>]` = I ran it or read it myself. `[REPORTED <source>]` = a README,
card or doc says so. `[ASSUMPTION]` = my hypothesis, with how to test it. When a label sits on a section or
table heading, it covers every number in that section or table.

**Data handling.** All downloads are under `gd-maker/data/` (git-ignored, checked with
`git check-ignore`). Nothing in this file reproduces level content. Level IDs are listed only so that the
sample can be found again.

---

## 1. Key findings

1. **`aqi-punks/geometry-dash-levels` still does not exist** for this account or anonymously. No user or
   org called `aqi-punks` exists on the Hub. `[VERIFIED 2026-11-22 HF API + MCP, §2]`
2. **yusp48 is usable, but its metadata has broken and capped fields.**
   - In `2024_300k`, `demon`, `auto`, `two_player`, `verified_coins` and `is_gauntlet` are `false` for all
     330,925 records, so demon status must come from `stars == 10`.
   - `objects` is `0` for almost every pre-2.1 level and is capped at 65,535 (in both subsets).
   `[VERIFIED 2026-11-22 meta-stats]`
3. **The encoding claim holds.** All 7,399 decoded levels (two full shards) are
   `urlsafe_base64(gzip(text))`. There were 0 zlib, 0 plain-text and 0 decode errors, including 146 levels
   from GD 1.0–1.6. `[VERIFIED 2026-11-22 scan-shards]`
4. **The two subsets overlap heavily.** 39,888 of the 53,183 `2026_50k_rated` level IDs (75%) are also in
   `2024_300k`. Together they hold 344,220 unique levels. `[VERIFIED 2026-11-22 meta-stats]`
5. **Few rated levels are fully simulator-friendly.** In a shard of 1,023 rated levels:
   - 12.5% pass the conservative screen (tier B, §7);
   - 1.8% have gameplay that is fully static (tier C);
   - **dual portals appear in 29% of rated levels** (and 34% of the 2024 shard), and gd-levelgen's simulator
     does not model dual mode, although its README says it does (§7.1).
   - Rotate triggers appear in 84% of rated levels. In most of them they move only decoration.
   `[VERIFIED 2026-11-22 scan-shards]`
6. **Gameplay is a small share of the objects.** In the rated shard, decoration is 76% of all objects. Solids
   are 15%, hazards 3.7%, and orbs, pads and portals together only about 0.5%. This matches gd-levelgen's own
   400-level sample. `[VERIFIED 2026-11-22 scan-shards; REPORTED gd-levelgen README]`

---

## 2. Sources checked

### 2.1 `aqi-punks/geometry-dash-levels` (the developer's original pointer)

| What I tried | Result |
|---|---|
| MCP `hub_repo_details` (authenticated as the developer's HF account), `repo_type=dataset` | "Dataset 'aqi-punks/geometry-dash-levels' not found" |
| MCP `hf_fs stat hf://datasets/aqi-punks/geometry-dash-levels` | `exists: false` |
| `huggingface_hub` `repo_info` (anonymous) for dataset, model and space | `RepositoryNotFoundError` (401) for all three |
| `list_datasets`, `list_models` and `list_spaces` with `author="aqi-punks"` | empty |
| `/api/users/aqi-punks/overview` and `/api/organizations/aqi-punks/overview` | 404 for both, so the namespace does not exist |
| Dataset search for `aqi-punks` and `aqi` (filtered for geom/gd/dash/level), and MCP search for `aqi-punks` | nothing relevant |
| Web page `huggingface.co/datasets/aqi-punks/geometry-dash-levels` (WebFetch) | 401. The Hub answers 401 rather than 404 for missing repos when the request is anonymous. |

All rows are `[VERIFIED 2026-11-22 m0_dataset_probe.py aqi-check + MCP]`.

**Conclusion:** the repo is either private and not shared, or it never existed under that name. Treat it as
unavailable. The developer may have meant `yusp48/geometry-dash-levels`, which has exactly that repo name
`[ASSUMPTION — ask the developer]`.

### 2.2 Other Geometry Dash datasets on the Hub

These searches were run: `geometry` filtered to names containing `dash`, `geometry dash`, `geometrydash`,
`gd-level`, `gdlevel` and `gd_level`. They found the following repos, all evaluated in §8:

- `yusp48/geometry-dash-levels`
- `kuzheren/{geometry-dash-levels, geometry-dash-dataset-5k, geometry-dash-retro-levels, geometry-dash-levels-tensors, geometry-dash-levels-tensors-2, geometry-dash-retro-tokenized-v2}`
- `EditorAI-Geode/editorai-training-data` (found by name; it does not match the keyword searches)
- `moferryt/gd_prompt_to_level`
- `Leafly/GD_Level`
- `Realluke/geometry-dash-images`
- `Moggerd/GeometryDash`
- `YLMJprojectadminister/GeometryDashEdition`
- `Dagton/geometrydashbreeze`

`[VERIFIED 2026-11-22 HF API + MCP search]`

---

## 3. `yusp48/geometry-dash-levels`: files, card, licence

The repo is at revision `e85bb2c726853700104b912b1c46db92cdd365f8` (lastModified 2026-02-17). It is public
and not gated. `[VERIFIED 2026-11-22 HF API dataset_info]`

| Group | Files | Total | Per file |
|---|---:|---:|---|
| `2024_300k/levels-v1-000NN.jsonl` | 66 | 43.32 GB | 229–712 MB, median 676 MB |
| `2026_50k_rated/levels-v2-000NN.jsonl` | 39 | 19.15 GB | 136–557 MB, median 500 MB |
| `2024_300k_nodata/2024_300k_nodata.jsonl` | 1 | 272,938,598 B | — |
| `2026_50k_rated_nodata/2026_50k_rated_nodata.jsonl` | 1 | 29,191,564 B | — |
| `README.md`, `.gitattributes` | 2 | 2,176 B + 16,440 B | — |

The whole repo is about 62.8 GB. Per-file sizes and LFS sha256 values are in `data/stats/m0_files.json`.
`[VERIFIED 2026-11-22 m0_dataset_probe.py files]`

**Card and README:**
- The card metadata has only `size_categories`, `pretty_name` and `tags`. It has **no `license` key**.
  `[VERIFIED 2026-11-22 HF API card_data]`
- The README has no licence text. It describes the four subsets and the encoding
  `urlsafe_base64(gzip(raw_level_string_utf8))`, and it notes "Passwords are not decoded".
  `[VERIFIED 2026-11-22 read README.md]`
- The README says `2024_300k` is "sorted by the number of likes" and that `2026_50k_rated` was "scraped …
  in February 2026". `[REPORTED yusp48 README]`
- The README's counts (330,925 and 53,183) match the data `[VERIFIED meta-stats]`. Its shard sizes
  (~660 MB and ~500 MB) match too `[VERIFIED files]`.

**Licence status: none stated.** The levels are other players' work. Use them for research and training only,
and never redistribute them (CLAUDE.md). The `password` field in `2024_300k` holds level copy passwords
(encoded). Never surface it or use it.

---

## 4. Schema of both subsets

Each shard record is the `_nodata` record plus a `level_string` field. The first record of a 2026 shard has
26 keys, and the first record of a 2024 shard has 35. `[VERIFIED 2026-11-22 read first shard records]`

The table below covers all records of each `_nodata` file. "Always X" means every one of the N records has
that value. `[VERIFIED 2026-11-22 meta-stats + ad-hoc value counts]`

| Field (common meaning) | `2024_300k` (N = 330,925) | `2026_50k_rated` (N = 53,183) | Notes |
|---|---|---|---|
| level ID | `level_id` int | `level_id` **int** | the only typed number in 2026 |
| name | `level_name` str | `name` str | renamed |
| description | `description` str (75,487 empty), mostly plain text | `description` str, **base64** (51,482 of 51,492 non-empty values decode as UTF-8) | 2024 is not consistently base64 |
| version | `version` int | `version` str | |
| player ID | `player_id` int | `player_id` str | |
| downloads, likes | int | str | likes can be negative |
| stars | int | str | |
| difficulty | `difficulty_numerator`, `difficulty_denominator` int | `difficulty_num`, `difficulty_den` str | renamed |
| demon | `demon` bool, **always false** | `demon` str, `""` or `"1"` (9,677 are `"1"`) | broken in 2024 |
| auto | `auto` bool, **always false** | `auto` str, `""` or `"1"` (695) | broken in 2024 |
| game version | `game_version` int | `game_version` str | |
| coins | int | str | |
| verified coins | `verified_coins` bool, **always false** | str `"0"`/`"1"` | broken in 2024 |
| feature score | int | str | featured if > 0 |
| epic | int | str | 0–3 |
| objects | int | str | 0 or 65535 often (§5) |
| length | int | str | 0–4, plus 5 for platformer |
| two player | `two_player` bool, **always false** | str `"0"`/`"1"` (872) | broken in 2024 |
| songs | `custom_song_id`, `official_song` int | same names, str | |
| copied ID | int (1 null) | str | |
| upload/update date | str, **relative** ("8 years"); 1 null | str, relative ("2 years") | relative to the scrape date |
| only in 2024 | `password` str, `extra_string` str, `stars_requested`, `demon_difficulty`, `editor_time`, `editor_time_copies` int, `is_gauntlet` bool (**always false**), `low_detail_mode` and `daily_number` (**always null**) | — | |

### Briefing claims (MASTER_PROMPT §3.2), checked against the data

- "`2024_300k` uses `level_name`, typed numbers, and includes `password`, `extra_string` and `editor_time`" —
  **confirmed**. `[VERIFIED]`
- "`2026_50k_rated` uses `name`, string-typed numbers and base64 `description`" — **confirmed**, except that
  `level_id` is an int. `[VERIFIED]`
- "Both carry `level_id`, `stars`, `difficulty_*`, `demon`, `epic`, …" — **confirmed, with three caveats:**
  1. The difficulty field names differ between the subsets.
  2. The 2024 `demon` field is present but useless.
  3. 2026 has no `demon_difficulty`.

  `[VERIFIED]`
- The 2024 `demon_difficulty` is just a remap of the difficulty numerator, for every level: 10→3, 20→4,
  30→0, 40→5, 50→6 `[VERIFIED]`. GDDocs gives these values as 3 easy, 4 medium, 0 hard, 5 insane and
  6 extreme demon, adding that they "can also indicate the difficulty non-demons had before rating"
  `[REPORTED GDDocs level.md, key 43]`. So the demon tier of a 2024 level = `demon_difficulty` where
  `stars == 10`.

---

## 5. Metadata statistics (`_nodata` subsets)

All numbers in this section: `[VERIFIED 2026-11-22 m0_dataset_probe.py meta-stats]` (full output in
`data/stats/m0_meta_stats.json`). Field meanings are from GDDocs `[REPORTED GDDocs
docs/resources/server/level.md, fetched 2026-11-22]`:
- `game_version`: 1–7 = 1.0–1.6, 10 = 1.7, otherwise the version × 10;
- difficulty numerator: 10/20/30/40/50 = easy/normal/hard/harder/insane;
- `epic`: 0 none, 1 epic, 2 legendary, 3 mythic;
- `objects`: "caps at 65535".

`length` 5 = platformer comes from gd-levelgen `gdgen/store.py` ("0 tiny .. 4 XL, 5 platformer"). GDDocs only
documents 0–4. `[REPORTED gd-levelgen store.py]`

| Statistic | `2024_300k` | `2026_50k_rated` |
|---|---|---|
| Records | 330,925 | 53,183 |
| `game_version` counts | 0:3, 1:3, 3:4, 4:7, 5:31, 6:74, 7:6,319, 10:2,682, 11:103, 18:2,948, 19:40,419, 20:91,915, 21:174,366, 22:12,051 | 1:1, 5:6, 6:7, 7:886, 10:478, 11:8, 18:513, 19:1,958, 20:4,355, 21:26,438, 22:18,533 |
| Era share | 2.1 52.7%, 2.0 27.8%, 1.7–1.9 13.9%, 2.2 3.6%, ≤1.6 1.9% | 2.1 49.7%, **2.2 34.8%**, 2.0 8.2%, 1.7–1.9 5.6%, ≤1.6 1.7% |
| Rated (stars > 0) | 40,341 (12.2%) | 53,181 (≈100%) |
| Stars 1…10 | 661, 670, 1,795, 3,812, 6,857, 7,852, 5,650, 3,869, 1,774, 7,401 | 695, 690, 2,113, 4,667, 8,804, 10,440, 7,837, 5,616, 2,642, 9,677 |
| Difficulty numerator | −10:570, 0:5, 10:2,898, 20:25,195, 30:92,461, 40:166,402, 50:43,394 | −10:616, 10:3,259, 20:4,670, 30:15,241, 40:19,649, 50:9,748 |
| Demon | `demon` field always false; stars == 10: **7,401** | `demon == "1"`: 9,677 (= stars 10) |
| Demon tiers (stars 10) | easy 1,900 · medium 2,102 · hard 1,439 · insane 1,040 · extreme 920 | numerator 10/20/30/40/50: 2,489 / 2,556 / 1,770 / 1,370 / 1,492 |
| Auto | field always false; stars 1 with numerator −10: 570 | `auto == "1"`: 695 (= stars 1) |
| Featured (`feature_score` > 0) | 34,590 (10.5%) | 43,932 (82.6%) |
| Epic / legendary / mythic | 4,146 / 11 / 1 | 4,895 / 162 / 21 |
| Length tiny/short/medium/long/XL/**platformer** | 58,182 / 61,021 / 33,697 / 149,623 / 24,946 / **3,454** (+2 invalid: 69, 127) | 11 / 15 / 3,005 / 44,455 / 2,630 / **3,066** (+1 invalid: 127) |
| `objects` = 0 (not recorded) | 155,180 (46.9%): 6,439/6,441 of ≤1.6, 46,115/46,152 of 1.7–1.9, 90,947/91,915 of 2.0, 10,922 of 2.1, 757 of 2.2 | 9,205 (17.3%): 899/900 ≤1.6, 2,926/2,957 1.7–1.9, 4,348/4,355 2.0 |
| `objects` = 65,535 (cap) | 13,602 | 6,172 (11.6%) |
| `objects` quantiles (where > 0): p10 / p25 / p50 / p75 / p90 | 250 / 984 / 9,669 / 30,962 / 57,233 | 11,179 / 18,865 / 30,868 / 49,162 / 65,535 (cap) |
| Custom song (`custom_song_id` > 0) | 275,193 (83.2%); 19,246 distinct IDs; 1,570 with ID ≥ 10,000,000 | 50,282 (94.5%); 13,101 distinct; 3,374 with ID ≥ 10,000,000 |
| Official song only | 55,732 | 2,901 |
| Two-player | field always false | 872 |
| Upload age (relative strings) | p50 7 y; mostly 6–8 y (2016–2018 if measured from 2024) | p50 4 y; `<1y` 6,094 … 12 y 670 |
| Likes p50 / downloads p50 | 255 / 5,471 | 3,287 / 37,950 |
| File order | strictly by likes, descending; ends with negative likes (min −69,298) `[VERIFIED all pairs]` | roughly by descending `level_id` after the first ~5,000 records (median ID 71M, then 123M, 110M, 99M … 1.6M per 5,000-record block) |

**Song IDs:** I have not checked whether custom-song IDs ≥ 10,000,000 are the 2.2 music library rather than
Newgrounds `[ASSUMPTION — test against GDDocs/song endpoints before relying on it]`. No audio is in the
dataset: levels reference songs only by ID `[VERIFIED schema]`.

**Era vs `game_version`:** 21 levels in `2026_50k_rated` (and 26 in `2024_300k`) have `game_version` ≤ 19
but `level_id` > 60M. So `game_version` reflects the client that uploaded the level, not always the era.
`[VERIFIED counts; interpretation ASSUMPTION]`

**Shard order (useful for era-targeted downloads):** the `_nodata` file is the shards concatenated in order.
Shard `levels-v2-00020` is exactly the contiguous `_nodata` positions 26,011–27,033 (level IDs
78.4M–80.7M). To get a given era from 2026, pick shards by position. In 2024 every shard is a likes band with
mixed eras. `[VERIFIED for shard 00020; other shards ASSUMPTION — confirm with a second shard]`

---

## 6. Decoded shards and the 50-level sample

### 6.1 What was decoded

- `2026_50k_rated/levels-v2-00020.jsonl`: 500.9 MB, **1,023 levels**, all rated. 91% are 2.1, 9% 2.2 and 3
  are 1.9. 837 are featured.
- `2024_300k/levels-v1-00033.jsonl`: 685.8 MB, **6,376 levels**. A mid-likes band, 98% unrated. 2.1 50%,
  2.0 30%, 1.7–1.9 14%, 2.2 3%, ≤1.6 2%; 59 platformer.

All 7,399 levels in both shards were decoded and measured. They took about 2 minutes with 6 worker processes.
The 50-level table (§6.4) is a seeded stratified sample of these. `[VERIFIED 2026-11-22 scan-shards / sample]`

**Limitation:** the 2026 shard is a mid-2.1 ID band. 2.0 and ≤1.6 rated levels are therefore covered only by
the 2024 shard, and 2.2 by 91 + 203 levels.

### 6.2 Encoding and parsing `[VERIFIED 2026-11-22 scan-shards + encoding check]`

- **7,399 / 7,399** strings decode as base64 → gzip (magic `1f 8b`). There were 0 zlib, 0 plain-text and 0
  decode errors.
- All strings use the url-safe alphabet: `-` and `_` are present, and there is no `+` or `/`.
- Trailing `=` padding is present in 695/1,023 (2026) and 4,245/6,376 (2024) strings, so decoders must add
  missing padding. gd-levelgen's `_b64decode` does this.
- The gzip header's mtime field is 0 in 1,022/1,023 strings from 2026, but set in all 2024 strings. The two
  subsets were encoded by different tools `[VERIFIED bytes; "re-encoded by the dataset author" is an ASSUMPTION]`.
- **Old levels arrive gzip-wrapped too.** gd-levelgen's zlib and plain-text paths were not exercised by this
  data.
- Codec used: `gdgen.levelstring.level_text` (MIT, commit 9496709), which handles gzip, zlib and plain text.
- In every one of the 134.0M objects parsed (47.3M from 2026, 86.7M from 2024), key `1` (object ID) was
  the first key.
- Metadata `objects` against the decoded count:

  | | 2026 (1,023) | 2024 (6,376) |
  |---|---:|---:|
  | equal | 233 | 1,572 |
  | within 1% or 10 objects | 589 | 1,331 |
  | capped at 65,535 | 177 | 224 |
  | 0 (not recorded) | 23 | 3,218 |
  | other differences | 1 | 31 |

  Decoded counts go far past the cap: the 2026 p99 is 218,384 and the maximum is 423,996; the 2024 maximum is
  616,001. **Never filter on metadata `objects`; count objects after decoding.**
- Seven levels in the 2024 shard have zero objects.
- Five 2024 levels place an object at x = 1.1×10⁷ … 10¹⁸. They are excluded from length statistics.
- Header keys:
  - `kA2`, `kA3`, `kA4`, `kA6` and `kA7` are present in all 2026 levels and in 6,229/6,376 of the 2024
    levels. The other 147 are 1.x-style headers (`kA1`, `kS1`–`kS6` …).
  - `kS38` (the colour-string format used from 2.0 `[ASSUMPTION]`) is missing in 1,069 of the 2024 levels
    and 4 of the 2026 levels.
  - The 2.2-era block `kA19`–`kA44` is present in 201 (2024) and 90 (2026) levels.

### 6.3 Object categories, start state, portals, triggers, length

**Method:** the object category comes from gd-levelgen's object table `gdgen/data/objects_2.2081.json`. The
table's `type` field is mapped to coarse categories by `gdgen.objects.category_of`:
- solid/slope;
- hazard;
- orb, pad;
- `portal_mode`, `portal_gravity`, `portal_mirror`, `portal_size`, `portal_dual`, teleport, speed;
- trigger (type `Modifier`, or an editor frame starting `edit_e`);
- collectible, deco.

**One override:** `category_of` also labels as "trigger" 5 IDs that the table itself types as `Decoration`:
914 (text), 1586/1700/2065 (particles) and 1615 (counter label). This probe counts them as deco.
`[VERIFIED 2026-11-22 read objects.py + table]`

| | 2026 shard (rated) | 2024 shard (mostly unrated) |
|---|---|---|
| Object share (all objects) | deco 76.2%, solid 15.1%, trigger 3.8%, hazard 3.7%, slope 0.8%, pad 0.13%, orb 0.10%, all portal kinds 0.24% | deco 63.2%, solid 21.5%, hazard 6.1%, trigger 4.0%, slope 2.1%, orb 0.73%, pad 0.65%, portals 1.1%, coins 0.36%, unknown 0.28% |
| Objects per level, p10 / p50 / p90 | 17,238 / 36,976 / 80,581 | 268 / 3,759 / 34,754 |
| Start mode (`kA2`) | cube 853, ship 85, ball 44, robot 18, spider 10, ufo 9, wave 4 | cube 4,494, ship 786, wave 572, robot 163, ufo 147, ball 121, spider 92, swing 1 |
| Start speed (`kA4`) | 1× 494, **0.5× 440**, 2× 49, 3× 22, 4× 18 | 1× 3,833, 0.5× 1,845, 3× 346, 2× 213, 4× 139 |
| Length, x units (max x of gameplay objects), p10 / p50 / p90 | 17,325 / 23,085 / 34,005 | 1,875 / 16,493 / 36,983 |
| Estimated duration, s, p10 / p50 / p90 | 58.7 / 64.1 / 91.0 | 5.8 / 51.0 / 102.1 |
| Levels with ≥ 1 trigger | 1,021 (99.8%) | 5,322 (83.5%) |
| Most common triggers (levels) | alpha 1007 (1,001), move 901 (997), colour 899 (988), pulse 1006 (958), toggle 1049 (865), **rotate 1346 (861)**, hide-player 1612 (597), spawn 1268 (591) | alpha 1007 (3,395), move 901 (3,322), colour 899 (2,917), old colour 29 (2,253), pulse 1006 (1,995), toggle 1049 (1,872), rotate 1346 (1,223) |
| Unknown object IDs (not in the 2.2081 table) | 104, 221, 717, 718, 743 (≤ 4 levels each) | 221 (497 levels), 717 (411), 718 (390), 743 (359), 104 (212) |

Notes on the table:
- **Header meanings** come from gd-levelgen `gdgen/sim/level.py` `build_level()`:
  - `kA2` → `HEADER_GAMEMODES = [cube, ship, ball, ufo, wave, robot, spider, swing]`;
  - `kA4` → `HEADER_SPEEDS = [0.9, 0.7, 1.1, 1.3, 1.6]` (normal, slow, fast, faster, fastest);
  - `kA3` mini, `kA8` dual, `kA11` upside-down.

  `[REPORTED gd-levelgen level.py, read 2026-11-22]`
- **The 5 unknown IDs** are probably legacy colour triggers that were removed from the 2.2081 table
  `[ASSUMPTION — check against GDDocs object list]`. The simulator ignores them because their category is
  "unknown", which is not collidable.
- **Duration** integrates the speed portals (IDs 200/201/202/203/1334 → speeds 0.7/0.9/1.1/1.3/1.6, from
  `level.py`) over x, using x speed = `x_step(speed) × 240` from `gdgen/sim/triggers.py`. It ignores portals
  that are spawn- or touch-triggered.

  **Check:** grouped by metadata `length` class, the 2024 medians are 6.0 / 14.4 / 37.2 / 70.5 / 147.6 s for
  tiny…XL, and the 2026 medians are 50.8 / 64.2 / 134.6 s for medium/long/XL. They fall inside the commonly
  cited class bounds of 10 / 30 / 60 / 120 s `[ASSUMPTION about the bounds; the agreement is VERIFIED]`. This
  supports the `kA4` mapping and the x-speed constants. Splitting by start speed shows no
  inflated durations for the 0.5×-start levels, so the large 0.5× count looks real.

**Portal usage.** Number of 2026-shard levels (out of 1,023) that contain each portal:

| Portal (ID) | Levels |
|---|---:|
| blue gravity (10) | 963 |
| cube (12) | 941 |
| ship (13) | 933 |
| yellow gravity (11) | 931 |
| ball (47) | 843 |
| 1× (201) | 810 |
| ufo (111) | 810 |
| normal size (99) | 787 |
| 2× (202) | 785 |
| mini (101) | 768 |
| teleport (747) | 762 |
| 0.5× (200) | 675 |
| wave (660) | 661 |
| 3× (203) | 635 |
| spider (1331) | 633 |
| robot (745) | 568 |
| 4× (1334) | 407 |
| **dual (286)** | **283** |
| solo (287) | 276 |
| mirror (45 / 46) | 62 / 54 |
| swing (1933) | 0 |

`[VERIFIED 2026-11-22 scan-shards]`

In the 2024 shard the order is similar. Dual (286) is in 1,965/6,376 levels, swing in 26 and the gravity
toggle portal (2926) in 11.

### 6.4 Stratified sample: 50 levels

The sample has 25 levels per shard, chosen round-robin over (era × difficulty) strata with seed 0.
`[VERIFIED 2026-11-22 m0_dataset_probe.py sample --n 50 --seed 0]`

How to read the columns:
- **Shares** are percentages of all objects in the level.
- **start** is `kA2` mode / `kA4` speed (plus mini).
- **other portal IDs** lists the non-mode portals: 10/11/2926 gravity, 45/46 mirror, 99/101 size,
  200–203/1334 speed, 286/287 dual/solo, 747/2902 teleport.
- **A/A2/B/C** are the simulator-friendliness tiers (§7).

The sample is stratified on purpose, so its tier shares are **not** population estimates. Use §7 for those.

| # | set | level_id | gv (era) | difficulty | feat | objects | solid/haz/orb/pad/portal/trig/deco % | start | mode portals | other portal IDs | trigger IDs | len x | est. s | A/A2/B/C |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2024 | 244090 | 7 (1.0-1.6) | hard-harder(4-7*) | 0 | 3,588 | 65/28/0.2/1/1/0.3/3 | cube/1x | ball,cube,ship,ufo | 10,11,45,46,99,101 | 29,32 | 29,745 | 95.5 | 1/1/1/1 |
| 2 | 2024 | 147251 | 7 (1.0-1.6) | insane(8-9*) | 1 | 2,663 | 41/40/1/2/0.6/3/13 | cube/1x | ball,cube,ship | 10,11,45,46,99,101 | 23,24,25,26,28,29,30,32,33,56,58 | 25,965 | 83.3 | 1/1/1/1 |
| 3 | 2024 | 262371 | 7 (1.0-1.6) | unrated | 0 | 478 | 98/0.2/0/0/0.2/0/1 | cube/1x | ship | - | - | 3,735 | 12.0 | 1/1/1/1 |
| 4 | 2024 | 131552 | 10 (1.7-1.9) | demon | 1 | 5,992 | 40/28/1/1/1/1/26 | cube/1x | ball,cube,ship,ufo | 10,11,45,46,99,101,200,201,202 | 22,23,24,25,26,27,28,29,30,32,33,56,57,58,59 | 26,985 | 85.6 | 1/1/1/1 |
| 5 | 2024 | 7221097 | 19 (1.7-1.9) | hard-harder(4-7*) | 0 | 21,797 | 15/6/0.2/0.1/0.2/1/76 | cube/1x | ball,cube,ship,ufo,wave | 10,11,45,46,99,101,200,201,202,203 | 22,23,24,25,26,27,28,29,30,32,56,57,58,59,744 | 21,795 | 66.5 | 1/1/1/1 |
| 6 | 2024 | 2331040 | 18 (1.7-1.9) | insane(8-9*) | 1 | 5,836 | 25/22/0.6/0.1/0.9/0.5/50 | ball/0.5x | ball,cube,ship | 10,11,45,46,99,101,200,201,202 | 29,30,32,105 | 21,149 | 68.2 | 1/1/1/1 |
| 7 | 2024 | 10338112 | 19 (1.7-1.9) | unrated | 0 | 492 | 57/5/0/0.2/0/0/32 | cube/1x | - | - | - | 1,656 | 5.3 | 1/1/1/1 |
| 8 | 2024 | 21229558 | 20 (2.0) | insane(8-9*) | 0 | 15,359 | 24/8/0.4/0.1/0.5/4/62 | cube/1x | ball,cube,ship,wave | 10,11,46,99,101,200,201,202,203,286,287 | 22,24,25,26,29,30,56,58,59,105,744,899,915,1006,1007 | 29,925 | 82.6 | 0/0/0/0 |
| 9 | 2024 | 11514182 | 20 (2.0) | unrated | 0 | 1,056 | 44/47/0/1/1/0/6 | cube/1x | ball,cube,robot,ship | 10,11,747 | - | 15,615 | 50.1 | 1/1/1/1 |
| 10 | 2024 | 72828091 | 21 (2.1) | demon | 0 | 64,031 | 36/1/0.1/0/0.2/2/60 | cube/0.5x | ball,cube,ship,ufo | 10,11,99,101,200,201,202,203,286,287 | 29,105,744,899,901,1006,1007,1049 | 20,505 | 53.4 | 0/0/0/0 |
| 11 | 2024 | 86900073 | 21 (2.1) | hard-harder(4-7*) | 0 | 63,963 | 18/3/0.1/0/0.1/7/71 | cube/0.5x | ball,cube,robot,ship,spider,ufo,wave | 10,11,99,101,200,201,202,203,286,287,747,1334 | 899,901,1006,1007,1049,1346,1612,1613 | 34,395 | 77.8 | 0/0/0/0 |
| 12 | 2024 | 82376064 | 21 (2.1) | insane(8-9*) | 1 | 74,491 | 3/1/0.1/0/0.1/4/92 | cube/1x/mini | ball,cube,robot,ship,spider,ufo,wave | 10,11,99,101,200,201,202,203,286,287,747,1334 | 899,901,1006,1007,1049,1268,1346,1520,1595,1611,1612,1613,1616 | 36,523 | 91.4 | 0/0/0/0 |
| 13 | 2024 | 68148676 | 21 (2.1) | unrated | 0 | 4,866 | 15/8/0.1/0/0.3/0.7/75 | cube/2x | robot,ship,spider,wave | 10,101,200 | 901,1007,1049,1815,1816 | 4,169 | 15.6 | 1/1/0/0 |
| 14 | 2024 | 99256922 | 22 (2.2) | hard-harder(4-7*) | 0 | 54,902 | 21/2/0/0/0.1/2/76 | cube/0.5x/mini | ball,cube,ship,ufo | 10,11,99,101,200,201,202,747 | 26,899,901,1006,1007,1049,1268,1346,1612,1613,1616,1819,1913 | 15,195 | 60.1 | 0/0/0/0 |
| 15 | 2024 | 93714393 | 22 (2.2) | insane(8-9*) | 0 | 32,038 | 13/8/0.2/0.2/0.4/8/70 | ball/0.5x | ball,cube,ship,spider,ufo,wave | 10,11,99,101,200,201,202,203,286,287,747,1334 | 22,27,28,32,33,58,59,899,901,1006,1007,1049,1268,1346,1520,1611,1612,1613,1616,1812,1814 | 21,035 | 62.7 | 0/0/0/0 |
| 16 | 2024 | 63482767 | 22 (2.2) | unrated | 0 | 1,297 | 3/2/0/0/0/37/58 | wave/0.5x | - | - | 899,901,1007,1049,1268,1346,1347,1520,1612,1613,1819,2921,3602 | 3,735 | 14.9 | 0/1/1/0 |
| 17 | 2024 | 127774 | 7 (1.0-1.6) | insane(8-9*) | 1 | 2,168 | 44/36/2/2/5/0.5/11 | cube/1x | ball,cube,ship | 10,11,45,46,99,101 | 29,30 | 29,325 | 94.1 | 1/1/1/1 |
| 18 | 2024 | 791305 | 7 (1.0-1.6) | unrated | 0 | 8,000 | 0/0/66/0/34/0/0 | cube/1x | ball,cube,ship,ufo | 10,11,45,46,99,101 | - | 10,725 | 34.4 | 1/1/1/1 |
| 19 | 2024 | 3404827 | 19 (1.7-1.9) | hard-harder(4-7*) | 0 | 13,705 | 26/9/0.3/0/0.4/2/61 | cube/1x | ball,cube,ship,ufo,wave | 10,11,99,101,200,201,202,286,287 | 29,30,32,105,744 | 24,153 | 79.6 | 0/0/0/0 |
| 20 | 2024 | 9535894 | 19 (1.7-1.9) | unrated | 0 | 10,353 | 37/0.8/0/4/2/0.2/45 | cube/1x | ball,cube,ship,ufo,wave | 10,11,45,46,99,101,200,202,203,286,287 | 29,105 | 20,925 | 51.6 | 0/0/0/0 |
| 21 | 2024 | 21596880 | 20 (2.0) | unrated | 0 | 7,319 | 58/7/0/0.1/0.4/28/7 | cube/1x | wave | 10,11,99,101,200,203,286,287,747 | 29,899,1007 | 14,265 | 33.2 | 0/0/0/0 |
| 22 | 2024 | 81573217 | 21 (2.1) | demon | 0 | 62,490 | 21/3/0.1/0.1/0.4/5/70 | cube/1x/mini | ball,cube,robot,ship,spider,ufo,wave | 10,11,99,101,200,201,202,203,286,287,747,1334 | 899,901,1006,1007,1049,1346,1595,1612,1613,1616,1814,1819 | 33,172 | 74.6 | 0/0/0/0 |
| 23 | 2024 | 47595551 | 21 (2.1) | hard-harder(4-7*) | 1 | 144,396 | 7/1/0/0/0.1/0.4/91 | ship/0.5x | ball,cube,robot,ship,spider,wave | 10,11,99,101,200,201,202,203,747,1334 | 899,901,1006,1007,1049,1346,1612,1613 | 20,408 | 68.0 | 0/0/0/0 |
| 24 | 2024 | 57186520 | 21 (2.1) | insane(8-9*) | 1 | 58,146 | 6/7/0.1/0.2/0.2/1/86 | ship/0.5x | ball,cube,ship,spider,ufo,wave | 10,11,99,101,200,201,202,203,286,287,747,1334 | 899,901,1006,1007,1049,1346,1616,1811 | 23,265 | 69.3 | 0/0/0/0 |
| 25 | 2024 | 41716673 | 21 (2.1) | unrated | 0 | 14,685 | 11/7/0.1/0.2/0.3/5/76 | cube/0.5x/mini | ball,cube,robot,ship,ufo,wave | 10,11,99,200,201,202,286,287,747 | 899,901,1007 | 25,890 | 84.2 | 0/0/0/0 |
| 26 | 2026 | 80271791 | 19 (1.7-1.9) | hard-harder(4-7*) | 1 | 18,180 | 26/7/0.1/0.1/0.2/4/58 | cube/1x | ball,cube,ship,ufo,wave | 10,11,200,201,202,203 | 25,29,30,32,56,57,58,59,105 | 23,900 | 63.5 | 1/1/1/1 |
| 27 | 2026 | 79764866 | 19 (1.7-1.9) | insane(8-9*) | 0 | 37,072 | 13/4/0/0/0.1/1/81 | cube/1x | cube,ufo | 10,11,99,101,200,201,202,203 | 22,23,24,25,26,27,29,32,56,57,58,59,105,744 | 20,048 | 61.1 | 1/1/1/1 |
| 28 | 2026 | 78986556 | 21 (2.1) | auto-normal(1-3*) | 1 | 40,148 | 18/3/0/0/0.1/4/74 | cube/0.5x | ball,ship,ufo | 10,11,99,101,201 | 899,901,1006,1007,1049,1268,1346,1520,1612,1616,1819 | 20,175 | 69.4 | 0/0/0/0 |
| 29 | 2026 | 80096067 | 21 (2.1) | demon | 1 | 40,222 | 25/6/0.1/0/0.5/3/65 | cube/1x | ball,cube,robot,ship,spider,ufo,wave | 10,11,45,46,99,101,200,201,202,203,286,287,747,1334 | 22,23,24,25,26,27,32,33,56,57,58,59,899,901,1006,1007,1049,1268,1346,1595,1616,1812,1814,1819 | 35,249 | 81.8 | 0/0/0/0 |
| 30 | 2026 | 80236612 | 21 (2.1) | hard-harder(4-7*) | 1 | 37,081 | 26/2/0/0.2/0.4/10/62 | cube/0.5x | ball,ship,spider,ufo,wave | 10,11,45,46,99,101,200,201,202,203,747 | 23,24,25,26,56,57,899,901,1006,1007,1049,1268,1346,1616,1819 | 21,435 | 60.2 | 0/0/0/0 |
| 31 | 2026 | 79705927 | 21 (2.1) | insane(8-9*) | 1 | 50,769 | 100/0/0/0/0/0/0 | cube/1x | - | - | - | 19,185 | 61.6 | 1/1/1/1 |
| 32 | 2026 | 79742441 | 22 (2.2) | auto-normal(1-3*) | 1 | 208,088 | 0/0/0/0/0/2/98 | ship/0.5x | - | - | 899,901,1006,1007,1049,1268,1346,1347,1595,1611,1612,1616,1812,1815,1816,1817,1819,1914,2899,3016 | 82,665 | 329.1 | 0/0/0/0 |
| 33 | 2026 | 80146646 | 22 (2.2) | demon | 0 | 70,138 | 32/5/0.2/0/0.1/1/62 | cube/1x | ball,cube,ship,ufo | 10,11,45,99,101 | 27,28,29,30,105,744,899,915 | 20,685 | 66.4 | 1/1/1/1 |
| 34 | 2026 | 79885309 | 22 (2.2) | hard-harder(4-7*) | 1 | 30,792 | 15/2/0.1/4/0.6/4/75 | cube/0.5x | cube,ship,spider,ufo,wave | 10,11,45,46,99,101,200,201,202,203,747 | 55,899,901,1006,1007,1268,1346,1520,1612,1613,1616,1819 | 20,415 | 50.3 | 0/0/0/0 |
| 35 | 2026 | 79448789 | 22 (2.2) | insane(8-9*) | 1 | 47,698 | 10/2/0.1/0.3/0.3/5/82 | cube/1x | ball,cube,ship,spider,ufo,wave | 10,11,99,101,201,202,203,286,287,747,1334 | 27,28,32,58,899,901,1006,1007,1049,1268,1346,1347,1520,1612,1613,1814,1818,1819 | 29,927 | 68.8 | 0/0/0/0 |
| 36 | 2026 | 80492952 | 19 (1.7-1.9) | hard-harder(4-7*) | 0 | 17,370 | 26/6/0.1/0.1/0.1/4/58 | cube/1x | ball,cube,ship,ufo,wave | 10,11,202,203 | 23,24,29,30,58,105 | 20,632 | 58.8 | 1/1/1/1 |
| 37 | 2026 | 79277569 | 21 (2.1) | auto-normal(1-3*) | 1 | 30,364 | 11/4/0/0/0.2/5/80 | cube/0.5x/mini | ball,cube,robot,ship,wave | 10,11,99,101,200,201,202 | 22,28,32,59,899,901,1006,1007,1049,1346,1520,1612,1613,1616,1819 | 17,715 | 66.5 | 0/0/0/0 |
| 38 | 2026 | 78400556 | 21 (2.1) | demon | 1 | 49,024 | 24/6/0.2/0/0.1/5/64 | cube/1x | ball,cube,ship,ufo,wave | 10,11,99,101,202,203,1334 | 25,27,28,899,901,1006,1007,1049,1268,1346,1595,1616,1814,1819 | 36,769 | 78.6 | 0/0/0/0 |
| 39 | 2026 | 80421161 | 21 (2.1) | hard-harder(4-7*) | 0 | 43,432 | 14/4/0/0/0.1/7/75 | cube/0.5x | ball,cube,ship,ufo,wave | 10,11,99,101,200,201,202,203 | 22,23,24,25,26,27,28,32,33,56,57,899,901,1006,1007 | 25,789 | 67.8 | 1/1/1/1 |
| 40 | 2026 | 80437786 | 21 (2.1) | insane(8-9*) | 0 | 31,313 | 21/5/0.1/0.1/0.1/4/69 | cube/1x/mini | ball,cube,ship,spider,ufo,wave | 10,11,99,101,200,201,202,203,747 | 899,901,1006,1007,1049,1268,1346,1347,1520,1585,1595,1611,1616,1811,1812,1814,1815,1817,1819 | 21,266 | 61.9 | 0/1/0/0 |
| 41 | 2026 | 79353223 | 22 (2.2) | auto-normal(1-3*) | 1 | 14,686 | 3/11/0/0/0/3/83 | ship/0.5x | cube | 201 | 899,901,1006,1007,1268,1346,1347,1520,1616,1819 | 26,265 | 92.6 | 0/0/0/0 |
| 42 | 2026 | 80055017 | 22 (2.2) | demon | 0 | 78,413 | 9/5/0.1/0.1/0.1/2/84 | ship/1x | ball,cube,robot,ship,spider | 10,99,101,201,202,203,747,1334 | 22,28,32,33,55,59,899,901,1006,1007,1049,1268,1346,1347,1520,1616,1812,1814,2069 | 31,994 | 82.7 | 0/0/0/0 |
| 43 | 2026 | 80681592 | 22 (2.2) | hard-harder(4-7*) | 1 | 29,258 | 4/3/0/0/0.1/3/91 | cube/1x/mini | ball,cube,robot,ship,ufo,wave | 10,11,99,101,200,201,747,1334 | 25,899,901,1006,1007,1049,1268,1346,1347,1520,1612,1616,1812,1814,1815,1816,1819 | 22,214 | 73.9 | 0/1/0/0 |
| 44 | 2026 | 79165115 | 22 (2.2) | insane(8-9*) | 1 | 43,656 | 19/7/0/0.5/0.4/12/61 | ufo/0.5x | ball,cube,robot,ship,spider,ufo,wave | 10,11,99,101,200,201,202,203,287,747,1334 | 22,28,32,58,59,899,901,1006,1007,1049,1268,1346,1347,1520,1585,1612,1613,1616,1812,1814,1815,1816,1819,2066,2899 | 28,335 | 76.0 | 0/0/0/0 |
| 45 | 2026 | 79676936 | 21 (2.1) | auto-normal(1-3*) | 1 | 47,966 | 9/0/0/0/0/1/90 | cube/0.5x | ship | 747 | 22,899,901,1006,1007,1049,1268,1346,1520,1612,1815,1816,1819 | 23,715 | 94.4 | 0/0/0/0 |
| 46 | 2026 | 78407103 | 21 (2.1) | demon | 1 | 51,382 | 14/7/1/0/0.1/9/69 | cube/1x/mini | ball,cube,ship,spider,ufo,wave | 10,11,99,101,200,201,202,203,747 | 899,901,1006,1007,1049,1268,1346,1612,1616,1812,1814,1819 | 27,908 | 84.8 | 0/0/0/0 |
| 47 | 2026 | 79521676 | 21 (2.1) | hard-harder(4-7*) | 0 | 28,119 | 20/6/0.1/0.1/0.3/4/70 | ship/1x | ball,cube,ship,ufo,wave | 10,11,99,101,200,201,202,203,286,287 | 29,30,105,899 | 22,829 | 59.4 | 0/0/0/0 |
| 48 | 2026 | 78469110 | 21 (2.1) | insane(8-9*) | 1 | 10,734 | 24/14/0.1/0/0.3/9/52 | cube/1x | ball,cube,robot,ship,ufo,wave | 10,11,45,46,99,101,200,201,202 | 23,24,25,26,27,28,32,33,55,56,57,899,901,1006,1007,1268 | 24,885 | 77.7 | 1/1/1/0 |
| 49 | 2026 | 79904202 | 22 (2.2) | auto-normal(1-3*) | 1 | 16,345 | 0/0.1/0/0/0/9/91 | ship/0.5x | - | - | 899,901,1006,1007,1049,1268,1346,1347,1595,1611,1612,1616,1812,1815,1816,1817,1819 | 62,745 | 249.8 | 0/0/0/0 |
| 50 | 2026 | 80268259 | 22 (2.2) | demon | 0 | 69,582 | 17/2/0.2/0.1/0.6/7/73 | cube/1x | ball,cube,robot,ship,spider,ufo,wave | 10,11,99,101,200,201,202,203,747,1334 | 899,901,1006,1007,1049,1346,1347,1814 | 25,604 | 62.6 | 0/0/0/0 |

What the sample shows:
- **Rated 2.1/2.2 levels are trigger-heavy.** Typical levels use 8–25 distinct trigger IDs (rows 28–50,
  except 31 and 36). Most fail tier B because of rotate/follow triggers on collidable groups, touch
  triggers, or on-death and collision logic (1812, 1815–1817).
- **Pre-2.0 levels mostly pass every tier** (rows 1–7, 17–18, 26–27 and 36). They use only old colour
  (29/30/105/744), ghost (32/33) and enter-effect (22–28, 55–59) triggers. The two pre-2.0 levels that fail
  (rows 19–20) fail only because they contain dual portals.
- **The categories expose odd levels:**
  - row 31 (50,769 objects, 100% solid);
  - row 18 (8,000 objects, all orbs and portals, no solids);
  - auto-rated showcase levels (rows 32 and 49) with 0% hazards and a 250–330 s length.

  A gameplay-data filter will need sanity rules: minimum hazard and solid shares, a maximum duration, and
  auto levels excluded. `[ASSUMPTION — tune at M4]`

---

## 7. Simulator-friendliness estimate

### 7.1 What gd-levelgen's simulator does not model (from its code)

- **Triggers:** `gdgen/sim/triggers.py` `UNSUPPORTED_MOVERS` lists 1346 rotate, 1347 follow, 1814 follow
  player Y, 2067 scale, 3006/3007/3008 area move/rotate/scale, 3016 advanced follow and 3033 keyframe.
  - The engine runs only move (901), toggle (1049), spawn (1268) and stop (1616).
  - For those four it approximates touch-triggered firing (key 11) and move lock-to-player-Y (59) and
    move-to-target (100).
  - `gdgen/sim/level.py` `build_level()` **drops** collidable objects whose groups (key 57) are the target
    group (key 51) of an unsupported trigger, and counts them as `dynamic_skipped`.

  `[VERIFIED 2026-11-22 read triggers.py, level.py]`
- **Dual mode:** `gdgen/sim/collide.py` has `UNSUPPORTED_TYPES = {"DualPortal": "dual"}`, and its docstring
  says "Not simulated yet … dual mode (spec §20)". The C++ core does the same (`gdsim.cpp`: `if (o.type ==
  T_DUAL) { L.note("dual", o.x); continue; }`).

  **This contradicts the README,** which lists "dual mode" as simulated. Trust the code.
  `[VERIFIED 2026-11-22 read collide.py, gdsim.cpp; README REPORTED]`
- **Platformer:** `gdgen/sim/physics.py` models "classic (non-platformer) play" only. The dataset marks
  platformer levels with `length == 5` (gd-levelgen `store.py`). `[VERIFIED read physics.py, store.py]`
- **Other 2.x triggers:** these may change gameplay, but the sim does not mention them at all. Examples:
  gravity 2066, time warp 1935, player control 1932, rotate-gameplay 2900, reverse 1917, options 2899,
  teleport trigger 3022, collision/count/pickup/item/timer/random/sequence logic, on-death 1812, touch 1595
  and force blocks. I classified triggers as "visual" (colour, alpha, pulse, shake, animate, camera, shader,
  enter effects, SFX/song, BG/MG, hide/show player, ghost trail) by their frame and class names in
  `objects_2.2081.json`. Anything not visual and not engine-run counts as a blocker.
  `[ASSUMPTION — the visual list is name-based; check against GDDocs and the replay mod before using it
  as a hard filter]`

### 7.2 Tiers (all computed per level from the decoded objects)

| Tier | Rule |
|---|---|
| **A** strict | No trigger from `UNSUPPORTED_MOVERS` anywhere, no dual portal (286) and no `kA8 = 1`, not platformer. |
| **A2** gameplay-unaffected | Like A, but unsupported triggers are allowed when none of their target groups contains a collidable, not no-touch object. This is the same rule `build_level` uses to decide what to drop. |
| **B** conservative (best estimate of "the sim models this level's gameplay exactly") | A2, plus no logic or unclassified trigger, no touch-triggered move/toggle/spawn/stop, and no move lock-Y or to-target. |
| **C** static gameplay | B, plus no move or toggle trigger targets a group holding a collidable object. |

### 7.3 Results `[VERIFIED 2026-11-22 scan-shards, data/stats/m0_shard_scan_summary.json]`

| Tier | 2026 shard: all rated (1,023) | 2026 shard: featured (837) | 2024 shard (6,376) |
|---|---:|---:|---:|
| A strict | 106 (10.4%) | 74 (8.8%) | 3,464 (54.3%) |
| A2 | 253 (24.7%) | 183 (21.9%) | 3,715 (58.3%) |
| **B conservative** | **128 (12.5%)** | **89 (10.6%)** | **2,916 (45.7%)** |
| C static gameplay | 18 (1.8%) | 8 (1.0%) | 2,295 (36.0%) |
| B if dual were supported | 170 (16.6%) | — | 4,116 (64.6%) |

**B by era:**
- 2026 shard: 2.1 121/929, **2.2 4/91**, 1.9 3/3.
- 2024 shard: ≤1.6 146/146, 1.7–1.9 505/906, 2.0 972/1,937, 2.1 1,267/3,184, **2.2 26/203**.

**B by difficulty (2026 shard):** auto–normal 14/68, hard–harder 91/607, insane 14/141, demon 9/207.

**What blocks B** (levels per blocker; a level can have several):

| Blocker | 2026 shard (1,023) | 2024 shard (6,376) |
|---|---:|---:|
| unsupported trigger targets a collidable group | 689 (67%) | 875 (14%) |
| touch-triggered move/toggle/spawn/stop | 527 (52%) | 1,484 (23%) |
| logic or unclassified trigger | 354 (35%) | 716 (11%) |
| move lock-Y or to-target | 343 (34%) | 909 (14%) |
| dual portal or start dual | 294 (29%) | 2,139 (34%) |
| platformer | 0 | 59 |

How to read these numbers:
- **They describe structure, not a pass rate.** A level that passes B can still fail the simulator: it may
  be hard, contain 2.2 objects the sim gets wrong, or hit sim bugs. A level that fails B can still pass if the
  unmodelled part never matters.
- **The independent check is consistent.** gd-levelgen reports that its simulator completes **18%** of 300
  random featured levels, or 25% with gameplay objects only `[REPORTED gd-levelgen README "Simulator
  diagnostics"]`. That is the same order as B on featured levels here (10.6%).
- **Rated 2.x levels are the hard part.** Pre-2.0 and simple unrated levels are mostly friendly. For rated
  2.1/2.2 levels, about 1 in 8 passes the screen, and **2.2-era rated levels pass only about 4%** (small n).
- **Extrapolation to the full 2026 subset** `[ASSUMPTION; the shard is mid-2.1 only]`: if B ≈ 12% holds for
  the 50,117 non-platformer rated levels, that is about 6k levels. Scanning more 2026 shards, especially
  early 2.2 shards and late ≤2.0 shards, would firm this up.

### 7.4 Implications (for M2/M4; recommendations, not decisions)

- **Generator scope:** restrict the M3 baseline generator to what tier C describes — static gameplay,
  classic modes, no dual. That matches MASTER_PROMPT §4, "restrict the generator to objects and mechanics
  the simulator handles exactly". `[ASSUMPTION]`
- **Training data:** a gameplay-only, B-filtered corpus is about 10–16% of rated levels. Before any model
  work, measure the **actual simulator pass rate** on a B sample with `FastSimulator.find_path`. This needs
  g++ for the C++ core, or the slow Python reference.
- **Adding dual support** to the simulator gains about 4 points on rated levels, but about 19 points on the
  2024 data.
- **Use these filters** (all verified in this file): `length != 5`; demon from `stars == 10` in 2024; ignore
  metadata `objects`; dedupe the two subsets on `level_id`; use `copied_id` for near-duplicate grouping, as
  the kuzheren tokenized-v2 set does (§8).

---

## 8. Alternatives

`[VERIFIED 2026-11-22 HF API dataset_info + MCP card/viewer reads + zip central-directory listing by HTTP range
request (no data downloaded)]`. Contents marked `[REPORTED]` come from each card.

| Repo (revision) | Size and format | Licence (card) | What it is | Use for gd-maker |
|---|---|---|---|---|
| `kuzheren/geometry-dash-levels` (a548122) — "327-level set" | 2.9 MB `dataset.zip`: **327** `.txt` files named after levels, 26.9 MB unzipped; no card | none | level files only, no metadata | Too small. The `.txt` contents are probably raw level strings `[ASSUMPTION — not opened]`. |
| `kuzheren/geometry-dash-dataset-5k` (bb2ee2e) | 795 MB `GeometryDashLevels.zip`: **5,000** files `lvl_<id> [<name>].txt`, 1.06 GB unzipped; no card | none | level files keyed by ID | Redundant with yusp48 (which adds metadata). |
| `kuzheren/geometry-dash-retro-levels` (0a42632) | 8.46 GB, 48 JSONL; same 35 columns as yusp48 `2024_300k`; viewer: 27.9K rows (partial, about 32K estimated) | none | "Fork of yusp48 … only retro levels with id < 11000000" `[REPORTED card]` | A subset of what we already have. |
| `kuzheren/geometry-dash-levels-tensors` (abeba7d) | 756 MB single `.hdf5`; no card | none | undocumented tensors | Not useful (undocumented). |
| `kuzheren/geometry-dash-levels-tensors-2` (0588712) | 457 MB, 10 `.h5`; 32×128-cell chunk grids of (block_id, x, y, rotation 0–3, flip) | apache-2.0 | lossy grid of block IDs `[REPORTED card]` | Not useful: drops groups, scale, trigger parameters and sub-cell positions, so it cannot be simulated. |
| `kuzheren/geometry-dash-retro-tokenized-v2` (b0a23ef) | 1.02 GB numpy shards; 45,449 levels, 101M objects; 31 object types; x/y on a 5-unit grid; flip + 15° rotation bins | MIT | derived from retro-levels; exact dedup + Jaccard ≥ 0.9 near-duplicate edges + `copied_id` edges kept within one split `[REPORTED card]` | **The dedup and split method is worth copying.** The data itself is retro-only and lossy (31 types). |
| `EditorAI-Geode/editorai-training-data` (70b50b3) | 104 MB (`train.json` + `train.jsonl`); 38.3K chat rows | none | user prompt (style, difficulty, length) → assistant JSON `{analysis, objects:[{type:"effect_pulsing_star", x, y, rotation, scale, …}]}`; the example row has 30 objects, mostly decoration and move triggers `[VERIFIED viewer row 0]` | Weak supervision at most. These are not GD level strings, the coordinates are not GD units `[ASSUMPTION]`, and there is no playability signal. |
| `moferryt/gd_prompt_to_level` (ead5ed7) | 0.5 MB; 19 rows (prompt, level) + 19 `.gmd` | MIT | tiny prompt→level set | Not useful (19 rows). It may serve as a `.gmd` format example. |
| `Leafly/GD_Level`, `Realluke/geometry-dash-images` | 100 PNGs / 686 MB image zip | afl-3.0 / MIT | images | Not level data. |
| `YLMJprojectadminister/GeometryDashEdition` | 100 `.mp3`, 526 MB | none | **song audio** | **Do not use.** Copyrighted audio with no licence. |
| `Moggerd/GeometryDash`, `Dagton/geometrydashbreeze` | split binary parts + HTML / README only | none / bsd-2-clause | not datasets of levels | Not useful. |

**Licence caveat:** tokenized-v2 says "The source dataset is distributed under the MIT license". Its source,
`geometry-dash-retro-levels`, has no licence in its card, and that is a fork of yusp48, which has none either.
Neither card can license other players' levels. Treat every derivative here as **no licence: research use,
no redistribution**. `[VERIFIED card metadata; legal reading is ASSUMPTION]`

---

## 9. Licence summary

| Source | Stated licence | Our rule |
|---|---|---|
| yusp48/geometry-dash-levels | none (no `license` in card, none in README) | Research and training only. Never commit or redistribute levels. Never use or surface `password`. |
| kuzheren/* | none, or a self-declared MIT/Apache over derived data | Same as yusp48. Copy only methods (dedup and split ideas), not data. |
| EditorAI-Geode/editorai-training-data | none | Not planned for use. |
| gd-levelgen codec and object table (used by the probe) | MIT, commit 9496709 | Imported from `external/gd-levelgen` at runtime, not vendored. Record in `THIRD_PARTY.md` when vendored. |

`[VERIFIED 2026-11-22 HF API card_data; gd-levelgen LICENSE REPORTED in MASTER_PROMPT §3.3]`

---

## 10. Reproduce

Run from `gd-maker\`, on Windows, with the project venv. `-I` (isolated mode) keeps data directories off the
import path. Downloads go to `data\raw\yusp48\`, and JSON outputs go to `data\stats\`.

```text
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py aqi-check       # §2.1
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py files           # §3   -> data/stats/m0_files.json
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py fetch-meta      # ~302 MB, pinned revision
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py meta-stats      # §4-5 -> data/stats/m0_meta_stats.json
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py fetch-shards    # ~1.19 GB (checks sizes and budget first)
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py scan-shards --workers 6   # §6-7, ~2 min
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py sample --n 50 --seed 0    # §6.4 -> m0_sample_table.md
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py alternatives    # §8   -> m0_alternatives.json
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py alt-zips        # §8 zip member lists (range requests)
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py manifest        # §10  -> m0_manifest.json
```

**Gotcha:** the local `huggingface_hub` has **no token** (`get_token()` is `None`), so these commands run
anonymously. That is fine for these public repos, but rate limits are lower. The HF MCP tools are
authenticated as the developer's account. `[VERIFIED 2026-11-22]`

### Download manifest

Source: `hf://datasets/yusp48/geometry-dash-levels@e85bb2c726853700104b912b1c46db92cdd365f8`. Every sha256
below matches the Hub's LFS sha256. `[VERIFIED 2026-11-22 manifest]`

| Local file | Bytes | sha256 |
|---|---:|---|
| `data/raw/yusp48/2026_50k_rated_nodata/2026_50k_rated_nodata.jsonl` | 29,191,564 | `4e806e062f977d8120885812e18bf48ec9026d07203c6c4ae968968790031e15` |
| `data/raw/yusp48/2024_300k_nodata/2024_300k_nodata.jsonl` | 272,938,598 | `c49611cd60d98d2a4a1996eb0d0b3968bd61edead5cbd19a738101af49f3672b` |
| `data/raw/yusp48/2026_50k_rated/levels-v2-00020.jsonl` | 500,902,601 | `696d6dcee773d30907f75a057658af0b9d6f59aef7c81e6270e30ec1e1a28926` |
| `data/raw/yusp48/2024_300k/levels-v1-00033.jsonl` | 685,786,403 | `2c2b19f5a3f5f3dcc43e24cb82e2df669a168dc09bc46f14346f2f43ec1678d9` |
| `data/raw/yusp48/README.md` | 2,176 | `b9b26807e1c039306dd9002bb1541077bfc423454e3e34290dc0d48203103536` (not LFS) |

The total download is **1.489 GB**, under the 3 GB budget; the largest file is 0.69 GB.

---

## 11. Open questions and next steps

1. **Ask the developer** what `aqi-punks` was. A private repo would need an invite; maybe they meant yusp48.
2. **Run the simulator** on about 100 tier-B levels and 100 tier-C levels to turn the structural screen into
   a measured pass rate. This needs the C++ core (g++), or the Python reference (slow).
3. **Confirm the visual-trigger list** (§7.1) and the legacy IDs 104/221/717/718/743 against GDDocs.
4. **Scan one early 2026 shard** (2.2-heavy, `levels-v2-00002`… `00008`) and one late shard (≤2.0,
   `levels-v2-00036`… `00038`). This tests whether the shard-order ↔ era mapping holds and gives B rates for
   those eras.
5. **Docs to update** (this probe did not touch them, to avoid clashing with parallel M0 work):
   - `docs/DATASET.md`: schema, filters and statistics from §4–7;
   - `docs/RESEARCH.md`: the findings in §1 and the reuse note for the codec;
   - `CLAUDE.md`: the no-token and `-I` gotchas, the 2024 boolean fields that are always false, and the
     `objects` cap.
