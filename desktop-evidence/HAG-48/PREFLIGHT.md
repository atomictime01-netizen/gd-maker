# HAG-48 Pre-Run Manifest & Documented Assumptions (Held Pending Jim `HAG-47` CPU Release)

- **Work ID:** `HAG-48` (`conv-35d5f3`)
- **Author:** Mira (`mira-mxtw2kso`)
- **Date:** `2026-12-20`
- **Status:** **PREPARED & READY — NOT YET RUN** (holding CPU cleanly until Jim releases `HAG-47`).
- **Rule Integrity:** `run_hag48.py` imports `P45.canonicalize_piece_retained_landings` and `P46.apply_minimal_route_preserving_edits` **verbatim** and verifies their exact SHA-256 hashes at runtime before executing any section. Zero tuning, zero repo/freeze edits.

---

## 1. Pre-Run SHA-256 Hashes (`hashes_pre_run.json`)

| File | Bytes | SHA-256 |
|---|---:|---|
| `scratch/HAG-45/pilot_hag45.py` | 45,992 | `e70959e0a4bb84a5d987b73842aec858086c99a6ae14c88e4ca382f88fb95e3f` |
| `scratch/HAG-46/pilot_hag46.py` | 25,343 | `2edbe42b25b5e4bf46d8096cab897950a47311006974a46b5a0b47f80eadda82` |
| `scratch/HAG-48/run_hag48.py` | 18,574 | `99dc8c041f7dc356e1ab95ff8d13d6e96ab32bc21b0aeb7abf4790c9a88b5a2a` |
| `matched_candidates/pixelland.json.gz` | 41,957 | `ac8acfa2e12a332d6963a29addf3822a8988daab0b069da6fe31f5e08204c0af` |
| `matched_candidates/werq.json.gz` | 24,413 | `026d07639bad4e7b43031022964268ec1e848febd35b65b79393394ab8d1e183` |
| `steps/pixelland_judged.json` | 3,321,035 | `76982aca2161a61da4f46920b5d4a99cffbd421916fd27a2a61d11260de75009` |
| `steps/werq_judged.json` | 2,445,421 | `a240f042bf0397f09da07a12f8b561f111adf007738bbe6861d10ad4393e6121` |

---

## 2. Target Set — Remaining 10 Held-Out `TASK-012` Cached Baseline Cube Sections

All 10 held-out sections have `pass=True, fair=True, active=True, flat=0.0`, `enter=cube`, `leave=cube`, `exit_portals=[]`, `max_y <= 292.5`, and `0` sideways hazards:

| # | Section | Baseline Cand | Span `t` (s) | `c0..c1` | Orig Rects | Orig Hazards (Saws) | Orbs / Pads / Portals | Orig Presses / Win |
|---:|---|---:|---|---|---:|---|---|---|
| 1 | `pixelland s00` | `4` | `[0.0, 4.146]` | `630..1231.8` | 20 | 9 (0) | 0 / 0 / 1 (`NormalGravityPortal`) | `4` / `75.0 ms` |
| 2 | `pixelland s01` | `1` | `[4.146, 8.292]` | `1320..2523.6` | 37 | 7 (0) | 0 / 2 (`YellowJumpPad` ×2 at `y=47.0`) / 0 | `2` / `291.7 ms` |
| 3 | `pixelland s03` | `1` | `[12.439, 16.585]` | `3900..5107.6` | 57 | 18 (0) | 0 / 1 (`RedJumpPad` at `y=2.5`) / 0 | `5` / `216.7 ms` |
| 4 | `pixelland s04` | `1` | `[16.585, 20.731]` | `5190..6399.4` | 20 | 8 (0) | 0 / 1 (`YellowJumpPad` at `y=114.5`) / 0 | `5` / `195.8 ms` |
| 5 | `pixelland s06` | `3` | `[24.877, 29.023]` | `7770..8983.0` | 13 | 12 (2) | 0 / 0 / 1 (`NormalGravityPortal`) | `5` / `125.0 ms` |
| 6 | `pixelland s07` | `5` | `[29.023, 33.170]` | `9060..10275.1` | 17 | 7 (2) | 0 / 1 (`YellowJumpPad` at `y=99.5`) / 0 | `4` / `333.3 ms` |
| 7 | `werq s00` | `1` | `[0.0, 3.611]` | `630..1065.1` | 34 | 6 (2) | 1 (`YellowJumpRing`) / 2 (`YellowJumpPad` ×2 at `y=99.5`) / 0 | `3` / `237.5 ms` |
| 8 | `werq s01` | `4` | `[3.611, 7.221]` | `1140..2189.9` | 24 | 12 (1) | 0 / 2 (`YellowJumpPad` at `y=32.0, 39.5`) / 0 | `5` / `145.8 ms` |
| 9 | `werq s02` | `0` | `[7.221, 10.832]` | `2250..3315.0` | 17 | 19 (4) | 1 (`YellowJumpRing`) / 0 / 0 | `5` / `100.0 ms` |
| 10 | `werq s03` | `7` | `[10.832, 14.443]` | `3390..4440.1` | 80 | 15 (2) | 0 / 2 (`PinkJumpPad y=47`, `YellowJumpPad y=137`) / 1 (`NormalGravityPortal`) | `4` / `216.7 ms` |

---

## 3. Documented Section-Specific Assumptions in Unchanged `HAG-45` / `HAG-46` Rules

Logged explicitly prior to execution (no rule changes made):

1. **Elevated & overlapping pads (`pixelland s01/s04/s07`, `werq s00/s01/s03`):** `s02`/`s05` only had a ground pad (`y=2.0`). `HAG-45` preserves pads at their exact raw `(x, y)` and reserves their `30×30` cell via `pad_reserved[bx, by]` without snapping pads onto quantized `30u` block tops; closely spaced pads (`7.5u` apart in `werq s00`, `15u` apart in `pixelland s01`) are kept untouched. Elevated pads may therefore sit off-grid relative to quantized platforms.
2. **Active orbs/pads on route (`werq s00/s02`, `pixelland s03`, etc.):** Neither `s02` nor `s05` activated an orb or pad on `orig_route`. `HAG-46` Rule A (`buffer_jump_ceil_snap`) only inspects solid `landing_snaps` (not orb/pad activations), and `HAG-45`'s spike clearance check runs against `orig_route` only.
3. **Normal gravity / normal cube height assumptions:** `HAG-45` assumes `y_top = ry - 15.0` (normal gravity, normal size, `ny = 12` / `0..360u`, `SPEED = "1x"`, `BAND = "sm"`). Static audit verified `max_y <= 292.5` and `exit_portals = []` across all 10 held-out sections; `NormalGravityPortal` (`oid=10`) in `pixelland s00/s06` and `werq s03` is a no-op in normal gravity and preserved via `orig_portals` (though `HAG-46` `cell_free_of_objects` does not guard `portal_gravity` cells).
4. **Right-edge grid truncation (`c1_grid = floor(c1 / 30) * 30`):** Clips up to `25.1u` off the right edge of `[c0, c1)` (`pixelland s07`: `10275.1 -> 10260.0`; `werq s02`: `3315.0 -> 3300.0`). Static check confirmed all orbs/pads remain inside `[c0, c1_grid]`, though solids/hazards in the last `< 30u` sliver are clipped.
5. **Single-edit scope of `HAG-46` Rules A & B:** Rule A tries at most one `+1` block `ceil`-snap fix (`delta_y < 0`, `stepoff_ticks == 0`) and only accepts if it achieves BOTH `alive_full_inputs` AND `resting_at_exit` in one shot; Rule B shifts at most one `exit` block upstream. Multi-defect routes will honestly fail exact replay rather than being greedily over-edited.
6. **Non-fatal failure recording in `run_hag48.py`:** Unlike `pilot_hag45.py`'s `main()`, `run_hag48.py` does NOT assert `empty_guard_ok` and uses `CHECK_TIME_LIMIT = 20.0` (matching `TASK-012` `s7_readability_compare.judge()`) so all 10 sections produce full metrics and PNGs including any failures.

**Blockers:** None. Ready to run serially as soon as Jim releases `HAG-47` CPU.
