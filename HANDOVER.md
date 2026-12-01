# HANDOVER — gd-maker as of 2026-12-01

For whoever picks this project up next: the developer after a break, another person, or a new agent session. It says what exists, what is proven, what is not, and what to do first. It does not repeat the other documents; it points to them.

Every statement here was taken from the project's own docs on 2026-12-01. Where it matters, the source is named. If this file and a source disagree, the source wins; fix this file.

## 1. What this is

A pipeline that turns a song into a Geometry Dash level:

song → sonora (music analysis) → plan (which game mode where, which beats get a press) → level → simulator check → `.gdlvl` file to import into the game.

The current way of building the level is **copy mode** (decision D-018): sections of rated, popular levels are pasted onto the song, one source level per piece, and every stretch is checked in the simulator. A learned generator was tried first and stopped at its own decision point (`docs/M5_REDESIGN.md`).

The long history, day by day, with every decision and every failed attempt, is in the sonora repository: `..\sonora\docs\GD_LEVEL_GENERATOR_TIMELINE.md`.

## 2. Where everything is

| Thing | Place |
|---|---|
| This repository | GitHub, **private**, branch `master`. It must stay private (§7) |
| The sonora repository (music analysis, web site, the level tab) | sibling folder `..\sonora`, GitHub, private, branch `main`. Pushing `main` redeploys the public site |
| What it is and how to set it up, in short | `README.md` |
| Working rules, every command, every known trap | `CLAUDE.md` (read it first; it is long because the traps are real) |
| Requirements | `SPEC.md` |
| Plan, status, open checklists, playtest log | `docs/ROADMAP.md` |
| Findings and decisions D-001 to D-021 | `docs/RESEARCH.md` |
| Module boundaries, the contract with sonora | `docs/ARCHITECTURE.md` |
| Data sources and schema | `docs/DATASET.md` |
| The learned-generator plan and why it stopped | `docs/M5_REDESIGN.md`, `docs/MODEL_DESIGN.md` |
| What the developer saw in the game | `playtests/` |
| Reused code, data, models, services, with licences | `THIRD_PARTY.md` |
| Licence of this repository | `LICENSE` |

Code: one package, `gdmaker/` (`music`, `ir`, `plan.py`, `generate`, `sim.py`, `validate.py`, `playability.py`, `boundaries.py`, `decorate`, `export`, `data`). Scripts in `scripts/`, tests in `tests/`, settings in `configs/`.

## 3. What is not in git, and what it costs to get back

These folders are git-ignored on purpose (datasets, levels, audio and model files are never committed). A fresh clone has none of them.

| Folder | Holds | To rebuild |
|---|---|---|
| `external/` | gd-levelgen and gdforge at pinned commits | `scripts\fetch_external.py` (minutes) |
| `%LOCALAPPDATA%\gdmaker\simcore\` | the simulator's C++ core | `scripts\build_simcore.ps1` (needs MSVC Build Tools 2022) |
| `data/processed/r1/` | rated levels, decoded | `build-data` in `CLAUDE.md` (hours; downloads the dataset from Hugging Face) |
| `data/sections/s1/` | the section dataset and the copy indexes | `sections` (**about 2 days**), then `copy-index` (3 min) and `mode-index` per mode (ship 18 min) |
| `data/patterns/` | the older piece libraries | `patterns` / `rated-lib` (only needed for the older modes) |
| `data/songs/features/` | beat features of the 289 pilot songs | not needed for generation; more song downloads need the developer's OK |
| `runs/` | experiment output, Kaggle run folders, trained weights | not needed for generation |
| `artifacts/` | generated levels, calibration level, pictures | made again by generating |

**Copy mode needs `data/sections/s1/`.** It is the one thing that is slow to get back, so keep a copy of that folder if the PC is replaced.

## 4. Setting up on a new Windows PC

1. Python 3.12, then the `setup` lines in `CLAUDE.md` (venv, pinned packages, `fetch_external.py`, `build_simcore.ps1`).
2. Clone sonora next to this folder and set it up as its README says. gd-maker calls sonora's `analyse_file.py` with sonora's own interpreter; **deep mode only**.
3. Run the fast tests: `.venv\Scripts\python.exe -m pytest` (125 passed on 2026-12-01).
4. Get `data/sections/s1/` (copy it over, or rebuild it; §3).
5. Generate: the `generate-c` line in `CLAUDE.md`. A whole song takes 15 to 40 minutes.

Things that will go wrong on this PC, all described in `CLAUDE.md`: Smart App Control refuses PyTorch outright, sometimes the simulator DLL and scipy; the DLL must be built outside OneDrive; git has no user identity configured; the Kaggle program is sometimes refused and has to be run as `python -m kaggle.cli`.

## 5. What is proven, and what is not

**Proven**

- The level format round-trips and imports into the game (M1, played).
- The validator's verdicts on single obstacles match the game for what was tested (M2; yellow pad checked in the game).
- A song becomes a level that is in time with the music (M3; the third version was accepted in the game).
- Copy mode makes levels that pass every bar in the simulator on five test songs (`runs\m5_copy_eval\`).
- The web tab makes copied levels through the page against a local sonora (30 s of one song; `docs/ROADMAP.md`, "Web tab, copied decoration").
- The build notes and the timeline are live on the public site.

**Not proven**

- **Nobody has played a copy-mode level since the last fixes.** The first playtest (c7) ended at 6%; two more reports (falling through stretched floors, hair-thin obstacles) were fixed in code and not played again.
- **The calibration level has not been played.** Until it is, say "playable (sm) in the simulator, pending calibration".
- The mode sections (ship, UFO, wave, ball, spider, robot) use object classes whose hitboxes nobody checked in the game. Each level lists them in `report.json` under `playable_parts.pending_object_classes`.
- Whether a full-copy level looks in play like its picture.
- A whole song through the web tab; the tab on the developer's own sonora (`npm install` was never run in `sonora\frontend`).
- The level tab on the public site: the public analysis engine was not running, and a public engine refuses the copied option.
- **Designed decoration (d2) is black in the game.** Cause unknown. Set aside by the developer.

## 6. What to do next, in order

The first three are the developer's, in the game. Each has a numbered checklist in `docs/ROADMAP.md`.

1. **Play the calibration level** (two minutes): "Copy mode: calibration and RAIZHELL f1", part A. It decides whether copy-mode levels can be trusted at all.
2. **Play a full-copy level:** the same checklist, part B.
3. **Make and play a level through the web tab:** "Web tab, copied decoration: checklist".
4. Turn every place the developer reports into a rule (find it in the level file, replay the validator's path there). Do not explain it away as difficulty.
5. Only when the developer comes back to it: the black d2 decoration (`playtests/2026-11-30_decoration.md` lists what to test first), then the bare and designed options of the tab.

Housekeeping that is known and not done: the headers of `ROADMAP.md` ("Current milestone: M4"), `ARCHITECTURE.md`, `M5_REDESIGN.md` and `MODEL_DESIGN.md` are stale, and five numbers disagree between documents (listed in `docs/ROADMAP.md`, "Timeline document and build notes").

## 7. Rules that must survive a handover

The full list is in `CLAUDE.md`. These are the ones that cause harm if forgotten.

- **Never upload a level to the official Geometry Dash servers.** Publishing is the developer's own act.
- **Never commit or redistribute** dataset levels, decoded levels, song audio or model files. A copied level is other creators' work: it stays on the developer's machine and is never served from a public server.
- **This repository stays private.** Its docs name accounts and folders.
- **Never write the game's save files while the game runs,** and back up first.
- **sonora is changed only with the developer's approval of the specific change.**
- **Only rated, popular levels are sources** (at least 1 star and 10,000 downloads).
- **"Playable" means the validator passed it with band `sm`** and it uses only what the validator models. A simulator pass alone is not "a person can play it".
- **Ask first** before paid services, more than about 2 GPU-hours, downloads over about 25 GB, or any crawling of a game server.
- **Public write-ups never quote the developer** and carry no account names, e-mail addresses or user-folder paths.

## 8. Accounts and services the project touches

No keys, tokens or passwords are stored in this repository, and none are needed to generate a level.

| Service | Used for | Needed to carry on? |
|---|---|---|
| GitHub | both repositories (private) | yes |
| Vercel | the public sonora site, built from sonora's `main` | only for the site |
| Hugging Face | downloading the level dataset (anonymous) | only to rebuild data |
| Kaggle | training runs of the stopped learned generator; private datasets | no |
| Pollinations.ai (through sonora) | choosing a look for the designed decoration | no (that option is set aside) |

Details and what data each one receives: `THIRD_PARTY.md`, "Services".
