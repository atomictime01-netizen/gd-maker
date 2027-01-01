# gd-maker

Research code that turns a song into a Geometry Dash level and checks in a simulator that it can be beaten.

- Places jumps on the song's detected beats, and reports how far each tap lands from its beat
- Searches every level for a route in a 240 Hz C++ physics simulator, and rejects cube jumps that need timing tighter than 70 ms
- Writes `.gdlvl` files that Geometry Dash 2.2091 imports from its own menu, with no mods
- Has several generators to compare, from hand-written rules to a small transformer that runs in plain NumPy

![Side view of a generated level: grey platforms and red spikes, with a green line for the route the simulator found](docs/assets/example_level.png)

More pictures are on the [project page](https://atomictime01-netizen.github.io/gd-maker/).

## Status

This is an experiment, not a finished level maker. In the [latest playtest](playtests/2026-12-20_wb_v2_v3_ab.md) the levels held up and followed the music, but repeated the same few ideas.

The transformer is a proof of concept with 780,728 parameters. It does not hear the music yet, and its weights are not in the repository.

## Install

Requires Windows, Python 3.12, Git and the Microsoft C++ Build Tools 2022. Linux and macOS are untested.

```powershell
git clone https://github.com/atomictime01-netizen/gd-maker
cd gd-maker
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install --no-deps -r requirements-lock.txt
.venv\Scripts\python.exe -m pip install --no-deps -e .
.venv\Scripts\python.exe scripts\fetch_external.py
powershell -ExecutionPolicy Bypass -File scripts\build_simcore.ps1
```

The last two commands download the simulator's source and compile it.

## Usage

### Build an example level

This makes a 20-second level for a 128 BPM test track. It needs no audio, dataset or GPU, and takes about 20 seconds.

```powershell
.venv\Scripts\python.exe scripts\traj_slice0.py
```

```text
composed 18 motifs for 35 beats (17 beats left free), 537 objects in 2.8 s
validation: PLAYABLE (sm): simulator pass (10.8 s)
sync: 18/18 required taps on their musical hit; median offset 3.0 ms, max 5.3 ms -> SYNCED (tolerance 50 ms)
```

The level, a picture and a report are written to `artifacts\trajectory\slice0_s0\`. `sm` is the difficulty limit, measured on the game's own Stereo Madness.

### Use your own song

Requires FFmpeg on `PATH`. When the companion music analyser [sonora](https://github.com/atomictime01-netizen/sonora) is not cloned next to this repo (`..\sonora`), `generate_level.py` automatically falls back to built-in `librosa` beat and loudness analysis (or pass `--no-sonora` to force it). Cloning `sonora` adds richer section labels, drop detection and the local web UI tab.

```powershell
.venv\Scripts\python.exe scripts\generate_level.py "C:\music\song.mp3" --flow --seconds 60 --name "First listen" --song-id 1600010
```

### Play it in the game

1. Close Geometry Dash and copy the song into its folder. Leave out `--yes` to see what would happen first.

   ```powershell
   .venv\Scripts\python.exe scripts\install_song.py "C:\music\song.mp3" --id 1600010 --yes
   ```

2. In the game, go to Create, My Levels, Import, and pick the `.gdlvl` file.

## Documentation

| Topic | Where |
|---|---|
| What was tried, what failed and why | [docs/APPROACHES.md](docs/APPROACHES.md) |
| How the parts fit together | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Next steps for the model | [docs/OPEN_SOURCE_ROADMAP.md](docs/OPEN_SOURCE_ROADMAP.md) |
| Getting and filtering the training levels | [docs/DATASET.md](docs/DATASET.md) |
| Results from playing levels in the game | [playtests/](playtests/) |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for open tasks and project rules.

## License

Code: [MIT](LICENSE) © atomictime01-netizen. Reused code and data are listed in [THIRD_PARTY.md](THIRD_PARTY.md).

The licence does not cover songs, other creators' levels or the training dataset. Copy mode builds levels from other creators' sections, so do not upload its output to the Geometry Dash servers.

Geometry Dash belongs to RobTop Games, which is not affiliated with this project.
