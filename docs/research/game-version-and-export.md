# Game version, export routes and in-game songs (M0 research)

Status: M0 research note, written 2026-11-22. Nothing here was run against a Geometry Dash (GD) install or save file on the developer's PC.

**How to read the labels.**
- `[VERIFIED 2026-11-22 <how>]`: I read the source code or decoded the file myself. Commits are pinned.
- `[REPORTED <URL>, accessed 2026-11-22]`: a page or README says so.
- `[ASSUMPTION]`: my hypothesis, with how to test it.

Several web sources could not be fetched (SteamDB, the GD Fandom wiki and X all returned 403/402). Facts that only those sites hold are marked "not established".

---

## 0. Short answers to the three focus questions

These come from the developer's answers, relayed by the coordinator on 2026-11-22. The developer plays on Steam PC, has updated to "the latest version (2.209)", has no Geode yet but is willing to install it, and can run in-game checks.

1. **Did 2.209 break gd-levelgen's 2.2081 physics, object tables or level format?**
   - **No evidence of a break** in physics, object IDs or the level-string format.
   - One gameplay-relevant regression existed: 2.209 changed input timing, and the 2.2091 hotfix "fixed input so it matches 2.208" (§1.2).
   - A new trigger class (Progress) exists. Its object ID is not in gd-levelgen's tables (§1.3).
   - The level *save* dictionary gained keys `k126`–`k156`, and the binary version moved from 47 to 51 (§1.4).
   - **Physics equality is unproven**: nobody has published a tick-by-tick check on 2.209x.
2. **Which export route works today on Steam 2.209x?**
   - **Works:** the **native import of `.gdlvl` files** added in 2.209 (no mod), and **writing `CCLocalLevels.dat` with the game closed**.
   - **Does not work:** GDShare and gd-levelgen's import mod. Both are built for 2.2081, and stable Geode (5.11.2) only works on 2.2081. Geode 6 betas support 2.2091, but GDShare has not been ported (§2, §4).
3. **Can a Steam user switch between 2.209x and 2.2081?**
   - **Yes, manually**, by downloading the old build with the Steam console (`download_depot 322170 322171 <manifest>`), copying it over the install and making the app manifest read-only.
   - The 2.2081 manifest ID could not be verified (SteamDB blocked fetches).
   - **No Steam beta branch** for old versions was found, but this is not established (§3).

**Pin (detail in §8):** **GD 2.209x, specifically 2.2091, the current Steam build.** gd-levelgen's 2.2081 physics is treated as **unverified** for this version until an in-game parity check passes. The fallback is a rollback to 2.2081 if that check fails.

The developer said "2.209". Steam most likely serves **2.2091**, because the hotfix is out and 102 Geode index mods already target Windows 2.2091 (§1.1). Confirm the exact number in-game (§9, step 1).

---

## 1. GD 2.209 and 2.2091: what changed

### 1.1 Release facts

- **Steam announcements:**
  - "Update 2.208" was posted 2026-01-19 and "Update 2.2081" on 2026-01-21.
  - "Geometry Dash 2.209 Trailer" was posted 2026-09-15 and "Update 2.209" on **2026-10-15**.

  `[REPORTED https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=322170&count=15&maxlength=0, accessed 2026-11-22]` (RobTop Games' Steam community announcements, read through Steam's public news API).
- **No Steam announcement exists for 2.2091.** The App Store lists 2.2091 on Oct 19 (the page omits the year) with a full changelog `[REPORTED https://apps.apple.com/us/app/geometry-dash/id625334537, accessed 2026-11-22]`.
- **A Windows 2.2091 build exists:**
  - Geode's site says "A new update for Geometry Dash (version 2.2091) was recently released" `[REPORTED https://geode-sdk.org/, accessed 2026-11-22]`.
  - The Geode bindings hold Windows addresses for 2.2091, and the Geode index lists 102 mods that declare `win: 2.2091` `[VERIFIED 2026-11-22 read geode-sdk/bindings main @9fe7349 bindings/2.2091/GeometryDash.bro; queried https://api.geode-sdk.org/v1/mods?gd=2.2091&platforms=win]`.
- A secondary site lists 2.2091 on Google Play around 2026-10-18 and on the App Store on 2026-10-19 `[REPORTED https://gamecodely.com/geometry-dash-2-209, accessed 2026-11-22]`.

### 1.2 Official changelogs (primary sources)

**2.209** has 20 bullet items, the same on Steam and the App Store `[REPORTED Steam news API above and https://apps.apple.com/us/app/geometry-dash/id625334537, accessed 2026-11-22]`:

- **Gameplay and controls:** Platformer Saving; Custom Keybinds; Death Tracking; Death Markers; Custom Platformer Controls; Start Position Switcher.
- **Editor:** Editor Sounds and Packs; **Import/Export Editor Levels**; Auto-Save and Auto-Backup levels; Group ID Names; Improved Editor UI and Tools; Improved SFX Browser; pinch controls in the editor (App Store only).
- **Social and menus:** Replay Daily, Weekly and Event Levels; Improved Following and Friends; In-Game Notification system; Emotes; Improved messaging; News tab; Improved Options and navigation.
- "Bug fixes, tweaks and more".

The list **does not mention** physics, new gameplay objects or portals, the level format, the save-file format, a file extension, the music library or Newgrounds.

**2.2091** `[REPORTED https://apps.apple.com/us/app/geometry-dash/id625334537, accessed 2026-11-22]`:
- "Fixed input so it matches 2.208 (double-click spider teleports)". This means **2.209 had changed input handling**, and 2.2091 restores the 2.208 behaviour.
- A wave-trail fix when sliding off blocks, platformer save fixes, editor UI fixes, a backup server fix and other minor fixes.

**2.208** added "more precise gameplay options: click between or on steps", and **2.2081** made "tweaks to Click Between / On Steps" `[REPORTED Steam news API above, accessed 2026-11-22]`. gd-levelgen's simulator targets 2.2081, so it already reflects that input model `[REPORTED gd-levelgen README @9496709]`.

**Conflict:** fan sites give 15 Oct (most sources) or 16 Oct (NamuWiki) for 2.209. The Steam timestamp is 2026-10-15 21:36 UTC, so 15 Oct is the right date.

### 1.3 Does anything break gd-levelgen's 2.2081 model? (binding diff)

I compared Geode's reverse-engineered class lists for 2.2081 and 2.2091 `[VERIFIED 2026-11-22 diff of bindings/2.2081 vs bindings/2.2091 GeometryDash.bro @9fe7349]`.

- **Class counts:** 608 → 773 classes. 165 are new, and almost all are UI, social, editor-sound, keybind, death-tracker and auto-backup classes. 4 were removed: `GJRotateCommandLayer`, `GJUserCell`, `KeybindingsManager`, `SearchSFXPopup`.
- **One new trigger class:** `ProgressGameObject : EffectGameObject`, with fields `m_progressPercent`, `m_addProgress`, `m_useItemID`, and its editor popup `SetupProgressPopup`.
  - Its **object ID is unknown**, and it is not in gd-levelgen's `objects_2.2081.json`.
  - `[ASSUMPTION]` It sets level-progress display or platformer progress and does not move the player. Exclude it from the generator vocabulary until its ID and behaviour are known.
- **`PlayerObject` methods:** 226 method names in 2.2081, 229 in 2.2091. The only new names are `refreshStreakState`, `streakDisabledForCurrentMode` and `min`. This hints that player-movement code was not restructured. It **does not prove** that constants or collision are unchanged.
- **String type:** on Windows, GD 2.209x uses `std::string` where 2.2081 used `gd::string`, for example `GJGameLevel::getAudioFileName`. Geode v6 removed `gd::string` and related types `[REPORTED https://github.com/geode-sdk/geode/releases/tag/v6.0.0-alpha.1, accessed 2026-11-22]`. **Every Geode mod must be rebuilt for 2.209x.** That is why GDShare and gd-levelgen's mod do not run on it.

**Level-string format.** A sample `.gdlvl` shipped with gdlvl.js decodes to the same `header;obj;obj;…` key/value text as 2.2081, with `1` = ID, `2` = x, `3` = y and `155` as the usual per-object key `[VERIFIED 2026-11-22 decoded MegaCode111REAL/gdlvl.js @acf3f66 test/fixtures/sample.gdlvl]`.
- Its header keys are `kS38`, `kS39` and `kA2`…`kA63`. gd-levelgen's vocabulary already reserves header tokens `kA1`…`kA99` `[VERIFIED grep gdgen/data/vocab_v1.json @9496709]`.
- `[ASSUMPTION]` The sample is a genuine in-game 2.209x export:
  - its gzip header carries OS byte `0x0a` (zlib on Windows), while the library's own example files carry `0x03`;
  - it uses the default name "Unnamed 0" and the editor keys `kI5`/`kI6`;
  - `k50` = 51.

  Test this by decoding a level the developer exports from their own game (§9).

**Conclusion.** Nothing found breaks the level-string codec or the classic-mode object subset. Two items stay open:
- the physics-constant equality between 2.2081 and 2.2091 (most likely unchanged, but unverified);
- the object ID of the new Progress trigger.

### 1.4 Save-format changes

- **New per-level save keys.** `GJGameLevel` gained `k126` (`m_autoBackupID`), `k127` (last auto-backup time), `k128`–`k132` (platformer save), `k133`–`k146` (death tracker and session stats), `k147`–`k150`, `k153`, `k155` (level and custom controls) and `k154` (practice attempts) `[VERIFIED 2026-11-22 field comments in bindings/2.2091 GeometryDash.bro lines ~11467–11499]`.
  - The sample `.gdlvl` also carries `k156` (a comma list), whose meaning is unknown `[VERIFIED decode as in §1.3]`.
  - These keys live in the **save dictionary** (`.gmd`, `.gdlvl` and `CCLocalLevels.dat` entries), not in the level string.
- **Binary version.** It is 47 for 2.2081 and 51 for "the October 2026 build" `[VERIFIED code comment, gd-levelgen scripts/gd_save.py @9496709]`. The sample `.gdlvl` has `k50` = 51 `[VERIFIED decode]`.
- **Encoding.** I found no report of a change to the `CCLocalLevels.dat` encoding. Libraries updated for 2.209x still use XOR 11 + base64 + gzip:
  - gmdkit's game-save loader uses an XOR key and has fields indexed for 2.209 `[VERIFIED 2026-11-22 code read UHDanke/gmdkit @bd47620 src/gmdkit/serialization]`;
  - gdlib states "Latest supported version of GD: 2.2091" `[REPORTED https://github.com/ArrowSlashArrow/gdlib README, accessed 2026-11-22]`.

  Not verified on a 2.209x save by me.
- **New files and folders:**
  - `CCPlatformerSave.dat` and an `auto_backups` folder of `.gdlvl` files named `<autobackupID>_<name>_<timestamp>.gdlvl` `[REPORTED gmdkit src/gmdkit/constants/paths/save/__init__.py and models/level.py @bd47620]`;
  - a new atomic file writer `GDFileWriter::writeAtomic` `[VERIFIED bindings]`;
  - `[ASSUMPTION]` the game now auto-saves editor levels while running. That makes "never write save files while the game is running" even more important.

---

## 2. Geode and GDShare status

- **Geode releases** `[VERIFIED 2026-11-22 GitHub API https://api.github.com/repos/geode-sdk/geode/releases]`:

  | Release | Date | Kind | GD target |
  |---|---|---|---|
  | v5.11.1 | 2026-10-10 | stable | 2.2081 |
  | **v5.11.2** | 2026-10-15 | latest stable | "Fix 2.209 crashes (note that this release is still primarily for 2.2081)" |
  | v6.0.0-alpha.1 | 2026-11-01 | pre-release | "Geometry Dash 2.209x support" (header says 2.2091) |
  | alpha.2 / alpha.3 | 15 / 19 Nov | pre-release | — |
  | **v6.0.0-beta.1** | 2026-11-20 | pre-release | "should be ABI compatible with the stable release, so mods will still work then" |

  Every release ships a Windows installer. Release-note quotes: `[REPORTED https://github.com/geode-sdk/geode/releases, accessed 2026-11-22]`.
- **Geode's own guidance:**
  - The install page says this Geode version "will only work on 2.2081", "Every new update to GD breaks Geode", and "if Geode is crashing for you, uninstall it". It links the old Geode builds for 2.2081 `[REPORTED https://geode-sdk.org/install, accessed 2026-11-22]`.
  - The FAQ says 2.2091 "broke Geode for technical reasons", with support expected "in the next few days". Users may stay on an earlier GD "at least until Geode has been updated", but the older Geode "may also break at any time". Mods "will be unavailable until the developer updates them" `[REPORTED https://geode-sdk.org/faq, accessed 2026-11-22]`.
- **GDShare (`hjfod.gdshare`):**
  - The latest version is 1.6.0, published 2026-02-15. It targets **2.2081 only** on every platform and needs Geode ≥ 5.0.0-beta.1. It depends on `hjfod.gmd-api` 1.5.0 (also 2.2081-only) `[VERIFIED 2026-11-22 Geode index API https://api.geode-sdk.org/v1/mods/hjfod.gdshare and /hjfod.gmd-api]`.
  - The source repo's last commit is "port to 2.2081" (2026-02-15), and there is no 2.209 branch `[VERIFIED 2026-11-22 git clone HJfod/GDShare @8fb1854]`.
  - Neither GDShare nor GMD-API has a LICENSE file `[VERIFIED GitHub API]`, so treat their code as reference only, not something to vendor.
  - **Status: does not run on 2.209x today.**
- **Can we still get gd-levelgen's target (GD 2.2081 + Geode 5.11.1)?**
  - **Geode 5.11.1:** yes. Its Windows installer is still attached to the GitHub release, and 5.11.2 is the better choice for 2.2081 (same 5.x line).
  - **GD 2.2081:** only by rolling back with the Steam depot method (§3), because Steam now serves 2.2091.
  - **The mod itself:** gd-levelgen ships no binary. You build it with MSVC 2022, CMake ≥ 3.21 and the Geode SDK, CLI and bindings (`replay-mod\build.bat`) `[VERIFIED 2026-11-22 read external/gd-levelgen README + replay-mod/mod.json @9496709]`. That is a real setup cost for this project.

---

## 3. Version pinning on Steam

- **Beta branch: not established.** I found no source that mentions a Steam beta branch for older GD versions, and SteamDB (`steamdb.info/app/322170/depots/`) refused automated fetches (HTTP 403). The developer can check *Steam → Geometry Dash → Properties → Betas* (§9).
- **Depot download (community method):**
  1. Open the Steam console (`steam://open/console`).
  2. Run `download_depot 322170 322171 <manifestID>`. App 322170 is GD, and depot 322171 is the Windows build.
  3. Copy the files from `steamapps\content\app_322170\depot_322171` over `steamapps\common\Geometry Dash`.
  4. Make `steamapps\appmanifest_322170.acf` read-only so Steam does not update it again.
  5. To return to the latest version, clear the read-only flag and run *Verify integrity of game files*.

  `[REPORTED https://sites.google.com/view/shots-gd-guide/guide-page/windows-downgrading-guide and https://github.com/incRxYT/GDrevert/blob/main/README.md, accessed 2026-11-22]`.
  - Those guides give manifest `7678373534998244044` for **2.2074** and `7903404280228366327` for **2.206** `[REPORTED https://www.dashword.net/posts/how-to-downgrade-geometry-dash-and-restore-your-mods/, accessed 2026-11-22]`.
  - **The 2.2081 manifest ID was not found.** It must be read from `https://steamdb.info/depot/322171/manifests/` by the developer.
  - GDrevert warns that downgrading "will break Geode" unless a matching older Geode is installed.
- **Risks of a rollback:**
  - `[ASSUMPTION]` **Saves:** both builds share `%LOCALAPPDATA%\GeometryDash`. A save last written by 2.2091 (binary version 51, new keys `k126`+) may not load cleanly in 2.2081: the new keys may be dropped, and platformer saves may be lost. Back up that folder and use the in-game cloud backup first.
  - Old builds may lose online features as the servers change.
  - The guides that offer a pre-installed 2.2081 on itch.io are **pirated copies**. Never use them.
- **Geode's recommendation after a GD update:** wait for a Geode update, or uninstall it or use Safe Mode meanwhile. Downgrading is tolerated but unsupported ("may break at any time") `[REPORTED https://geode-sdk.org/faq, accessed 2026-11-22]`.

---

## 4. Export routes

### 4.1 File formats

**Raw level string.** It is `header;obj;obj;…`. Object key `1` = ID, `2` = x, `3` = y. In storage it becomes `urlsafe_base64(gzip(text))`, and the game also accepts the plain text `[REPORTED https://github.com/Wyliemaster/gddocs docs/topics/levelstring_encoding_decoding.md @a50d30b; VERIFIED gd-levelgen writes plain k4 in gd_save.py; VERIFIED gdforge writes plain k4 in gd_serialize.py @a3134f9]`. Vanilla GD has no "paste a level string" box. A raw string is only the payload for the other routes.

**`.gmd` (GDShare).** It is a plain-text Apple-style plist that GD writes itself through `GJGameLevel::encodeWithCoder` → `DS_Dictionary::saveRootSubDictToString`. Import goes through `GJGameLevel::dataLoaded`, which adds `gjver="2.0"` if it is missing `[VERIFIED 2026-11-22 code read HJfod/GMD-API @7d2d496 src/GMD.cpp, src/Shared.cpp]`. The minimal `.gmd` that gdforge writes, and reports as working through GDShare, is:

```xml
<?xml version="1.0"?><plist version="1.0" gjver="2.0"><dict>
<k>kCEK</k><i>4</i>        <!-- encoder class 4 = GJGameLevel -->
<k>k2</k><s>NAME</s>        <!-- level name -->
<k>k4</k><s>LEVELSTRING</s> <!-- level string, plain or base64(gzip) -->
<k>k5</k><s>CREATOR</s>
<k>k13</k><t />             <!-- editable -->
<k>k21</k><i>2</i>          <!-- level type 2 = local/editor -->
<k>k16</k><i>1</i>          <!-- level version -->
<k>k8</k><i>1</i>           <!-- official song index (gdforge sets 1) -->
<k>k45</k><i>SONGID</i>     <!-- custom song ID -->
<k>k50</k><i>45</i>         <!-- binary version (gdforge hard-codes 45) -->
... k101, k80, k47, k48, kI1-kI3 ...
</dict></plist>
```

`[VERIFIED 2026-11-22 code read external/gdforge/gd_serialize.py @a3134f9]`. The key meanings are `[REPORTED https://github.com/Wyliemaster/gddocs docs/resources/client/level.md and gamesave/kCEK.md @a50d30b]`:
- `k8` official song, `k45` custom song ID, `k47` modified outside the editor, `k48` object count, `k50` binary version;
- `kI1`/`kI2`/`kI3` editor camera x, y and zoom;
- `kCEK` 4 = GJGameLevel.

**`.gmd2`.** It is a **zip** with three entries:
- `level.data`: the `.gmd` plist;
- `level.meta`: JSON `{"song-file": "<id>.mp3", "song-is-custom": <songID>}`;
- optionally `<id>.mp3`.

On import with song import switched on, the song goes to `MusicDownloadManager::pathForSong(id)`, or to `Resources/<file>` for official songs. An existing file is first renamed to `<id>_.mp3`. The song name must be `<number>.mp3`, a check added to block code execution through crafted file names. `[VERIFIED 2026-11-22 code read HJfod/GMD-API @7d2d496 include/GMD.hpp, src/GMD.cpp]`.

**GDShare 1.6.0 limits:**
- it only *exports* `.gmd` (and `.gmdl` lists);
- it *imports* `.gmd`, `.gmdl`, `.gmd2` and `.lvl`;
- its import calls `gmd::importGmdAsLevel`, which leaves `m_importSong = false`, so **a song bundled in a `.gmd2` is not installed by GDShare** `[VERIFIED 2026-11-22 code read HJfod/GDShare @8fb1854 src/main.cpp + GMD-API]`.

**`.lvl`.** It is the plist compressed with zlib or gzip and is obsolete `[VERIFIED GMD-API GMD.hpp]`.

**`.gdlvl` (native, 2.209+).** It is `urlsafe_base64(gzip(plist XML))`. The plist is the same flat GJGameLevel dict as `.gmd`, and `k4` holds `urlsafe_base64(gzip(level string))`. Evidence:
- `[VERIFIED 2026-11-22 code read of zala0987654321/gdlvl_gmd_converter @62c74bc script.js (.gdlvl ↔ .gmd is exactly that base64url+gzip wrapper), gdlvl.js README "Format" @acf3f66, gmdkit models/level.py (EXTENSION "gdlvl", gzip), LuckyJojo11/gd-video-level-creator @30ed489 video_to_gdlvl.py]`;
- `[VERIFIED decode of the sample, §1.3]`: its top-level keys are `kCEK`, `k2`, `k4`, `k101`, `k13`, `k21`, `k80`, `k156`, `k50`=51, `k48`, `kI1`–`kI3`, `kI5`, `kI6`.

FileInfo also calls it the GD level format "added in 2.209" `[REPORTED https://fileinfo.com/extension/gdlvl, accessed 2026-11-22]`. RobTop has not documented it publicly (not found).

**Native import/export functions in the game:**
- `LevelBrowserLayer::onImportLevels` (My Levels);
- `EditLevelLayer::onExportLevel`;
- `LocalLevelManager::exportLevelsToFile(CCArray*)`, `importLevelsFromFile(int)` and `filesPicked(...)` (a system file picker).

None of these exist in the 2.2081 bindings `[VERIFIED 2026-11-22 grep of both binding files @9fe7349]`. The import path is "My Levels → Import" `[REPORTED https://github.com/LuckyJojo11/gd-video-level-creator README, accessed 2026-11-22]`.

`[ASSUMPTION]` The game accepts a `.gdlvl` written by outside tools. gd-video-level-creator targets "Vanilla 2.209" but shows no proof of a successful import, and gdlvl.js says its own exports are "untested in the game". This is the first thing to prove in M1.

**`CCLocalLevels.dat`** (Windows: `%LOCALAPPDATA%\GeometryDash\`):
- **Encoding:** apply XOR with key 11 (`0x0B`) to every byte, then decode urlsafe base64, then gunzip. The result is an XML plist.
- **Structure:** the root dict holds `LLM_01` (the local levels array: `_isArr`, then `k_0`, `k_1`, … with newest first, each a `kCEK`=4 dict) and `LLM_02` (the binary version).
- **Backup file:** the game also keeps `CCLocalLevels2.dat`.

`[REPORTED https://github.com/Wyliemaster/gddocs docs/topics/localfiles_encrypt_decrypt.md and resources/client/gamesave.md @a50d30b; VERIFIED 2026-11-22 code read external/gd-levelgen/scripts/gd_save.py @9496709]`. macOS saves use AES-ECB instead, which does not matter here.

### 4.2 The routes compared

| Route | How it works | Developer's steps | Works on Steam 2.209x today? | Mod needed | Main risks | Maintenance |
|---|---|---|---|---|---|---|
| **Native `.gdlvl` import** | We write `base64url(gzip(plist))` with `k4` holding the level string. The game's own importer creates the local level. | Create → My Levels → Import → pick file. | **Yes, if our file is accepted** (the feature is verified to exist; acceptance is unproven). | None | Undocumented format, so a missing key may be rejected (fix by copying the keys of a real export). Import is manual, per file. | RobTop's official feature, the most future-proof. |
| **Direct `CCLocalLevels.dat` write** | Decode the save, insert level dicts into `LLM_01`, re-encode. gd-levelgen's `gd_save.py`, gmdkit and gdlib all do this. | Close GD, run our script (it backs up first), open GD. | **Yes in principle.** `gd_save.py` copies `LLM_02` into `k50`, so it adapts to 51. | None | Corrupting or losing all local levels if done wrong. Must never run while GD is open (the game rewrites the save on exit, and 2.209 auto-saves). `gd_save.py` is **WSL-only** (`wslpath`, `cmd.exe`) and needs a native-Windows port. | Ours. The encoding has been stable since 2.0 (REPORTED). |
| **GDShare `.gmd` / `.gmd2`** | We write a `.gmd` plist, and GDShare imports it through the game's own `dataLoaded`. | Install Geode and GDShare, then click the GDShare import button in My Levels. | **No.** GDShare 1.6.0 and Geode stable are 2.2081-only (§2). | Geode + GDShare | Waiting on HJfod to port it. | Community; last release Feb 2026. |
| **gd-levelgen Geode import mod** | It watches `<dir>/import/*.txt`, calls `GameLevelManager::createNewLevel()`, sets `m_levelString`, and renames the file to `.imported`. It runs live and is safe for the save because the game writes it. | Build with MSVC + Geode SDK, copy to `geode\mods`, set `GDGEN_REPLAY_DIR`. | **No.** Built for 2.2081 + Geode 5.11.1, so it needs a port to Geode v6. | Geode + self-built mod | Build toolchain, plus a rebuild after every GD update. | Ours after forking (MIT). Its tick-replay half is the only route to physics validation. |
| **Raw level string** | The payload of all of the above. | — | n/a (no vanilla paste box) | — | — | — |

`[VERIFIED 2026-11-22 code read: gd-levelgen replay-mod/src/main.cpp pollImports() and scripts/gd_save.py @9496709]`. For the other rows, see the citations in §1, §2 and §4.1.

### 4.3 Libraries

| Library | Latest release | Licence | Language | What it handles | 2.2/2.209 support | Notes |
|---|---|---|---|---|---|---|
| **gmdkit** (UHDanke) | 1.0.1, 2026-11-14; repo active (last commit 2026-11-14) | MIT | Python ≥ 3.12 | `.gmd`, `.gmdl`, **`.gdlvl`**, `CCLocalLevels.dat`/`CCGameManager.dat` (XOR), `auto_backups`; typed object interfaces; `kA13` as `song_offset` | **Yes:** binary version 51 and 2.209 fields (`autobackup_id`, death markers…) | README: "no safety checks", and round-trip is not byte-exact. The best candidate dependency. Python ≥ 3.12 constrains our pin. |
| **gmdbuilder** (LXtreme) | 0.2.1, 2026-03-10; repo pushed 2026-10-21 | MIT | Python ≥ 3.12 | `.gmd` editing with validation; live editor bridge | Built on gmdkit | Scripting framework, more than we need. |
| **gdparse** (kuzheren) | 0.3.0, 2025-03-31 | MIT per the PyPI classifier; **no LICENSE file in repo** | Python ≥ 3.8 | Level strings (decrypt and parse) | Pre-2.208 | Not needed: gd-levelgen's codec covers it. |
| **gdlib** (ArrowSlashArrow) | 0.4.4, 2026-11-22 | MIT (older versions MIT OR Apache-2.0) | Rust | `CCLocalLevels.dat`, `.gmd` | Claims **2.2091** | Windows/Linux saves only. A reference to cross-check our save writer. |
| **gd.py** (nekitdev) | 1.0.1, 2023-08-29 | MIT | Python | Server API wrapper | No | **Archived** on GitHub (last push 2024-12-18). Do not use; it is also a server client, which we must not run automatically. |
| gdlvl.js (MegaCode111REAL) | 0.2.0, repo 2026-11-02 | **none stated** | JS | `.gdlvl` read/write | 2.209 | Reference only. Its README says its exports are untested in-game. |

`[VERIFIED 2026-11-22 PyPI JSON API (pypi.org/pypi/<name>/json), crates.io API, GitHub API repo metadata, and code reads of gmdkit @bd47620]`. Package descriptions: `[REPORTED their PyPI/GitHub READMEs, accessed 2026-11-22]`.

---

## 5. Playing the user's own song in-game

### 5.1 How a level references audio

- **Level keys:**
  - `k8` = official song index (the main-level songs);
  - `k45` = custom song ID (Newgrounds or music library);
  - `k104` / `k105` = comma lists of all song and SFX IDs a level uses (2.2 song and SFX triggers).

  `[REPORTED https://github.com/Wyliemaster/gddocs docs/resources/client/level.md @a50d30b; VERIFIED gmdkit casting/level_loader.py @bd47620]`
- **ID ranges:**
  - Newgrounds songs use their Newgrounds IDs.
  - **Music Library IDs are offset by 10,000,000** "to not interfere with the Newgrounds songs" `[REPORTED gddocs docs/endpoints/songs/musiclibrary.md @a50d30b]`.
  - gd-levelgen uses `LIBRARY_MIN_ID = 10_000_000` `[VERIFIED scripts/fetch_song_urls.py @9496709]`.
- **CDN extension: sources conflict.** GDDocs gives `https://geometrydashfiles.b-cdn.net/music/{id}.mp3`, and gd-levelgen uses `.../{id}.ogg`.
- **Local file location:**
  - The game resolves a song's local file with `MusicDownloadManager::pathForSong(id)`, which exists in both 2.2081 and 2.2091 `[VERIFIED bindings]`.
  - Newgrounds custom songs are stored as `%LOCALAPPDATA%\GeometryDash\<id>.mp3` by default `[REPORTED gddocs topics/localfiles_encrypt_decrypt.md; VERIFIED gdforge app.py copies to that path; VERIFIED GMD-API requires "<number>.mp3"]`.
  - **The local file name for music-library songs, and for SFX, is not established.** Library songs are probably `<id>.ogg` `[ASSUMPTION — developer lists file name patterns, §9]`.
- **Settings that move or evict songs** `[REPORTED https://uhdanke.github.io/gd_docs/triggers/audio/game_audio_settings, accessed 2026-11-22]`:
  - "Change Custom Songs Location" moves custom songs to `Geometry Dash\Resources\songs` instead of AppData.
  - **"No Song Limit"**: without it, the folder holds 50 songs and the oldest is overwritten when a new one is downloaded. Our copied file could be evicted.
  - "Music Offset" shifts all song playback by a global number of milliseconds.
- **Song offset `kA13`** (in the level-string header): "the song offset in seconds from which the level begins" `[REPORTED gddocs resources/client/level-components/level-start.md @a50d30b]`. gd-levelgen maps song time = level time + `kA13` `[VERIFIED gdgen/music.py @9496709]`, and gdforge always writes `kA13,0` `[VERIFIED gd_serialize.py]`. So if our generator aligns gameplay to sonora's time *t*, then *t* = level time + `kA13`. With `kA13` = 0, level time equals song time.

### 5.2 Options

| Option | How | Pros | Cons and risks | Status on 2.209x |
|---|---|---|---|---|
| **A. Local file + custom song ID (gdforge style)** | Set `k45` = a chosen ID and copy the user's audio to `pathForSong(id)` (default `%LOCALAPPDATA%\GeometryDash\<id>.mp3`). | No mod. Works with any export route. Proven by gdforge's author on an earlier version. | **Overwrites** any real song with that ID. gdforge copies without checking, and even copies WAV/FLAC under a `.mp3` name. A later in-game "Download" of that ID replaces our file. Evicted by the 50-song limit unless "No Song Limit" is on. The custom-location setting changes the folder. Publishing would point other players at the real Newgrounds song. | `[ASSUMPTION]` Works: `pathForSong` is unchanged, and Jukebox's main branch for 2.2091 still hooks it. Must be tested (§9). |
| **B. Jukebox / NONG mod** (`fleym.nongd`, MIT) | It hooks `MusicDownloadManager::pathForSong` so a song ID resolves to a user-imported file stored in Geode's mod folder. It has per-song start offsets and imports most formats except `.opus`. | Never overwrites game files. Easy to switch back. | Needs Geode. The mapping is **global per song ID**, not per level. | Index 3.8.0 (2026-09-26) is 2.2081-only. The repo's main branch `mod.json` already declares `win: 2.2091` (2026-10-27), so a 2.2091 release looks close. |
| **C. `.gmd2` song bundle** | A zip with `level.meta` and `<id>.mp3`. | One file carries the level and the song. | GDShare's import does not install the bundled song. It needs Geode + GDShare, which are not on 2.209x. | Not usable now. |
| **D. Official or Music Library song** | `k8`, or `k45` ≥ 10,000,000. | Zero setup. Fine for testing timing with a known track. | Not the user's audio. | Works. |
| **E. User uploads the track to Newgrounds** | Use its real Newgrounds ID. | The only option that survives publishing. | Rules for Newgrounds artist approval in 2.2 were not researched. Slow and manual. | Out of scope before M8. |

Option B evidence: `[VERIFIED 2026-11-22 code read Fleeym/jukebox @abb0b3c jukebox/hooks/music_download_manager.cpp, fmod_audio_engine.cpp, mod.json; REPORTED https://geode-sdk.org/mods/fleym.nongd and Geode index API, accessed 2026-11-22]`.

**ID choice for option A.** gd-video-level-creator uses `k45` = **1600001**, which it reports returns Newgrounds 404 and so is unused. gdforge defaults to 777777 with no check `[VERIFIED code reads @30ed489 / @a3134f9]`.

`[ASSUMPTION]` Whether the game plays a local file for an ID whose song info fails to load from the server is untested. Test it in M1 (§9).

**Recommended song option:** **A**, with three safety rails:
1. Refuse to overwrite a file we did not create. Keep a small manifest of IDs we own, and back up anything else first.
2. Convert the audio to real MP3 rather than renaming it.
3. Remind the developer to turn on "No Song Limit".

Move to **B** once Jukebox ships for 2.2091 if global-per-ID mapping is acceptable. Do not block gameplay work on audio.

---

## 6. GDDocs

- **Status:** the GitHub repo `Wyliemaster/gddocs` "was archived by the owner on Jan 5, 2026. It is now read-only" `[REPORTED https://github.com/Wyliemaster/gddocs, accessed 2026-11-22]`. It is MIT-licensed, and its last commit is a50d30b on 2025-10-02 `[VERIFIED 2026-11-22 git clone]`. So it **predates 2.208 (Jan 2026) and 2.209 (Oct 2026)**.
- **Useful pages** (all under `docs/`):
  - `resources/client/level-components/level-string.md` (object keys, level-string layout);
  - `resources/client/level-components/level-start.md` (header `kA*`/`kS*` keys, including `kA13`);
  - `resources/client/level.md` (level dict `k*` keys and `kI*` editor keys);
  - `resources/client/gamesave.md` and `gamesave/kCEK.md` (`LLM_01`/`LLM_02`, `kCEK` classes);
  - `topics/localfiles_encrypt_decrypt.md` (save encoding);
  - `topics/levelstring_encoding_decoding.md`;
  - `resources/client/musiclibrary.md` and `endpoints/songs/musiclibrary.md` (the 10,000,000 ID offset).

  These are the site pages at `https://wyliemaster.github.io/gddocs/#/…`.
- **Known gaps for 2.2 and later** `[VERIFIED 2026-11-22 read of the clone]`:
  - **Object keys:** only 114 numeric keys are listed (highest 156). The page itself says "2.2 adds a ton of new object properties" and points to GD Info Explorer (`https://flowvix.github.io/gd-info-explorer/`). gd-levelgen's `re/keys/object_keys_2.2081.tsv` has 517 keys, so use it as the primary table.
  - **Level dict keys:** they stop at `k112`. The 2.209 keys `k126`–`k156` are missing.
  - **Header keys:** they stop around `kA45`. Real 2.209 headers contain up to `kA63` (§1.3).
  - **Not covered at all:** `.gdlvl`, the `auto_backups` folder, `CCPlatformerSave.dat` and the Progress trigger.
- **Newer community references:**
  - UHDanke's "GD Editor Docs" (`https://uhdanke.github.io/gd_docs/`), whose author also wrote gmdkit;
  - GD Info Explorer;
  - the Geode bindings (class layouts, with save-key comments) `[REPORTED/VERIFIED as cited above]`.

---

## 7. History and ethics

- **TLDNE**, a level bot ("These Levels Do Not Exist" in the only source found; the briefing says "This Level Does Not Exist") `[REPORTED https://vortexgaming.io/en/postdetail/737855, accessed 2026-11-22]`. The article is undated and based on an unnamed video.
  - **How it worked:** an RWKV model trained on about 80 GB of 1.9/2.0-era level strings auto-published levels about every 20 minutes, roughly 5,000 in two months.
  - **Ban:** **RobTop banned the account.**
  - **Successor:** a later account was inactive because it can't upload old-format levels.

  No primary source was found: no RobTop statement, and no date.
- **EditorAI** (`entity12208/EditorAI`, MIT):
  - **What it is:** a Geode mod that sends a text prompt to an LLM, then places the returned objects in the editor on a preview layer the user can accept or deny. Providers include Gemini (the default), Claude, OpenAI, Ollama and others.
  - **Versions:** v2.1.12 (2026-10-04) targets GD 2.2081 and Geode 5.10.1.
  - **Index status:** it is not on the Geode index.
  - It is not trained on gameplay quality.

  `[VERIFIED 2026-11-22 raw mod.json and GitHub API; REPORTED https://github.com/entity12208/EditorAI README, accessed 2026-11-22]`.
- **Geode index rules:**
  - Mods using generative AI "may not grant an unfair advantage".
  - **AI may not be used to place, modify or delete level objects.**
  - Such mods must disclose AI in their name and be approved by Geode's lead developers.
  - Mods whose code is mostly AI-generated are rejected.

  `[REPORTED https://docs.geode-sdk.org/mods/guidelines, accessed 2026-11-22]`. GD-AI-bridge, an MCP-to-editor mod, says that for this reason it is "only available here on GitHub" `[REPORTED https://github.com/RibomX/GD-AI-bridge, accessed 2026-11-22]`. The guidelines have no explicit rule on automated uploads.
- **RobTop:** the Level FAQ mentions upload **rate limits** for "uploading too many Levels", automatic IP bans for "high traffic", and the word filter. It has no explicit rule on AI-generated levels or bots `[REPORTED http://www.robtopgames.com/faq/en/answers/level/, accessed 2026-11-22]`.
- **Consequences for gd-maker:**
  - It never touches RobTop's servers, consistent with CLAUDE.md.
  - Any Geode mod we write, such as an import or replay mod, stays **local and unpublished**.
  - `[ASSUMPTION]` A mod that only imports files we generated offline is a grey area under the "AI may not place objects" rule. Ask Geode staff before ever publishing one.

---

## 8. Recommendation for pinning

**Pin: GD 2.209x, specifically 2.2091 (Steam, Windows).** Treat gd-levelgen's 2.2081 physics as **unverified** for this version until an in-game parity check passes. Record the pin in `SPEC.md` as "GD 2.2091; physics model = gd-levelgen sim (2.2081), provisional".

Evidence for pinning 2.2091:
1. **It is what the developer runs.** Steam auto-updates, so rolling back means manual depot surgery, a read-only app manifest, an unverified 2.2081 manifest ID and a save-downgrade risk (§3). Staying current removes a whole class of setup failures for a solo developer.
2. **The best export route exists only on 2.209+.** Native `.gdlvl` import needs no mod and no save-file write, and RobTop maintains it (§4). The fallback (`CCLocalLevels.dat` write with the game closed) works on either version.
3. **There is no evidence of gameplay-physics changes.**
   - RobTop's 2.209 notes list no physics, gameplay object or format changes.
   - 2.2091 explicitly restored 2.208 input behaviour.
   - The only new gameplay-side class is a Progress trigger, which we can exclude.
   - `PlayerObject` gained only streak-related methods.
   - The level-string format and header keys are unchanged (§1.2–1.3).
4. **Geode is moving to 2.2091** (v6 beta on 2026-11-20, "ABI compatible with the stable release"). Tooling for 2.2081 will only age. GDShare and Jukebox are tied to Geode either way, and Jukebox's main branch already targets 2.2091.

Evidence against, and why it is not decisive:
- gd-levelgen's simulator was validated tick by tick against **2.2081** with its replay mod. That validation does not carry over automatically.
- 2.209 (before the hotfix) did change input timing.

**Mitigation, required by CLAUDE.md's rule that "physics decides playability":** no level is called "playable" on 2.2091 until the parity check below passes. Until then the validator's verdict is reported as "passes the 2.2081 model; unverified on 2.2091".

**Parity check (M1/M2):**
1. Generate a few tiny classic-mode levels using only cube, ship and wave, yellow and blue orbs, pads and speed portals. Use timings that are tight, but that the simulator says are just possible or just impossible.
2. The developer plays them in-game (§9).
3. For stronger evidence later, port gd-levelgen's `replay-mod` to Geode v6 and 2.2091 and compare traces tick by tick. That needs MSVC and the Geode SDK, so the developer's approval comes first.

**Fallback:** if the parity check shows a mismatch, **roll back to 2.2081** with the depot method (§3), using Geode 5.11.2 and gd-levelgen's tooling unchanged.

**The developer must confirm:**
1. the exact version string in-game (2.2091 expected, not 2.209);
2. that they accept physics being "provisional" until the parity check;
3. whether a native export from their game decodes as described in §4.1 (this also gives us a real fixture);
4. whether a Steam beta branch exists (Properties → Betas).

---

## 9. In-game checklist for the developer (M0/M1)

Close GD before steps 4–5. **Do not edit any file under `%LOCALAPPDATA%\GeometryDash`.**

1. **Version.**
   - **Do:** open GD, find the version shown in the game (settings or info screen), and also check *Steam → Geometry Dash → Properties → Updates/Installed files* for the build.
   - **Report:** the exact version (2.209 or 2.2091) and the Steam build ID, if shown.
2. **Beta branches.**
   - **Do:** open *Steam → Geometry Dash → Properties → Betas*.
   - **Report:** the list of branches, or "none".
3. **Native export fixture.**
   - **Do:** in *Create → My Levels*, make a new empty level named `gdmaker-blank` and place 3 blocks. Use the new **Export** option. Then use **Import** in My Levels to import that same file back.
   - **Report:**
     - where the file was saved, and its exact extension;
     - whether re-import worked;
     - a copy of the file, placed in `gd-maker\playtests\fixtures\`. It is git-ignored if it uses the `.gmd`/`.dat` patterns. The patterns do not include `.gdlvl`, so add `*.gdlvl` to `.gitignore` before committing anything.
4. **Song folder facts (look only, change nothing).**
   - **Do:** in *Options → Audio* (or similar), note whether "No Song Limit" and "Change Custom Songs Location" are on. In File Explorer, open `%LOCALAPPDATA%\GeometryDash` and note **only the naming patterns** of audio files, e.g. `123456.mp3`, `10001234.ogg`, `s1234.ogg`.
   - **Report:** the two option states, plus the patterns and extensions you see. Don't send any files.
5. **Backup before any later test.**
   - **Do:** copy the whole `%LOCALAPPDATA%\GeometryDash` folder to a dated backup folder outside OneDrive, and also do an in-game account save.
   - **Report:** the backup location.

Log the outcome (date, game version, file hash, result) in `docs/ROADMAP.md` or `playtests/`, as CLAUDE.md requires.

---

## 10. What I could not establish

- **Steam versions:**
  - the existence of a Steam beta branch for old GD versions (SteamDB blocked);
  - the **2.2081 depot manifest ID**;
  - the exact Steam release date of 2.2091.
- **2.209x physics:** whether the physics constants are identical to 2.2081, since no published tick-level comparison exists.
- **New objects and keys:** the object ID and exact behaviour of the 2.209 Progress trigger, and the meaning of `k156`.
- **Native import:** whether it accepts a `.gdlvl` written by outside tools, and whether it also accepts `.gmd`.
- **Song files:**
  - the local file names and extensions of music-library songs and SFX;
  - whether the game plays a local `<id>.mp3` for an ID whose server song info fails (option A with a 404 ID).
- **Save compatibility:** what happens when a 2.2091-written save is loaded by 2.2081.
- **TLDNE:** a primary source for the ban (RobTop statement or date), and the project's exact name.
- **RobTop text:** any official RobTop statement on AI-generated levels.

---

## Sources (all accessed 2026-11-22)

Primary or official:
- Steam news API, GD app 322170: https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=322170&count=15&maxlength=0
- App Store version history: https://apps.apple.com/us/app/geometry-dash/id625334537
- Geode: https://geode-sdk.org/ · https://geode-sdk.org/install · https://geode-sdk.org/faq · https://github.com/geode-sdk/geode/releases · https://docs.geode-sdk.org/mods/guidelines · https://api.geode-sdk.org/v1/mods
- Geode bindings: https://github.com/geode-sdk/bindings (bindings/2.2081 and bindings/2.2091 at @9fe7349)
- RobTop FAQ: http://www.robtopgames.com/faq/en/answers/level/

Code read (cloned at the commits given):
- HJfod/GDShare @8fb1854
- HJfod/GMD-API @7d2d496
- UHDanke/gmdkit @bd47620
- Fleeym/jukebox @abb0b3c
- Wyliemaster/gddocs @a50d30b
- MegaCode111REAL/gdlvl.js @acf3f66
- zala0987654321/gdlvl_gmd_converter @62c74bc
- LuckyJojo11/gd-video-level-creator @30ed489
- external/gd-levelgen @9496709
- external/gdforge @a3134f9

Package registries: https://pypi.org (gmdkit, gdparse, gmdbuilder, gd.py) · https://crates.io/crates/gdlib.

Secondary:
- https://fileinfo.com/extension/gdlvl
- https://zala0987654321.github.io/gdlvl_gmd_converter/
- https://gamecodely.com/geometry-dash-2-209
- https://apkpure.com/news/geometry-dash-2-209-update-patch-notes
- https://sites.google.com/view/shots-gd-guide/guide-page/windows-downgrading-guide
- https://github.com/incRxYT/GDrevert
- https://www.dashword.net/posts/how-to-downgrade-geometry-dash-and-restore-your-mods/
- https://uhdanke.github.io/gd_docs/triggers/audio/game_audio_settings
- https://vortexgaming.io/en/postdetail/737855
- https://github.com/entity12208/EditorAI
- https://github.com/RibomX/GD-AI-bridge
- https://github.com/ArrowSlashArrow/gdlib
