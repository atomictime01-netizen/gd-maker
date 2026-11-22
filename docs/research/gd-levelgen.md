# gd-levelgen and gdforge as building blocks (M0 research spike)

Scope: re-check every MASTER_PROMPT §3.3 / §3.3b claim about the two reference repositories, run
gd-levelgen's tests and simulator on the developer's Windows machine, build the gameplay-object
taxonomy and speed table that M1 needs, and recommend what to reuse, fork, wrap or rebuild.

- **gd-levelgen:** `kholkink/gd-levelgen` @ `9496709eadd22fc3a130f89043169c17da4d5b9c` (2026-10-27, "Initial public
  release"), MIT, read-only clone in `external/gd-levelgen`.
- **gdforge:** `hannesgook/gdforge` @ `a3134f9c47dc57f470fd05590f8e9a102bc8efc2` (2026-04-07, "Fix GDShare link"),
  MIT, read-only clone in `external/gdforge`.
- **Machine:** Windows 11 Home 10.0.26300, Python 3.12.10, project venv `.venv` (numpy 2.5.5, pytest 9.2.0,
  pillow 13.0.0, requests 2.34.2, torch 2.15.0+cpu). Smart App Control (SAC) is **on**
  (`HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState = 1`)
  `[VERIFIED 2026-11-22 registry read]`.
- Nothing in either clone was modified. Tests and probes ran with `PYTHONDONTWRITEBYTECODE=1` and
  `-p no:cacheprovider`, so no cache files were written into the clones.

Labels: `[VERIFIED 2026-11-22 <how>]` = run or read here (file:line is relative to the clone root);
`[REPORTED <source>]` = a README or comment says so; `[ASSUMPTION]` = hypothesis, with the test that would
settle it; `CONTRADICTED` = the briefing claim does not match the code.

Related docs: version pinning, GDShare/Geode status and the in-game song question are covered in
`docs/research/game-version-and-export.md`. This file does not repeat them.

---

## 0. Summary

1. **Codec, object table, key table and music time mapping match the briefing** (§1). Two corrections:
   the key table has 517 rows but **516 distinct keys** and omits keys 2–9, 29, 32, 36 and 54 (among them
   position, flip, rotation and uniform scale);
   `re/physics_spec.md` is excluded from the repo on purpose (Russian README line 4).
2. **Dual mode is NOT simulated** (CONTRADICTED). Touching a dual portal only records `"dual"` in
   `sim.unsupported`, and the player carries on as one player. Mirror and solo portals are ignored silently.
3. **Tests on Windows:** without a C++ library, **79 passed, 103 skipped (C++ core), 4 collection errors
   (torch blocked by SAC, 20 tests)**. With an MSVC-built core loaded through `GDGEN_SIM_LIB`, **all 103 C++
   tests pass too**, including the bit-identical step comparison with Python. So 182 of 202 tests pass here.
4. **MSVC Build Tools 2022 are installed** (`cl.exe` 14.44.35207, not on PATH), which contradicts "no compiler".
   gd-levelgen's own build step needs g++/clang++, but a one-off `cl /LD` build with a `.def` export file works,
   and **SAC did not block the locally built, unsigned DLL** `[VERIFIED 2026-11-22 ctypes load]`.
5. **Simulator probe:** all six hand-built levels give the expected verdict with the C++ core (§3); Python
   agrees except that it ran out of time on the ship level at cap 4000. Three important caveats:
   - With the frontier cap of 256 (the README example and the `FastSimulator`/scripts default), the search
     returned **false negatives**: two passable orb layouts were reported as failing, and passed at cap 4000.
   - **"Pass" means "alive at the goal x", not "took the intended route"**: early versions of two levels
     "passed" by flying over the cube portal and by dodging a gravity portal and falling into the sky.
   - The Python engine manages roughly **12k–173k simulated steps per second** depending on mode and machine
     load; the C++ core is **9–43× faster** on the same searches (§3.2).
6. **gdforge** writes a 17-key `.gmd` plist with a **plain** (uncompressed) `k4` level string and `k45` =
   custom song ID, and copies the audio to `%LOCALAPPDATA%\GeometryDash\<song_id>.mp3` (§6). Its physics
   constants agree with gd-levelgen's to within 2–4%, and its cube-jump arc to within 1% (§5).
7. **Recommendation** (§7): reuse gd-levelgen's codec and object tables, wrap its simulator (Python reference
   plus an MSVC-built core), build our own small gameplay tokenizer later, and build our own exporter using
   gdforge and `gd_save.py` as references.

---

## 1. Briefing check (MASTER_PROMPT §3.3)

### 1.1 Codec — `gdgen/levelstring.py`

| Claim | Label | Evidence |
|---|---|---|
| Converts compressed server/storage form ↔ raw `header;obj;obj;…` text ↔ dicts | VERIFIED | `decode_level_string` (36), `encode_level_string` (46: `urlsafe_b64encode(gzip(text))`), `parse_level` (60), `serialize_level` (71) `[VERIFIED 2026-11-22 read]` |
| Key `1` = ID, `2` = x, `3` = y | VERIFIED | module docstring lines 3–4; `gdgen/sim/level.py:15` (`KEY_ID, KEY_X, KEY_Y = "1", "2", "3"`) |
| One grid block = 30 units | VERIFIED | `levelstring.py:4`, `sim/level.py:3`, `sim/physics.py:3` |
| Handles gzip, zlib and old uncompressed strings | VERIFIED | `zlib.decompress(blob, 15 \| 32)` (22, 33) auto-detects gzip and zlib headers; uncompressed strings starting `kS`, `kA` or `1,` are accepted (27) |
| Level-string y is relative to the floor | VERIFIED (new) | `sim/level.py:4-5,35,141`: `LEVEL_Y_OFFSET = 90` is added on load; ground-row objects sit at y = 15 |
| Round trip on real objects | VERIFIED | `tests/test_codec.py` (6 tests) pass on Windows; our probe round-trips each fixture through `serialize_level` → `parse_level` |

Caveat: `serialize_level` always appends a trailing `;` and keeps the dict order. Keys are strings and values
are not normalised, so `decode → encode` is byte-identical only if the input used the same formatting
`[VERIFIED read 67-72]`.

### 1.2 Object table — `gdgen/data/objects_2.2081.json`

| Claim | Label | Evidence |
|---|---|---|
| Holds per-object type, hitbox multipliers, sizes and radii | VERIFIED | Each entry has `id, frame, class, type_id, type, hitbox_mul, radius, size_override, default_color, sprite_size`; the top level holds `game_version: "2.2081"` and **4,092 objects** `[VERIFIED 2026-11-22 json load]` |
| Types | VERIFIED | 3,255 Decoration, 346 Solid, 145 Collectible, 126 Modifier, 94 Hazard, 74 Slope, 7 Special, 5 AnimatedHazard, plus one entry per special type (portals, rings, pads) |
| Extraction method | REPORTED | `gdgen/objects.py:1` says the table was "extracted from the game by re/extract_objects.py"; that script is not in the repo |
| Known hitboxes match the game | REPORTED, checked by test | `tests/test_objects.py` (21 tests: spike 6×12, half spike 6×5.6, small spike 4×7.6, yellow pad 25×4, yellow orb 36×36, cube portal 34×86 …) pass `[VERIFIED 2026-11-22 pytest]`; the values themselves come from the author |

Speed portals have type `Modifier` in the JSON. They become category `speed` only through
`SPEED_PORTAL_IDS = {200: 0.5, 201: 1.0, 202: 2.0, 203: 3.0, 1334: 4.0}` (`objects.py:39`). Triggers are
`Modifier` objects or objects whose sprite starts with `edit_e` (`objects.py:78`). That rule matters because the
area triggers 3006–3008 have type `Solid` in the JSON.

### 1.3 Key table — `re/keys/object_keys_2.2081.tsv`

| Claim | Label | Evidence |
|---|---|---|
| "517 object property keys mapped to internal field names" | VERIFIED with correction | **517 rows, 516 distinct keys**: key 488 appears twice (`LabelGameObject` and `TextGameObject` `m_kerning`). Format: `key<TAB>class<TAB>C++ field` with no header row. Keys range 1–599 `[VERIFIED 2026-11-22 wc/cut/sort/uniq]` |
| Coverage | **Gap** | Keys **2, 3, 4, 5, 6, 7, 8, 9, 29, 32, 36 and 54 are not in the table**, so position, flip, rotation and legacy scale are missing. The codec and simulator hard-code them instead: 2 = x, 3 = y, 4 = flip X, 5 = flip Y, 6 = rotation in degrees clockwise, 32 = uniform scale (`sim/level.py:15-16`), and 29 = move Y (`sim/triggers.py:169`) |
| Classes | VERIFIED | 96 EffectGameObject, 63 AdvancedFollowTriggerObject, 47 EnterEffectObject, 40 GameObject, 39 SFXTriggerGameObject … (40 classes) |

Keys the simulator reads (all present in the TSV unless marked): 1 `m_objectID`; 10 `m_duration`;
11 `m_isTouchTriggered`; 28 `m_moveOffset` (x); 29 move y (missing); 30 `m_easingType`; 51 `m_targetGroupID`;
54 teleport y offset (missing); 56 `m_activateGroup`; 57 `m_groups`; 58 `m_lockToPlayerX`; 59 `m_lockToPlayerY`;
62 `m_isSpawnTriggered`; 63 `m_spawnDelay`; 85 `m_easingRate`; 99 `m_isMultiActivate`; 100 `m_useMoveTarget`;
111 `m_cameraIsFreeMode` (used as the mode portal's free-mode flag); 121 `m_isNoTouch`; 128/129 `m_scaleX/Y`;
134 `m_isPassable`; 143 `m_moveModX`; 345–354 and 443 teleport options `[VERIFIED 2026-11-22 grep]`.
Key 155 (written on every object by gdforge) is `m_mainColorKeyIndex`. gd-levelgen's tokenizer drops it as a
"color-key cache" (`tokens.py:53`).

### 1.4 Simulator — `gdgen/sim/`

| Claim | Label | Evidence |
|---|---|---|
| Port of GD **2.2081** classic-mode physics | REPORTED / VERIFIED target | `physics.py:1` "GD 2.2081 (Windows), transcribed from the game's code"; addresses such as `0x140388d80` are cited. Fidelity to the game is the author's claim |
| **240 Hz** steps | VERIFIED | `physics.py:11-13`: `STEP_SECONDS = 1/240`, `DT60 = 0.25` (4 steps per 60-fps frame), `DTJ = 0.225`; `triggers.py:21` `TICKS_PER_SECOND = 240` |
| All eight modes incl. Swing | VERIFIED | `physics.py` handles cube, ship, ball, ufo, wave, robot, spider, swing; `fast.py:31` `MODES` |
| Orbs | VERIFIED | `collide.py:23-24`: yellow, pink, red, blue (`GravityRing`), green, black (`DropRing`), custom/toggle (`CustomRing`, does nothing physically, 554), spider, dash, gravity dash, teleport orb |
| Pads | VERIFIED | yellow, pink, red (`collide.py:22`), blue (`GravityPad`, 499), spider (513) |
| Portals | VERIFIED, with gaps | mode (490), gravity normal/inverse/toggle (482), size (519), speed (522), teleport (510). **Mirror portals (45/46) and the solo portal (287) have no branch in `_activate` and are ignored silently.** In the game, mirror portals flip the view, not the physics `[ASSUMPTION: test in game during M1]` |
| Slopes, dash orbs, spider teleport | VERIFIED code exists | `collide.py:349` (spider teleport), `462` (dash), `600-760` (slopes, "spec §21 plus trace-verified corrections") |
| **Dual** | **CONTRADICTED** | `collide.py:6-7`: "Not simulated yet … dual mode (spec §20)"; `UNSUPPORTED_TYPES = {"DualPortal": "dual"}` (25, 286-288) skips the portal and notes it. The C++ core does the same (`gdsim.cpp:909`). The header's `kA8` is parsed into `Level.start_dual` but never used. The README's "dual mode" claim is wrong for this commit |
| Triggers: toggle/move/stop/spawn simulated | VERIFIED | `triggers.py:24`: `MOVE, TOGGLE, SPAWN, STOP = 901, 1049, 1268, 1616` |
| Rotate/follow/scale/area/keyframe **not** simulated | VERIFIED, and broader | `triggers.py:25-27`: 1346 rotate, 1347 follow, 1814 follow player Y, 2067 scale, 3006/3007/3008 area move/rotate/scale, 3016 advanced follow, 3033 keyframe. **Gameplay objects in groups these triggers drive are dropped from the level** (`level.py:205-223`), which makes the simulator lenient (it can pass a level the game would fail). Further approximations: touch-triggered triggers fire by x, and move triggers with lock-to-player-Y or move-to-target are not simulated (`triggers.py:8-10,166-174`) |
| Python reference + C++ core (`gdsim.cpp`) | VERIFIED | `gdsim.cpp` (1,820 lines) "transcribed line by line" from the Python (lines 1-5) |
| Core "compiled with g++ on first import" | VERIFIED with correction | Compiled on **first use** (`fast.library()` → `_compile()`), not on import. See §2.2 |
| "16–30× faster" | REPORTED; consistent with our measurement | README line 26; we measured 9–43× on Windows with the MSVC build (§3.2) |
| "bit-identical to Python by test" | **VERIFIED on Windows** | `tests/test_fast_sim.py` (103 tests, incl. per-step state comparison over random levels) pass against our MSVC build (§2.3) |
| `FastSimulator(level).find_path(...)` | VERIFIED | `fast.py:267`: `find_path(goal_x=None, max_ticks=None, input_period=1, max_frontier=256, time_limit=None, bucket=True) -> SearchResult`. `SearchResult` (`search.py:21-27`) = `passed: bool, max_x: float, ticks: int, inputs: list[bool]` (hold flag per tick of the best path), `frontier_peak: int`. Defaults: `goal_x = level.length` (max right edge of collidable, non-speed objects, `level.py:106`), `max_ticks = goal / (0.7·5.98·0.25) + 240` |
| Python equivalent | VERIFIED | `search.find_path(initial, step, goal_x, max_ticks, input_period=1, max_frontier=4000, key=None, time_limit=None, bucket=None)`; pass `key=sim.key, bucket=sim.bucket` (`collide.py:822-833`). **Note the different default caps: 4000 in Python, 256 in C++ and in every script** (`scripts/evaluate.py:128`, `generate.py:366`, `diag_sim.py:143`) |
| Python fallback when no compiler | VERIFIED, partial | Only `gdgen/evaluate.py:42-48` (`simulate()`) falls back to the Python engine. `FastSimulator(...)` itself raises `RuntimeError("no C++ compiler found for the simulator core (set CXX)")` (`fast.py:105`) |
| Replay Geode mod checks the simulator tick by tick | VERIFIED code exists; results REPORTED | `replay-mod/src/main.cpp` logs per-step state to CSV; `scripts/compare_trace.py` compares. No traces are in the repo |
| `re/physics_spec.md` not in the public repo | VERIFIED | `git ls-files re` → only `re/keys/object_keys_2.2081.tsv`; `.gitignore` excludes `/re/*` except `keys/`. It is referenced by `physics.py:3`, `collide.py:1`, `gdsim.cpp:3` and the **Russian** README (lines 4, 84). Line 4 says it is excluded on purpose. The English README does not mention it |

Search details that matter for a validator `[VERIFIED read search.py]`:
- Breadth-first over ticks; every surviving state branches on hold/release every `input_period` ticks.
- States with equal `Simulator.key` are merged. The key is "coarse on purpose" (`collide.py:822-829`:
  y rounded to 0.5 units, y-velocity to 0.25, plus mode, flags and so on). A merged-away state could in principle
  have survived where its representative dies, so even an unpruned "fail" is not a strict proof.
- When the frontier exceeds `max_frontier`, `_prune` keeps an even spread per bucket (mode, gravity, mini,
  speed, 10-unit height band). Pruned searches can miss paths (§3.2).
- `time_limit` is only checked every 64 ticks (`search.py:73`), so a large frontier overshoots it a lot.

### 1.5 Known limitations (README "Results")

All `[REPORTED README lines 153-217]`, not reproduced (needs the crawled data and a GPU):
- the simulator finds a path through 18% of 300 random featured levels (25% with gameplay objects only);
  87% of deaths come from objects; 33% of killers are moved by triggers; many are scaled/rotated/hidden;
- the `m1` model (335.3M parameters, 2.1B tokens, 7.7 h on one RTX PRO 6000) made levels with almost no
  hazards, orbs, pads or portals;
- 8 levels took 80 minutes on one GPU; 1 layout and 24 decoration decode errors.

### 1.6 Tokenizer — `gdgen/tokens.py`

| Claim | Label | Evidence |
|---|---|---|
| Two streams, layout and decoration | VERIFIED | `STREAM_TOKENS` (`tokens.py:70`); `objects.is_layout` (`objects.py:109`) |
| 300-unit segments, quarter-unit x | VERIFIED | `Q = 4`, `SEG_Q = 300 * Q` (`tokens.py:45-46`) |
| Grammar mask at decode time | VERIFIED code exists | `gdgen/model/grammar.py:43 class Grammar` |
| Vocabulary of 63,146 tokens | VERIFIED | `len(vocab_v1.json["tokens"]) = 63146` |
| Conditioning: stars, demon, epic, length | VERIFIED | `META_TOKENS` (`tokens.py:71-72`): stars 0–10, demon 0–6, epic 0–3, len 0–5; 512 reserved tokens (73) |

### 1.7 Music conditioning — `gdgen/music.py`

| Claim | Label | Evidence |
|---|---|---|
| Per segment: loudness, onset density, bass in 8 levels, plus beat cells | VERIFIED | `music.py:6-10,26,98-102`: `MU:e`, `MU:o`, `MU:l` in 0–7; `MU:b` = the beat's 30-unit cell (0–9) |
| Time ↔ x through speed portals and the song offset `kA13` | VERIFIED | `LevelClock` (47-70) integrates `x_speed` between speed portals (no-touch portals ignored, 40); song time = level time + header `kA13` (112) |
| Speed constants | VERIFIED | `HEADER_SPEEDS = [0.9, 0.7, 1.1, 1.3, 1.6]` (`kA4` → internal speed), `PORTAL_SPEED`, `X_MUL` (23-25); `x_speed(s) = s · X_MUL[s] · 0.25 · 240` (29-31). Same constants as `physics.py:17-23`. Table in §5 |
| Audio processed on Kaggle and deleted | REPORTED | README lines 387-389 |

### 1.8 Export paths

| Claim | Label | Evidence |
|---|---|---|
| A Geode mod imports `.txt` level strings into *Create → My Levels* | VERIFIED code; correction | There is **one** mod, `gdgen.replay` (`replay-mod/mod.json`): `"geode": "5.11.1"`, `"gd": {"win": "2.2081"}`. Import is a side job of the replay mod: every 2 s it turns `<dir>/import/<name>.txt` into a level via `GameLevelManager::createNewLevel()` and renames the file to `.imported` (`main.cpp:195-215`). `<dir>` = `%GDGEN_REPLAY_DIR%`, default `D:/gd-levelgen/replay` (58-61) |
| Build needs | VERIFIED | MSVC 2022 + CMake ≥ 3.21 + Geode SDK (`CMakeLists.txt`, `build.bat`). No prebuilt `.geode` file is in the repo. It will not load on GD 2.209x without a rebuild against Geode 6 (see `game-version-and-export.md` §2) |
| `scripts/gd_save.py` writes `CCLocalLevels.dat`; game closed; backs up first | VERIFIED, with a Windows bug | Refuses while `GeometryDash.exe` runs (`tasklist`, 35-37, 115-116). Decodes the save (XOR 11 → base64 → gzip/zlib, 40-42), prepends levels to `LLM_01`, re-encodes, checks the result decodes, then copies both `CCLocalLevels*.dat` to `replay/save_backup/<time>/` before writing (119-123). **`save_dir()` calls `wslpath` (31-32), so it only runs under WSL**; on native Windows it raises `FileNotFoundError` `[VERIFIED read; wslpath is not on this machine]`. Level entry keys: `kCEK=4, k2=name, k4=level string, k5="gdgen", k13=true, k21=2, k16=1, k50=<LLM_02>` (67-84). Comment: `LLM_02` is "47 for 2.2081, 51 for the October 2026 build" (63) |

---

## 2. Test suite on Windows

### 2.1 Plain run (no C++ library)

```text
cd external\gd-levelgen
set PYTHONDONTWRITEBYTECODE=1
..\..\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests -rs --continue-on-collection-errors
```

Result `[VERIFIED 2026-11-22 run, 90 s]`:

```text
SKIPPED [60] tests\test_fast_sim.py:150: no C++ compiler for the simulator core
SKIPPED [1] tests\test_fast_sim.py:166: ...   SKIPPED [40] ...:186   SKIPPED [1] ...:201   SKIPPED [1] ...:219
79 passed, 103 skipped, 4 errors in 90.37s
```

Without `--continue-on-collection-errors`, pytest stops at the first collection error and runs nothing
(`Interrupted: 4 errors during collection`).

| Group | Files | Tests | Result on Windows |
|---|---|---|---|
| Pure Python | test_codec 6, test_evaluate 3, test_mechanics 6, test_objects 21, test_sim 10, test_tokens 7, test_triggers 26 | 79 | **79 passed** |
| C++ core | test_fast_sim | 103 | skipped ("no C++ compiler"); **103 passed** with the MSVC DLL (§2.3) |
| Needs torch | test_batch 2, test_generate 6, test_model 7, test_music 5 | 20 (counted from `def test_`, no parametrize) | **collection errors**: `OSError: [WinError 4551] An Application Control policy has blocked this file. Error loading "...\torch\lib\torch_python.dll"`; later files then fail with `ImportError: torch can only be initialized once per process` |

182 tests do not need torch, 202 in total (matches README line 244). The briefing's "179" is a slightly
different count. `test_music.py` imports torch at the top although `gdgen/music.py` itself does not need it.
There were no other Windows-specific failures.

### 2.2 How the C++ core is built and loaded

`[VERIFIED 2026-11-22 read gdgen/sim/fast.py:97-148]`
- `library()` (cached) loads `$GDGEN_SIM_LIB` if set; otherwise `_compile()` runs.
- `_compile()` looks for `$CXX`, `g++`, `c++` or `clang++` on PATH and runs
  `<cxx> -O2 -std=c++17 -shared -fPIC -ffp-contract=off -fno-fast-math -o libgdsim-<sha1[:12]>.so gdsim.cpp` into
  `gdgen/sim/core/build/` (or `$GDGEN_SIM_BUILD`). The output is keyed by a hash of the source.
- The library is loaded with `ctypes.CDLL`, and the ABI version and struct sizes are checked.
- With no compiler it raises `RuntimeError`; `available()` turns that into `False`. Tests skip, `evaluate.simulate()`
  falls back to Python, and direct `FastSimulator(...)` calls fail.
- The g++-style flags do not work with MSVC `cl`, and MSVC does not export `extern "C"` functions without
  `__declspec(dllexport)` or a `.def` file. So even with `CXX=cl` the automatic build cannot work on Windows.

### 2.3 MSVC build experiment (one-off, outside the clone)

MSVC Build Tools 2022 are installed at `C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools`
(`cl.exe` 14.44.35207, Windows Kits 10), but not on PATH `[VERIFIED 2026-11-22 vswhere + find]`. A Rust MSVC
toolchain (rustc 1.100.0) is also installed. Nothing was installed for this test.

Build (files in the session scratchpad; nothing written to the clone):

```bat
rem gdsim.def: LIBRARY gdsim_msvc / EXPORTS gd_abi_version gd_obj_rec_size gd_state_view_size gd_level_new
rem            gd_level_set_engine gd_level_free gd_initial gd_step gd_state_free gd_state_view gd_find_path gd_unsupported
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
cl /nologo /O2 /std:c++17 /EHsc /fp:precise /LD <clone>\gdgen\sim\core\gdsim.cpp /Fe:gdsim_msvc.dll /link /DEF:gdsim.def
```

Results `[VERIFIED 2026-11-22 run]`:
- It compiles with no warnings at MSVC's default warning level into a 303,616-byte DLL. `Get-AuthenticodeSignature` reports `NotSigned`.
- `ctypes.CDLL(...)` **loads it with SAC on**: `gd_abi_version() = 2`, `ObjRec` 296 bytes, `StateView` 2488 bytes,
  the same sizes `fast.py` expects.
- `set GDGEN_SIM_LIB=<dll>` then `pytest -q -p no:cacheprovider tests/test_fast_sim.py` → **103 passed in 44.4 s**.
  This includes `test_steps_match_python` (60 random levels, bit-identical states every step) and
  `test_searched_paths_step_alike`.
- `/fp:precise` without `/fp:contract` should generate no FMA contractions in VS 2022, the equivalent of
  `-ffp-contract=off` `[ASSUMPTION: recalled from Microsoft's /fp documentation, not re-read here]`. The
  bit-identity tests passing is the evidence that matters. Python's `math` module and this DLL both use the
  Windows UCRT maths library, which probably helps `[ASSUMPTION]`.

So the earlier assumption that "a locally compiled unsigned DLL would be blocked like torch" is **wrong on this
machine**. Why SAC blocks `torch_python.dll` but not this DLL is not established
`[ASSUMPTION: SAC's reputation check treats binaries produced locally by an installed, signed compiler
differently from downloaded, unsigned wheels; re-test after Windows updates, and keep the Python engine as the
fallback]`.

---

## 3. Simulator probe on hand-built levels

Script: `scripts/m0_sim_probe.py`. Fixtures (our own content, raw level text):
`tests/fixtures/levels/m0_{flat_spike,tall_wall,orb_spike_pit,ship_tunnel,gravity_speed,impossible_spikes}.txt`.
Full per-run output: `runs/m0_sim_probe/results.json` and `stdout.txt` (git-ignored).

```text
.venv\Scripts\python.exe scripts\m0_sim_probe.py                                  # Python engine, caps 256 and 4000
set GDGEN_SIM_LIB=<path>\gdsim_msvc.dll
.venv\Scripts\python.exe -u scripts\m0_sim_probe.py --engines python cpp --frontiers 256 4000 --time-limit 120
```

Header used by every fixture: `kA2,0,kA3,0,kA4,0,kA8,0,kA11,0` (cube, not mini, 1x, not dual, normal gravity),
the start-state keys `build_level` reads (`sim/level.py:236-247`). The game may need more header keys to open a
level; that is M1 work. Objects use grid cells (x = 15 + 30·col, y = 15 + 30·row). Search settings:
`input_period = 1`, `key = sim.key`, `bucket = sim.bucket`, goal = a column a few blocks past the last obstacle.
Every found input sequence (from either engine) was replayed on a fresh Python simulator; none of the replays
died, and the C++ paths replay identically in Python. The replay also records where mode, gravity and speed
change and checks the expected end state.
Verdict: `pass`; `fail` only if the search was neither pruned (`peak < cap`) nor timed out; otherwise `unknown`.

### 3.1 Levels

| Fixture | Content | Expect |
|---|---|---|
| `m0_flat_spike` | one spike (8) at col 12 | pass |
| `m0_tall_wall` | blocks (1) at col 12, rows 0–2 (90 units; a cube jump peaks at ~64) | fail |
| `m0_orb_spike_pit` | 7 spikes at cols 12–18, yellow orb (36) at col 15 row 2. Control (not saved): the same spikes without the orb | pass (control: fail) |
| `m0_ship_tunnel` | ship portal (13) col 8 row 1; block ceiling at row 5 cols 10–48; floor pillar col 20 rows 0–1; hanging pillar col 30 rows 3–4; floor pillar col 40 rows 0–1; low ceiling rows 3–4 at cols 49–53 that forces the ship down; cube portal (12) col 52 row 1 | pass, ending as cube |
| `m0_gravity_speed` | 2x portal (202) col 6; inverse gravity portal (11) col 15; block ceiling at row 4 cols 14–45; spike rotated 180° (key 6) hanging at col 26 row 3; normal gravity portal (10) col 40 row 2; 1x portal (201) col 50 | pass, ending as cube, normal gravity, 1x |
| `m0_impossible_spikes` | 6 spikes in a row at cols 12–17, 1x | fail |

### 3.2 Results

`[VERIFIED 2026-11-22 run: m0_sim_probe.py --engines python cpp --frontiers 256 4000 --time-limit 120, exit 0]`.
"Presses" = separate button presses in the best path (in a failed search, the furthest attempt). Time = wall clock
of the search only. Python steps/s = simulated states advanced per second. `*` = frontier hit the cap (pruned).

| Level (goal x) | Cap | Python: verdict, max x, presses | Python time (steps/s) | C++: verdict, presses | C++ time | Peak |
|---|---|---|---|---|---|---|
| flat_spike (615) | 256 | pass, 615.4, 3 | 1.24 s (173k) | pass, 2 | 0.13 s | 256* |
| | 4000 | pass, 615.4, 1 | 2.03 s (155k) | pass, 1 | 0.15 s | 480 |
| tall_wall (615) | 256 | unknown, 354.4, 0 | 3.30 s (36k) | unknown, 0 | 0.08 s | 256* |
| | 4000 | **fail**, 354.4, 0 | 3.02 s (61k) | **fail**, 0 | 0.09 s | 477 |
| orb_spike_pit (795) | 256 | pass, 795.8, 2 | 5.62 s (44k) | pass, 23 | 0.19 s | 256* |
| | 4000 | pass, 795.8, 2 | 7.40 s (47k) | pass, 2 | 0.27 s | 656 |
| orb control, no orb (795) | 256 | unknown, 467.4 | 2.99 s (47k) | unknown | 0.09 s | 256* |
| | 4000 | **fail**, 467.4 | 3.76 s (57k) | **fail** | 0.11 s | 477 |
| ship_tunnel (1755) | 256 | pass, 1755.2, 239; route ship @ x 223 → cube @ x 1544 | 22.0 s (30k) | pass, 271; same route | 1.03 s | 256* |
| | 4000 | **unknown (timed out at 120.5 s)**, 749.1 | 120.5 s (27k; 3.25 M steps) | pass, 197; same route | 17.2 s | 4000* |
| gravity_speed (1695) | 256 | pass, 1695.9, 1; route 2x @ 157 → upside down @ 438 → normal @ 1189 → 1x @ 1486 | 6.84 s (47k) | pass, 1; same route | 0.29 s | 256* |
| | 4000 | pass, 1695.9, 1; same route | 6.77 s (51k) | pass, 1; same route | 0.30 s | 480 |
| impossible_spikes (735) | 256 | unknown, 467.4 | 2.84 s (50k) | unknown | 0.09 s | 256* |
| | 4000 | **fail**, 467.4 | 3.66 s (58k) | **fail** | 0.11 s | 477 |

Other measurements from the same run: the failing cube levels die at x = 354.4 (against the wall) and 467.4
(on the spikes). A one-trajectory Python run (no search, 20,000 ticks = 83 s of game time) took 0.25 s
(81k ticks/s); an earlier run on a quieter machine reached 197k ticks/s.

**C++ vs Python on the same search:** 9–43× faster (median about 30×). On the ship level at cap 4000, Python ran
out of time at 43% of the level while C++ finished in 17 s. This fits the README's "16–30×".

### 3.3 Jump calibration (Python engine, one-tick tap on flat ground)

`[VERIFIED 2026-11-22 m0_sim_probe.py jump_calibration]`. These are simulator numbers; their match with the game
is gd-levelgen's claim `[REPORTED]`, and for 2.209x it is unverified.

| Speed (`kA4`) | Internal speed | Apex (units) | Air time | Jump length |
|---|---|---|---|---|
| 0.5x (1) | 0.7 | 58.66 | 100 ticks = 0.417 s | 104.65 units = 3.49 blocks |
| 1x (0) | 0.9 | 63.85 | 103 ticks = 0.429 s | 133.72 units = 4.46 blocks |
| 2x (2) | 1.1 | 66.96 | 106 ticks = 0.442 s | 171.11 units = 5.70 blocks |
| 3x (3) | 1.3 | 64.42 | 103 ticks = 0.429 s | 200.85 units = 6.70 blocks |
| 4x (4) | 1.6 | 64.42 | 103 ticks = 0.429 s | 247.20 units = 8.24 blocks |

The measured x speeds (units per second over the jump) equal the table in §5 exactly.

### 3.4 What the probe shows

- **Correct verdicts** for all six levels once the search is not pruned (cap 4000; frontier peaks 395–656 on
  the cube levels).
- **"Passed" only means "alive at the goal x", not "took the intended route".** In the first versions of two
  levels the search found shortcuts `[VERIFIED 2026-11-22 replay trace]`:
  - the ship flew **over** the final cube portal and reached the goal as a ship;
  - the upside-down cube jumped **under** the blue gravity portal (then at row 3). After the ceiling ended it
    fell upwards into the sky (y = 531 at x = 1610) and still "passed", because out-of-bounds only kills
    above `max_gameplay_y` = 2800.

  The fixtures now force both portals (a low ceiling before the cube portal; the blue portal at row 2), and the
  probe replays each path and checks the end state (mode, gravity, speed). **Our validator must check the
  planned route (portal activations and mode timeline), not just reaching the end.**
- **False negatives at cap 256.** In a first probe version (orb at col 14 row 2), the level failed at cap 256
  and passed at cap 4000 (peak 1,274). The same happened with the orb at col 13 row 2 (peak 1,711). Eight
  spikes with one orb failed even unpruned. `[VERIFIED 2026-11-22 scratch runs of run_level() with caps
  256/4000/100000]`. **A "fail" verdict is only meaningful when `frontier_peak < max_frontier`.**
  gd-levelgen's own "18% of featured levels" figure came from cap-256 searches (`scripts/diag_sim.py:143`,
  `evaluate.py:128` defaults), so part of that low rate may be search pruning rather than missing mechanics
  `[ASSUMPTION: re-run a sample at a large cap once we have levels]`.
- **Flying modes blow up the frontier.** Ship states differ in y and y-velocity at almost every tick, so the
  frontier sits at the cap for the whole section (peak = cap at 256 and at 4000). An effectively uncapped Python
  run (cap 100,000, `time_limit` 300 s) on the first version of `m0_ship_tunnel` was still running after more than
  6 CPU-minutes (566 MB) and was stopped. `time_limit` is overshot because it is checked only every 64 ticks.
- **Python speed** is about 12k–173k steps per second over all runs. Cube searches run faster than ship
  searches, and timings varied by up to 5× between runs because other jobs were running on the 6-thread
  machine (CPU load about 48% during the runs). A straight one-trajectory run reached 71k–197k steps/s.
  For a 60–90 s level, a cap-4000 Python search of a flying section is impractical; the C++ core is needed.

---

## 4. Object taxonomy for M1

All rows `[VERIFIED 2026-11-22 objects_2.2081.json + gdgen/objects.py load_objects()]`. "Hitbox" is the unrotated,
unscaled hitbox in units (`ObjectInfo.hitbox` = size × `hitbox_mul`, or 2 × radius). Colour names are
community naming `[REPORTED]`; the table itself only gives the type names. "Sim" = how
`gdgen/sim/collide.py` treats it at commit 9496709.

### 4.1 Solids and hazards

| ID | Sprite | JSON type | Category | Hitbox | Sim |
|---|---|---|---|---|---|
| 1 | square_01 | Solid | solid | 30 × 30 | yes (default block) |
| 2, 3, 4, 6, 7 | square_02…07 | Solid | solid | 30 × 30 | yes (5 is Decoration) |
| 40 | plank_01 | Solid | solid | 30 × 14 | yes (slab) |
| 62 | square_b_01 | Solid | solid | 30 × 16 | yes |
| 468 | blockOutline_02 | Solid | solid | 30 × 1.5 | yes (thin line) |
| 143 | brick_02 | Breakable | solid | 30 × 30 | yes (breakable) |
| 8 | spike_01 | Hazard | hazard | 6 × 12 | yes (full spike) |
| 39 | spike_02 | Hazard | hazard | 6 × 5.6 | yes (half spike) |
| 103 | spike_03 | Hazard | hazard | 4 × 7.6 | yes (small spike) |
| 392 | spike_04 | Hazard | hazard | 2.6 × 4.8 | yes (tiny spike) |
| 135 / 1715 / 446 / 447 | pit_b_01 / pit_01 / pit_06 / pit_06_2 | Hazard | hazard | hitbox_mul 0.3 × 0.4 (447: 0.2 × 0.4) | yes (ground-spike pits) |
| 177–179, 216–218, 458 | ice / colour spikes | Hazard | hazard | as 8/39/103/392 | yes |
| 144, 145, 459 | invisible spikes | Hazard | hazard | as 8/103/392 | yes (avoid: invisible) |
| 191, 198, 199 | fakeSpike | Decoration | deco | — | not collidable (fake spikes) |
| 88, 89, 98, 1706 | saws | Hazard | hazard | circle r = 32.3 / 21.6 / 11.925 / 21.6 (test_objects) | yes (circle test, `kA39` switches the formula) |

Slopes: 74 `Slope` objects (for example 309 `blockOutline_14`, used by gdforge as wave ramps) are simulated per
spec §21 (`collide.py:600-760`). They are out of the M1 subset until we test them in game.

### 4.2 Orbs, pads and portals

| ID | Sprite | JSON type | Category | Hitbox | Sim |
|---|---|---|---|---|---|
| 36 | ring_01 | YellowJumpRing | orb | 36 × 36 | yes |
| 141 | ring_03 | PinkJumpRing | orb | 36 × 36 | yes |
| 1333 | ring_02 | RedJumpRing | orb | 36 × 36 | yes |
| 84 | gravring_01 | GravityRing (blue) | orb | 36 × 36 | yes |
| 1022 | gravJumpRing_01 | GreenRing | orb | 36 × 36 | yes |
| 1330 | dropRing_01 | DropRing (black) | orb | 36 × 36 | yes |
| 1704 | dashRing_01 | DashRing (green dash) | orb | 36 × 36 | yes |
| 1751 | dashRing_02 | GravityDashRing (pink/magenta dash) | orb | 36 × 36 | yes |
| 3004 | spiderRing | SpiderOrb | orb | 36 × 36 | yes |
| 1594, 3643 | ring_custom_01 / edit_ePlayerTouchBtn | CustomRing (toggle orb) | orb | 36 × 36 / 30 × 30 | no physical effect (`collide.py:554`) |
| 3027 | teleportRing | TeleportOrb | orb | 36 × 36 | yes |
| 35 | bump_01 | YellowJumpPad | pad | 25 × 4 | yes |
| 140 | bump_03 | PinkJumpPad | pad | 25 × 5 | yes |
| 1332 | bump_02 | RedJumpPad | pad | 29 × 7 | yes |
| 67 | gravbump_01 | GravityPad (blue) | pad | 25 × 6 | yes |
| 3005 | spiderBump | SpiderPad | pad | 28.5 × 15 | yes |
| 12 | portal_03 | CubePortal | portal_mode | 34 × 86 | yes |
| 13 | portal_04 | ShipPortal | portal_mode | 34 × 86 | yes |
| 47 | portal_07 | BallPortal | portal_mode | 34 × 86 | yes |
| 111 | portal_10 | UfoPortal | portal_mode | 34 × 86 | yes |
| 660 | portal_13 | WavePortal | portal_mode | 34 × 86 | yes |
| 745 | portal_14 | RobotPortal | portal_mode | 34 × 86 | yes |
| 1331 | portal_17 | SpiderPortal | portal_mode | 34 × 86 | yes |
| 1933 | portal_18 | SwingPortal | portal_mode | 44.5 × 85.5 (sprite size; no override) | yes |
| 10 | portal_01 | NormalGravityPortal (blue) | portal_gravity | 25 × 75 | yes |
| 11 | portal_02 | InverseGravityPortal (yellow) | portal_gravity | 25 × 75 | yes |
| 2926 | portal_19 | GravityTogglePortal | portal_gravity | 34.25 × 77.5 | yes |
| 99 | portal_08 | RegularSizePortal | portal_size | 31 × 90 | yes |
| 101 | portal_09 | MiniSizePortal | portal_size | 31 × 90 | yes |
| 45 | portal_05 | InverseMirrorPortal | portal_mirror | 44 × 92 | ignored |
| 46 | portal_06 | NormalMirrorPortal | portal_mirror | 44 × 92 | ignored |
| 286 | portal_11 | DualPortal | portal_dual | 41 × 91 | **not simulated** (noted as `unsupported["dual"]`) |
| 287 | portal_12 | SoloPortal | portal_dual | 41 × 91 | ignored |
| 200 | boost_01 | Modifier | speed 0.5x | 35 × 44 | yes |
| 201 | boost_02 | Modifier | speed 1x | 33 × 56 | yes |
| 202 | boost_03 | Modifier | speed 2x | 51 × 56 | yes |
| 203 | boost_04 | Modifier | speed 3x | 65 × 56 | yes |
| 1334 | boost_05 | Modifier | speed 4x | 69 × 56 | yes |
| 747, 2902 | portal_15 | TeleportPortal | teleport | 25 × 90 | yes (key 54 = y offset) |
| 31 | edit_eStartPosBtn | Modifier (StartPosObject) | start_pos | — | not simulated |

The briefing asked for a separate "spider orb if any": it exists (3004). There is no separate "dash orb
green/pink" pair beyond 1704/1751. A portal or orb only acts if the player's 30 × 30 box overlaps its hitbox
(`collide.py:278`). A cube running on the ground occupies world y 90–120, so a mode portal (86 tall) must sit at
row 1 (level y = 45, world 92–178); at row 2 (world 122–208) a cube that does not jump misses it
`[VERIFIED arithmetic from sim/level.py:141 and the hitboxes above]`.

### 4.3 Triggers the simulator supports

| ID | Sprite | Class | Sim | Keys read |
|---|---|---|---|---|
| 901 | edit_eMoveComBtn | EnhancedTriggerObject | yes (move) | 28/29 offset, 10 duration, 30 easing, 85 rate, 58 lock X, 143 mod X; 59/100 noted as unsupported |
| 1049 | edit_eToggleBtn | EffectGameObject | yes (toggle) | 56 activate group |
| 1268 | edit_eSpawnBtn | SpawnTriggerGameObject | yes (spawn) | 63 delay |
| 1616 | edit_eStopMoverBtn | TriggerControlGameObject | yes (stop) | 51 target |
| 1346, 1347, 1814, 2067, 3006–3008, 3016, 3033 | rotate, follow, follow-player-Y, scale, area ×3, advanced follow, keyframe | — | **no**; driven objects are dropped (lenient) | — |

All triggers also use 51 target group, 57 groups, 62 spawn-triggered and 11 touch-triggered (fires by x).
Recommendation for M1–M5: **no triggers in generated gameplay** until the in-game parity check passes.

### 4.4 Header keys the simulator reads (`sim/level.py:230-259`)

`kA2` start mode (0 cube … 7 swing, order `HEADER_GAMEMODES`), `kA3` mini, `kA4` speed (0 = 1x, 1 = 0.5x, 2 = 2x,
3 = 3x, 4 = 4x), `kA8` dual (parsed, ignored), `kA11` upside down, `kA32` fix gravity bug, `kA39` fix radius
collision, `kA36` spawn group, `kA22`/`kA37` (raise the out-of-bounds height). `kA13` = song offset
(`music.py:112`). What new 2.2 levels default to for `kA32`/`kA39` is unknown
`[ASSUMPTION: read the header of a level created in the developer's 2.209x editor during M1]`.

---

## 5. Speed constants

From `gdgen/sim/physics.py:17-23` (`SPEED_CONSTANTS[speed] = (jump accel, gravity, x multiplier)`) and
`gdgen/music.py:23-31`. x speed = `speed · xmul · 0.25` units per step × 240 steps/s
`[VERIFIED 2026-11-22 read + arithmetic; matches the probe's measured x speeds]`.

| Portal (ID) | `kA4` | Internal speed | xmul | Units/step | **Units/s** | Blocks/s | vs 1x |
|---|---|---|---|---|---|---|---|
| 0.5x (200) | 1 | 0.7 | 5.980002 | 1.046500 | **251.16** | 8.372 | 0.806 |
| 1x (201) | 0 | 0.9 | 5.7700018882751465 | 1.298250 | **311.58** | 10.386 | 1.000 |
| 2x (202) | 2 | 1.1 | 5.870002 | 1.614251 | **387.42** | 12.914 | 1.243 |
| 3x (203) | 3 | 1.3 | 6.000002 | 1.950001 | **468.00** | 15.600 | 1.502 |
| 4x (1334) | 4 | 1.6 | 6.000002 | 2.400001 | **576.00** | 19.200 | 1.849 |

Note that the "2x/3x/4x" names are not literal multiples of 1x.

**Cross-check with gdforge** (`settings.py:9`, `generator.py:83-85,437-439`, README table):

| Quantity | gdforge | gd-levelgen | Agreement |
|---|---|---|---|
| Base x speed | 311.58 units/s | 0.9 × 5.7700018882751465 × 0.25 × 240 = **311.5801** | exact |
| Gravity | 2727.35 units/s² | cube at 1x: 0.225 × 0.958199 per step on y-vel, y moves 0.225 × y-vel per step → 0.958199 × 0.225² × 240² = **2794.1** | gdforge 2.4% lower |
| Yellow orb / jump impulse | 590.85 units/s | 11.18003 × 0.225 × 240 = **603.7** (ring factor 1.0, `collide.py:47-48`) | gdforge 2.1% lower |
| Pink orb impulse | 590.85 × 0.71 = 419.5 (README says 418.50) | 603.7 × 0.72 (`collide.py:50`) = **434.7** | gdforge 3.5% lower |
| Fall-speed cap | 311.58 × tan 69° = **811.7** units/s | 15 × 0.225 × 240 = **810** (`physics.py:257`) | 0.2% |
| Cube jump (apex / air time / length at 1x) | 64.0 units / 0.433 s / 4.50 blocks (closed form) | 63.85 units / 0.429 s / 4.46 blocks (simulated, §3.3) | within 1% |

gdforge's two constants are each about 2% low but their ratio gives nearly the right arc. That fits
"fitted to observed in-game behaviour" `[REPORTED gdforge README]` and is an independent sanity check of
gd-levelgen's 1x physics.

---

## 6. gdforge

### 6.1 Minimal `.gmd` (from `gd_serialize.py:15-34`, `app.py:1259-1268`)

The file is `'<?xml version="1.0"?><plist version="1.0" gjver="2.0">' + "<dict>…</dict>" + '</plist>'` on a
single line, UTF-8, values XML-escaped. Keys in write order `[VERIFIED 2026-11-22 read]`; meanings are
`[REPORTED GDDocs docs/resources/client/level.md, accessed 2026-11-22]` unless marked:

| Key | Tag | Value | Meaning |
|---|---|---|---|
| `kCEK` | `<i>` | 4 | object class = GJGameLevel (not in GDDocs; gd_save.py:76 says "GJGameLevel") |
| `k2` | `<s>` | level name (default "Auto Map") | level name |
| `k4` | `<s>` | **plain** level text: header + objects, **not** base64/gzip | level string |
| `k5` | `<s>` | creator name (default "Player") | creator |
| `k101` | `<s>` | `0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0` (20 zeros) | unknown ("seems to be" 20 zeros) |
| `k13` | `<t />` | true | isEditable |
| `k21` | `<i>` | 2 | level type 2 = local |
| `k16` | `<i>` | 1 | level version |
| `k80` | `<i>` | 7 | seconds spent editing |
| `k50` | `<i>` | 45 | binary version (2.2081 saves use 47, 2.209x use 51: `game-version-and-export.md` §1.4) |
| `k47` | `<t />` | true | hasBeenModified (outside the editor) |
| `k48` | `<i>` | 1 | object count (hard-coded 1, not the real count) |
| `kI1` | `<r>` | 237.717 | editor camera x |
| `kI2` | `<r>` | 151.044 | editor camera y |
| `kI3` | `<r>` | 0.1 | editor camera zoom |
| `k8` | `<i>` | 1 | official song ID |
| `k45` | `<i>` | custom song ID (default 777777, `settings.py:51`) | custom song ID |

Level-string header written by gdforge (`gd_serialize.py:40,118`):
`kS38,1_40_2_125_3_255_11_255_12_255_13_255_4_-1_6_1000_7_1_15_1_18_0_8_1,kA13,0,kA6,1,kA16,1,kA15,1,k128,0;`
(one colour channel, 1000 = background, in `kS38`; song offset `kA13` = 0; it sets no `kA2`/`kA4`, so the level
starts as a cube at 1x). Each object is written as `1,<id>,2,<x>,3,<y>[,6,<rot>][,5,1],155,1;` with x and y to
3 decimals.

**Song linking** (`app.py:1277-1284`): after writing the `.gmd`, if `%localappdata%\GeometryDash` exists, the
loaded audio file is copied with `shutil.copy2` to `%localappdata%\GeometryDash\<song_id>.mp3`. Points to note:
- it is copied byte for byte, so a `.wav`, `.ogg` or `.flac` input is saved under a `.mp3` name;
- it overwrites any existing file with that ID without asking;
- it only works if the game reads that file for a custom song ID that is not on the servers.
  The author says it works `[REPORTED README]`; 2.209x behaviour is covered in `game-version-and-export.md` §5.

Import route: the `.gmd` needs GDShare `[REPORTED README]`, which only runs on 2.2081
(`game-version-and-export.md` §2).

### 6.2 Generator (`generator.py`, `audio_analysis.py`)

- **Beats:** a librosa RMS envelope (frame 1024, hop 256) or onset strength; peaks above the 75th percentile and
  at least 90 ms apart (`scipy.signal.find_peaks`) (`audio_analysis.py`, `settings.py`).
- **Cube mode:** every beat but the last gets an orb. If the gap is < 0.85 × median gap it is pink, otherwise
  yellow; every 8th beat from index 5 is blue (gravity flip), with rules to avoid drifting to the ceiling or
  floor (`_choose_orb_types_from_times`, 412-435). The path is sampled in closed form (parabolas with
  g = 2727.35 and a vertical-speed cap at 69°) at 4-unit steps. Orbs whose path is on the ground are dropped.
  The path itself is drawn with **decoration** dots (ID 1764 `d_small_ball_01`, type Decoration), so the cube
  never touches real blocks. A cube portal sits at x = 0.
- **Wave mode:** 45° zig-zag switching direction on each beat inside a 10-block corridor; optional rails of
  slope objects (ID 309) at ±30 units around the path.
- **Physics:** only the constants in §5; there is **no simulator** and no collision check. Playability comes
  from construction only `[VERIFIED read]`.
- Speed is fixed per level, and only cube and wave are supported. `units_per_second = 311.58 × speed_mult`
  (`settings.py:65-66`) scales linearly, but GD's real speeds are not linear (2x = 1.243 × 1x, §5), and gdforge
  writes no `kA4` and no speed portal. So any `speed_mult` other than 1 gives a level timed for a speed the game
  will not use `[VERIFIED read]`.

---

## 7. Recommendation: reuse / fork / wrap / rebuild

Licences `[VERIFIED 2026-11-22 read LICENSE files]`: gd-levelgen MIT, "Copyright (c) 2026 NoJokes (kholkink)";
gdforge MIT, "Copyright (c) 2025-2026 Hannes Göök" (also in each source file's header). The gd-levelgen
README adds that the licence does not cover Geometry Dash, its assets or other players' levels (line 402-403). Both allow copying and modifying with the copyright and licence notice
kept. Record any vendored file in `THIRD_PARTY.md`.

| Component | Decision | Why | Risks and mitigations |
|---|---|---|---|
| **Codec** (`levelstring.py`, 72 lines) | **Reuse: vendor** into our package with the MIT header | Small, correct, handles gzip, zlib and uncompressed forms; tests pass on Windows | Our IR needs number formatting and key order rules for lossless round trips; add those in our own layer around it |
| **Object tables** (`objects_2.2081.json`, `objects.py`, `object_keys_2.2081.tsv`) | **Reuse: vendor the data** plus `objects.py` categories; keep a hand-written allow-list of M1 IDs (§4) | The only machine-extracted 2.2081 table we have; categories and hitboxes are tested | It is 2.2081 data while we pin 2.209x; check every allow-listed ID in the developer's game (M1 checklist). The key TSV lacks keys 2–9/29/32/54; document them ourselves |
| **Simulator** (`gdgen/sim/`) | **Wrap, don't fork**: call the clone (or a vendored copy at the pinned commit) through one adapter module. Default engine = MSVC-built C++ core via `GDGEN_SIM_LIB`, with the Python engine as fallback and reference | The physics is the hardest part and is tested bit-identical between engines; rebuilding is not justified | (1) It is 2.2081 physics; parity with 2.209x is unproven → in-game parity test in M1/M2. (2) **Dual, mirror, solo and most triggers are not modelled** → restrict the generator's object set (no dual, no triggers; mirror only after an in-game check). (3) **Search false negatives** at cap 256 → our validator must report `frontier_peak`, use a cap ≥ 4000 for verdicts, and treat a pruned fail as "unknown". (4) Flying-mode frontier blow-up and pure-Python speed → C++ core, plus segment-wise validation. (5) SAC could start blocking the DLL → keep the Python fallback and its tests. (6) The 18% featured-level pass rate comes from triggers/transforms we will not generate, so it matters for data filtering, not for our own levels |
| **Tokenizer** (`tokens.py`, 63k vocab) | **Rebuild** a small gameplay-only representation later (M4/M5), borrowing ideas (segments, quarter units, grammar mask) | Its vocabulary is shaped by decoration and triggers; our generator only emits a small gameplay subset; its model under-produced gameplay | Credit the design in `MODEL_DESIGN.md` if we copy ideas |
| **Exporter: `.gmd`** | **Rebuild** a small writer of our own, using gdforge's key list as the reference | 30 lines; we need correct `k48`, `k50` = 51 for 2.209x and possibly compressed `k4` | GDShare does not run on 2.209x, so `.gmd` is not importable on the pinned game until a 2.209 importer exists |
| **Exporter: save file** (`gd_save.py`) | **Fork** (adapt): replace `wslpath` with `%LOCALAPPDATA%`, set `k50` from `LLM_02`, keep the "refuse while running + backup first" logic | Works with no mod; logic verified by reading | Writing the developer's save is high-risk → game closed, backup path reported, and the developer's explicit approval for each write (CLAUDE.md) |
| **Exporter: Geode mod** (`replay-mod`) | **Defer**; fork only if needed | Targets Geode 5.11.1 / GD 2.2081; needs a rebuild against Geode 6 for 2.209x; MSVC is available here, the Geode SDK is not | Its replay half is valuable for an in-game parity check; worth porting if we stay on 2.209x |
| **gdforge generator** | **Reference only**: a baseline for M3 (orb-on-beat) to compare against | No simulator, cube/wave only, decoration path | Use as an M3 comparison, not as code |

---

## 8. Open items and suggested follow-ups

1. **In-game parity (2.2081 sim vs 2.209x game)** for the M1 object subset: run the six fixtures (with a proper
   header) in the developer's game; later, replay simulator inputs tick by tick if a mod becomes available.
2. **Validator contract:** verdicts are `pass`, `fail` (unpruned) or `unknown` (pruned or timed out), always
   with `frontier_peak`, `max_x` and `unsupported`. A `pass` must also replay the found inputs and check the
   route the planner intended: the portals hit, the mode, gravity and speed timeline, and the end state.
   `scripts/m0_sim_probe.py` already does a crude version of this (`verdict`, `transitions`, `end_state_ok`).
3. **Document the DLL build** as a project command once the simulator adapter exists, for example
   `scripts/build_simcore.bat` using `vswhere` to find `vcvars64.bat`; output under `runs/` or `artifacts/`,
   never in `external/`.
4. Suggested CLAUDE.md gotchas (for the maintainer of that file):
   - torch is blocked by Smart App Control on this machine, so gd-levelgen's model tests can't run;
   - gd-levelgen's simulator does **not** simulate dual and ignores mirror/solo portals;
   - use `max_frontier >= 4000`; a pruned "fail" is not a fail;
   - MSVC Build Tools are installed (not on PATH); the C++ core builds with `cl /LD` + a `.def` file and loads
     via `GDGEN_SIM_LIB`;
   - `gd_save.py` only runs under WSL as written;
   - a portal on the ground must be at row 1 (y = 45) to touch a running cube.
