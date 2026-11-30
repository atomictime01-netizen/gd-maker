# Reference levels per difficulty

The developer's candidate list of 26 November 2026 (`geometry_dash_reference_levels_for_claude.txt`, 33 levels, three per difficulty), checked against the dataset's metadata. Use: the difficulty work of M6 and the "how close to real levels" measures; the first measurements are in `docs/RESEARCH.md` §2.24.

The list itself asked for every entry to be verified before use, and for unverifiable ones to be marked, not replaced. That is what this file does.

## 1. How each entry was checked

- **Source:** `data/raw/yusp48/2024_300k_nodata/2024_300k_nodata.jsonl` (330,925 levels, metadata only, a snapshot of 2024). For each name the most downloaded level with exactly that name was taken. `[VERIFIED 2026-11-26, scratch look-up; level IDs below]`
- **What the metadata can confirm:** the level ID, the stars, the difficulty face (`difficulty_numerator`: 10 easy, 20 normal, 30 hard, 40 harder, 50 insane) and the demon type (`demon_difficulty`: 3 easy, 4 medium, 0 hard, 5 insane, 6 extreme `[REPORTED: the game's server field, as documented by the community; the 15 demons below all agree with the developer's list]`).
- **What it cannot confirm:**
  - **Creator names.** The dataset has account numbers (`player_id`), no names. The attributions in the developer's list are **not verified**.
  - **Today's rating.** The snapshot is from 2024; a rating can change.
- **Not checked against the game's servers or a level-database website.** That would mean querying RobTop's servers (ask first, CLAUDE.md).
- **Same names, other levels:** the rated set `2026_50k_rated` holds *different* levels called "Bloodbath" (7 stars), "Cataclysm" (8 stars), "Nine Circles" (8 stars), "Sonar" (medium demon) and so on. Always use the ID, never the name.

## 2. Star ranges: one correction to the list

The list gives "Hard: 4 stars, Harder: 5-6, Insane: 7-9". The data says otherwise `[VERIFIED 2026-11-26: stars against difficulty face over all 53,183 records of 2026_50k_rated; no exceptions]`:

| Difficulty | Stars |
|---|---|
| Auto | 1 |
| Easy | 2 |
| Normal | 3 |
| Hard | 4-5 |
| Harder | 6-7 |
| Insane | 8-9 |
| Demon (easy to extreme) | 10 |

This is the mapping the code already uses (`BANDS` in `scripts/build_dataset.py`).

## 3. The manifest

All 33 are in one data file, `2024_300k/levels-v1-00000.jsonl` (the 2,700 most downloaded levels of that set; 0.65 GB, downloaded 2026-11-26 at the pinned revision).

| Difficulty in the list | Level | ID | Stars | Face / demon type in the data | Status |
|---|---|---:|---:|---|---|
| Auto | Auto Play Area | 3150 | 1 | auto | rating confirmed |
| Auto | Destructive Auto | 4337980 | 1 | auto | rating confirmed |
| Auto | Space Travel | 28750 | 1 | auto | rating confirmed |
| Easy | ReTraY | 6508283 | 2 | easy | rating confirmed |
| Easy | Sonar | 4454123 | 2 | easy | rating confirmed |
| Easy | Dark Paradise | 11280109 | 2 | easy | rating confirmed |
| Normal | Level Easy | 11940 | 3 | normal | rating confirmed |
| Normal | End Of Line | 215705 | 3 | normal | rating confirmed |
| Normal | Chambers | 28255647 | 3 | normal | rating confirmed |
| Hard | OuterSpace | 27732941 | 5 | hard | rating confirmed (5 stars, not 4) |
| Hard | Acid Factory | 28179535 | 4 | hard | rating confirmed |
| Hard | Amplification | 20635816 | 5 | hard | rating confirmed (5 stars, not 4) |
| Harder | Shock | 28225110 | 6 | harder | rating confirmed |
| Harder | First Race | 27483789 | 6 | harder | rating confirmed |
| Harder | SLAM | 43908596 | 7 | harder | rating confirmed |
| Insane | Unity | 12057578 | 8 | insane | rating confirmed |
| Insane | dinosaur | 29519341 | 8 | insane | rating confirmed |
| Insane | Crazy Time | 72956745 | 0 | insane face, no stars | **UNVERIFIED**: not rated in the 2024 snapshot |
| Easy demon | The Nightmare | 13519 | 10 | easy demon | rating confirmed |
| Easy demon | The Lightning Road | 55520 | 10 | easy demon | rating confirmed |
| Easy demon | iSpyWithMyLittleEye | 89886591 | 10 | easy demon | rating confirmed |
| Medium demon | B | 34085027 | 10 | medium demon | rating confirmed |
| Medium demon | Nantendo | 58270823 | 10 | medium demon | rating confirmed |
| Medium demon | Theory of Skrillex | 3264805 | 10 | medium demon | rating confirmed |
| Hard demon | Nine Circles | 4284013 | 10 | hard demon | rating confirmed |
| Hard demon | Future Funk | 44062068 | 10 | hard demon | rating confirmed |
| Hard demon | Jawbreaker | 6939821 | 10 | hard demon | rating confirmed |
| Insane demon | Supersonic | 4706930 | 10 | insane demon | rating confirmed |
| Insane demon | Crazy III | 73725400 | 10 | insane demon | rating confirmed |
| Insane demon | 8o | 9145341 | 10 | insane demon | rating confirmed |
| Extreme demon | Bloodbath | 10565740 | 10 | extreme demon | rating confirmed |
| Extreme demon | Cataclysm | 3979721 | 10 | extreme demon | rating confirmed |
| Extreme demon | Slaughterhouse | 27690100 | 10 | extreme demon | rating confirmed |

"Rating confirmed" means: this ID carries this name and this rating in the 2024 snapshot. It says nothing about the creator.

## 4. The official levels

The game's own levels are a better anchor for "beginner" than any online level, and they are on the developer's PC: `C:\Program Files (x86)\Steam\steamapps\common\Geometry Dash\Resources\levels\<n>.txt` (1 = Stereo Madness, 2 = Back On Track, 3 = Polargeist, ...), in the same compressed format as the dataset's level strings `[VERIFIED 2026-11-26: decoded with LevelIR.from_text]`. They are read in place, never copied into the repo, never redistributed.

## 5. How the list's other requests map onto this project

| The list asks for | Where it stands |
|---|---|
| Fidelity to real structures, no invented shapes | The rule since 2026-11-26 (RESEARCH §2.20). The M5 redesign trains on rated levels only. |
| Every object has a purpose | `patterns.prune` for the copy system; for the learned generator solids are merged areas, so nothing floats by construction (M5_REDESIGN §7.3). |
| A coherent, achievable route | The simulator and the `sm` limits decide; nothing is called playable without them. |
| Terrain mode with slopes, inclines and valleys | Terrain mode exists (runs of real pieces on built floors). **Slopes are not supported:** the object list for placement has none, and sections with slopes are left out of the training data (14% of rated sections). First extension to consider after the first model. |
| Difficulty changes gameplay, not density | M6. The section dataset stores stars and the measured timing window of every required press, which is the raw material for it. |
| Keep the pipeline | Unchanged: song, plan, generator, validator, export. |
