# gd-maker

**A song goes in, a Geometry Dash level comes out.**

gd-maker listens to a track (through its sister project, sonora), decides where the level should be calm or busy and which beats deserve a press, builds the level from sections of real rated levels, checks in a physics simulator that it can be finished, and writes a `.gdlvl` file you import into the game.

It is a research project by one developer, on Windows. It is **private**, and it is not finished: see "What works, and what does not" below before trusting a level.

## How it works

```text
song ──> sonora ──> plan ──> level ──> simulator check ──> .gdlvl file
        (beats,    (modes,  (copied    (can it be         (import into
         sections,  presses  sections   finished, is       the game by
         loudness)  on the   of rated   every tap fair?)   hand)
                    beat)    levels)
```

1. **Music analysis.** sonora measures the song: beats, sections, loudness, events such as drops.
2. **Plan.** Loud parts get the faster game modes (ship, wave and so on), and the strong beats become the moments the player must press.
3. **Level (copy mode).** Each stretch of the song is filled with a section taken from a rated, popular level, one source level per piece, placed so that its presses fall on the song's beats.
4. **Check.** A simulator plays every stretch. A level only counts as playable if every required tap leaves the player at least 70 ms (what the game's first level, Stereo Madness, asks).
5. **Export.** A `.gdlvl` file, a picture of the level, and a report that lists every source level.

The level never leaves your PC on its own. Importing it into the game, and anything after that, is done by hand.

## What works, and what does not

| | State |
|---|---|
| Level file format, import into the game | Works, played in the game |
| Levels in time with the music | Works, accepted in the game (flat-ground version) |
| Copy mode on five test songs | Passes every check **in the simulator** |
| Copy mode played by a person | **Not proven.** The first playtest ended at 6%; the faults found were fixed and not played again |
| Calibration level (does the game agree with the simulator on the new object types?) | **Not played yet** |
| Decoration designed by the generator | **Does not work:** black in the game. Set aside |
| Web page for all this (a tab in sonora) | Works on a local sonora; one 30-second test |

The full picture, with what to do next: [HANDOVER.md](HANDOVER.md). The whole history, failed attempts included, is written up in the sonora repository (`docs/GD_LEVEL_GENERATOR_TIMELINE.md`).

## Setup (Windows)

**You need**

- Windows with **Python 3.12**
- **Microsoft C++ Build Tools 2022** (for the simulator's fast core; without it everything is 10 to 40 times slower)
- The **sonora** repository cloned next to this folder (`..\sonora`) and set up as its own README says, including its models
- **Geometry Dash** installed, to try a level
- About 30 GB free disk for the data (the `data\` folder was 27 GB on 2026-12-01)

**Steps**, run from this folder in PowerShell:

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\python.exe -m pip install --no-deps -r requirements-lock.txt
```

```powershell
.venv\Scripts\python.exe -m pip install --no-deps -e .
```

```powershell
.venv\Scripts\python.exe scripts\fetch_external.py
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_simcore.ps1
```

The fourth step fetches the two reference projects (gd-levelgen and gdforge) at pinned versions into `external\`. The fifth compiles the simulator core into `%LOCALAPPDATA%\gdmaker\simcore\`.

**Check that it works:**

```powershell
.venv\Scripts\python.exe -m pytest
```

About 40 seconds; 125 tests passed on 2026-12-01.

**Data.** Copy mode needs the section dataset in `data\sections\s1\`. It is not in this repository (levels made by other players are never committed). Either copy that folder from a PC that has it, or rebuild it. Rebuilding downloads the level dataset from Hugging Face and takes about two days; the commands are in [CLAUDE.md](CLAUDE.md) under `build-data`, `sections`, `copy-index` and `mode-index`.

## Making a level

### Flow (experimental original cube and ship layouts)

Run from gd-maker. Pick a song ID that belongs to your track. A short excerpt is useful for a first listen.

```powershell
.venv\Scripts\python.exe scripts\generate_level.py "C:\music\song.mp3" --flow --seconds 60 --name "First listen" --song-id 1600010
```

Omit `--seconds 60` for the whole recording. Change `--seed 1` to vary the layout and give each version
a distinct name. Read the report and preview alongside the .gdlvl in `artifacts/generated/`.
The command does not install songs or modify the game save.

Flow uses the existing SONORA analysis, ranks three cube compositions per stretch, checks the base route,
then proposes changes to ship surfaces, portals and ground phrases. It uses measured yellow pad launch
and yellow orb input positions to aim at beats. When a timing window fails, it can remove that change
and try again. The report's `flow.selected` records whether the revised design or the base was retained.
The design log describes the base composition, and `flow.attempts` records edits. Check `playable` and
`synced` separately. A playable design or Flow level exits with code 0 even when the strict sync line reports a miss; an unplayable level, and a copy or trajectory level that misses strict sync, exits with 1.

Flow currently targets the sm band at 1×. The default is a procedural composer. For optional learned guidance
add `--s7-model runs/astra/trained` with the local pilot weights, configuration, metrics and parity arrays.
Only verified sample statistics influence the composition. Checkpoints are not distributed with the repo.

`--s7-direct <model folder>` (without `--flow`) is a different thing: the whole level is drawn by the s7 model,
section by section, and joined by `gdmaker/learned/song_v2.py`. With the pilot weights and with the v2 weights of
2026-12-19 it is a pipeline proof only: whole songs pass the simulator and look like lumps in the air or near-empty
ground (`docs/LEARNED_DESIGN_PLAN.md` §15-16).

### Copy mode

```powershell
.venv\Scripts\python.exe scripts\generate_level.py "C:\full\path\to\song.mp3" --config configs\generate_copy_c1.json --name "My Song c1" --song-id 1600010
```

- Give the song's **full path**.
- Give every level its **own song ID** (any unused number from 1600001 up).
- A whole song takes **15 to 40 minutes**. Run one at a time.
- The result is in `artifacts\generated\<name>_s0\`: the `.gdlvl` file, `preview.png`, close-ups of each stretch, and `report.json`.

**Into the game**

1. Close Geometry Dash.
2. Copy the song into the game's folder: `.venv\Scripts\python.exe scripts\install_song.py "C:\full\path\to\song.mp3" --id 1600010 --yes` (without `--yes` it only shows what it would do)
3. Start the game: Create, My Levels, Import, pick the `.gdlvl` file.

There is also a web page for this: the tab "Geometry Dash level" in sonora, on your own PC. How to start it is under `web` in [CLAUDE.md](CLAUDE.md).

## Where things are

| Path | What |
|---|---|
| `gdmaker\` | the package: music adapter, level format, planner, generators, simulator wrapper, validator, decoration, export |
| `scripts\` | everything you run |
| `configs\` | settings for generation and the playability limits |
| `tests\` | fast tests, no dataset needed |
| `docs\` | roadmap, research log, architecture, dataset and model notes |
| `playtests\` | what happened in the game |
| `data\`, `runs\`, `artifacts\`, `external\` | not in git: datasets, experiment output, generated levels, reference projects |

Start with [HANDOVER.md](HANDOVER.md). [CLAUDE.md](CLAUDE.md) has every command and every known trap of this PC. Requirements are in [SPEC.md](SPEC.md), the plan in [docs/ROADMAP.md](docs/ROADMAP.md).

## Rules

- **Never upload a generated level to the Geometry Dash servers.** A copied level is made of other creators' work.
- **Never share** the dataset, decoded levels or song audio. None of it is in this repository, and it must stay that way.
- **Keep this repository private.**

## Licence and credits

All rights reserved; see [LICENSE](LICENSE). Reused code keeps its own licence: the level codec and object tables come from [gd-levelgen](https://github.com/kholkink/gd-levelgen) (MIT), which also provides the simulator. Everything reused, with licence and attribution, is in [THIRD_PARTY.md](THIRD_PARTY.md).

Geometry Dash belongs to RobTop Games. This project is not affiliated with or endorsed by RobTop Games.
