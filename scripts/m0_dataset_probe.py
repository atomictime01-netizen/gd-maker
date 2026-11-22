"""M0 dataset probe: inspect the yusp48 Geometry Dash level dataset and decode a sample.

What it does (one subcommand per step, so each result can be reproduced on its own):

  aqi-check      Re-check that `aqi-punks/geometry-dash-levels` exists (repo API, author listing, search).
  files          List every file (and size) in `yusp48/geometry-dash-levels` at the pinned revision.
  fetch-meta     Download the two metadata-only (`_nodata`) subsets (~273 MB + ~29 MB).
  meta-stats     Field list + types per subset, and statistics (counts, game_version, stars, difficulty,
                 demon/epic/featured, length, objects quantiles, songs, upload age). Writes JSON.
  fetch-shards   Download one data shard per subset (sizes are checked first; ~0.5-0.7 GB each).
  scan-shards    Decode EVERY level in the downloaded shards: encoding, object categories, triggers,
                 header start mode/speed, portals, length in x units, simulator-friendliness flags.
  summarise      Re-print/re-write the scan summary from data/stats/m0_shard_scan.json (no decoding).
  sample         Pick a seeded stratified sample (~50 levels across game_version eras x difficulty)
                 from the scan and print the per-level table.
  alternatives   Size / format / licence of the smaller alternative datasets (kuzheren/*, EditorAI, ...).
  alt-zips       List the members of the two kuzheren zip datasets via HTTP range requests (no download).
  manifest       Source repo, revision, file names, sizes and sha256 of everything downloaded.

Why: M0 needs evidence about what the level data looks like before any data pipeline is designed
(see docs/research/datasets.md). Data lives only under data/ (git-ignored) and is never redistributed.

Decoding reuses gd-levelgen's MIT codec and 2.2081 object table (external/gd-levelgen, read-only clone):
  - gdgen.levelstring.decode_level_string / parse_level  (gzip, zlib and plain-text level strings)
  - gdgen.objects.category_of  (object id -> coarse category, from the table's `type` field)
Header meanings (kA2 start mode, kA4 start speed, kA3 mini, kA8 dual, kA11 upside down) are taken from
gdgen/sim/level.py build_level(); the trigger IDs the simulator does not model come from
gdgen/sim/triggers.py UNSUPPORTED_MOVERS and gdgen/sim/collide.py UNSUPPORTED_TYPES.

Usage (from the repo root, Windows):
  .venv\\Scripts\\python.exe scripts\\m0_dataset_probe.py <subcommand> [options]
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GDGEN = ROOT / "external" / "gd-levelgen"
RAW = ROOT / "data" / "raw" / "yusp48"
STATS = ROOT / "data" / "stats"

REPO = "yusp48/geometry-dash-levels"
REVISION = "e85bb2c726853700104b912b1c46db92cdd365f8"   # main on 2026-11-22 (lastModified 2026-02-17)
META_FILES = {
    "2026_50k_rated": "2026_50k_rated_nodata/2026_50k_rated_nodata.jsonl",
    "2024_300k": "2024_300k_nodata/2024_300k_nodata.jsonl",
}
DEFAULT_SHARDS = ["2026_50k_rated/levels-v2-00020.jsonl", "2024_300k/levels-v1-00033.jsonl"]
MAX_FILE_BYTES = 3_000_000_000           # task budget: no single file over 3 GB
MAX_TOTAL_BYTES = 3_000_000_000          # task budget: total download under ~3 GB

# 2026_50k_rated uses different names for three fields; map them onto the 2024_300k names.
RENAME_2026 = {"name": "level_name", "difficulty_num": "difficulty_numerator",
               "difficulty_den": "difficulty_denominator"}

# --- simulator coverage (cited from gd-levelgen code, commit 9496709) -------------------------------------
# gdgen/sim/triggers.py UNSUPPORTED_MOVERS: triggers whose targets the simulator does NOT move.
SIM_UNSUPPORTED_TRIGGERS = {1346: "rotate", 1347: "follow", 1814: "follow player y", 2067: "scale",
                            3006: "area move", 3007: "area rotate", 3008: "area scale",
                            3016: "advanced follow", 3033: "keyframe"}
# gdgen/sim/triggers.py MOVE, TOGGLE, SPAWN, STOP: triggers the trigger engine simulates.
SIM_ENGINE_TRIGGERS = {901: "move", 1049: "toggle", 1268: "spawn", 1616: "stop"}
# gdgen/sim/collide.py UNSUPPORTED_TYPES = {"DualPortal": "dual"}; object 286 has type DualPortal in
# gdgen/data/objects_2.2081.json.
DUAL_PORTAL_ID = 286
# Triggers assumed to be purely visual/audio (no effect on player physics), chosen by their frame and class
# names in objects_2.2081.json. [ASSUMPTION] - to be confirmed against GDDocs / in-game tests before use.
VISUAL_TRIGGERS = {
    29, 30, 105, 744, 899, 900, 915,            # colour triggers (edit_eTintCol01Btn)
    22, 23, 24, 25, 26, 27, 28, 55, 56, 57, 58, 59, 1915,   # enter effects (edit_ee*)
    32, 33,                                     # ghost trail on/off
    1006, 1007, 1520, 1585,                     # pulse, alpha, shake, animate
    1612, 1613,                                 # hide / show player
    1818, 1819,                                 # BG effect on/off
    1913, 1914, 1916, 2015, 2016, 2062, 2925,   # camera: zoom, static, offset, rotate, guide, edge, mode
    1934, 3605, 3602, 3603,                     # song / edit song / SFX / edit SFX
    2903, 2904, 2905, 2907, 2909, 2910, 2911, 2912, 2913, 2914, 2915, 2916, 2917, 2919, 2920, 2921,
    2922, 2923, 2924,                           # gradient + shader triggers
    2999, 3029, 3030, 3031, 3606, 3612, 3613,   # MG setup, BG/G/MG change, BG/MG speed, UI settings
    3009, 3010, 3014, 3015, 3020, 3021,         # area / enter fade + tint
    3608, 3642,                                 # spawn particle, BPM guide
}
# gdgen/sim/level.py COLLIDABLE: categories that take part in collisions.
COLLIDABLE = frozenset({"solid", "slope", "hazard", "orb", "pad", "portal_mode", "portal_gravity", "portal_mirror",
                        "portal_size", "portal_dual", "teleport", "speed"})
SPEED_PORTALS = {200: 0.7, 201: 0.9, 202: 1.1, 203: 1.3, 1334: 1.6}   # id -> m_playerSpeed (gdgen/sim/level.py)
HEADER_GAMEMODES = ["cube", "ship", "ball", "ufo", "wave", "robot", "spider", "swing"]   # kA2, level.py
HEADER_SPEEDS = [0.9, 0.7, 1.1, 1.3, 1.6]                                           # kA4, level.py
SPEED_NAMES = {0.7: "0.5x", 0.9: "1x", 1.1: "2x", 1.3: "3x", 1.6: "4x"}
LENGTH_NAMES = {0: "tiny", 1: "short", 2: "medium", 3: "long", 4: "XL", 5: "platformer"}  # gdgen/store.py


def _gdgen():
    """Import gd-levelgen's codec and object table (read-only reference clone)."""
    if str(GDGEN) not in sys.path:
        sys.path.insert(0, str(GDGEN))
    from gdgen import levelstring, objects   # noqa: WPS433
    return levelstring, objects


# ---------------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------------
def to_int(v, default=0):
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        return int(v)
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return default


def normalise(rec: dict, subset: str) -> dict:
    """One metadata record -> common field names and typed values (both subsets)."""
    r = dict(rec)
    if subset == "2026_50k_rated":
        for old, new in RENAME_2026.items():
            if old in r:
                r[new] = r.pop(old)
    out = {"subset": subset, "level_id": to_int(r.get("level_id")), "level_name": r.get("level_name")}
    for k in ("version", "player_id", "downloads", "likes", "stars", "difficulty_numerator",
              "difficulty_denominator", "game_version", "coins", "feature_score", "epic", "objects", "length",
              "custom_song_id", "official_song", "copied_id"):
        out[k] = to_int(r.get(k))
    for k in ("demon", "auto", "two_player", "verified_coins"):
        v = r.get(k)
        out[k] = bool(v) if isinstance(v, bool) else str(v) not in ("", "0", "None", "false", "False")
    out["demon_difficulty"] = to_int(r.get("demon_difficulty"), None) if "demon_difficulty" in r else None
    out["upload_date"] = r.get("upload_date")
    out["update_date"] = r.get("update_date")
    return out


def era_of(game_version: int) -> str:
    """GD server game_version -> era label. Mapping [REPORTED GDDocs]: 1-7 = 1.0-1.6, 10 = 1.7, then x10."""
    if game_version <= 7:
        return "1.0-1.6"
    if game_version < 20:
        return "1.7-1.9"
    return {20: "2.0", 21: "2.1", 22: "2.2"}.get(game_version, f"gv{game_version}")


def diff_bucket(stars: int, demon: bool, auto: bool) -> str:
    if stars <= 0:
        return "unrated"
    if demon or stars >= 10:
        return "demon"
    if stars <= 3:
        return "auto-normal(1-3*)"
    if stars <= 7:
        return "hard-harder(4-7*)"
    return "insane(8-9*)"


AGE_RE = re.compile(r"^(\d+)\s+(second|minute|hour|day|week|month|year)s?$")


def age_years(s) -> float | None:
    """Relative age string ('8 years', '3 months') -> years. None if unparseable."""
    m = AGE_RE.match(str(s or "").strip())
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    return n * {"second": 1 / 31536000, "minute": 1 / 525600, "hour": 1 / 8760, "day": 1 / 365,
                "week": 7 / 365, "month": 1 / 12, "year": 1.0}[unit]


def quantiles(values, qs=(0, 0.1, 0.25, 0.5, 0.75, 0.9, 0.99, 1.0)):
    v = sorted(values)
    if not v:
        return {}
    return {f"p{int(q * 100)}": v[min(len(v) - 1, int(round(q * (len(v) - 1))))] for q in qs}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dump(name: str, obj) -> Path:
    STATS.mkdir(parents=True, exist_ok=True)
    p = STATS / name
    p.write_text(json.dumps(obj, indent=1, sort_keys=False, default=str), encoding="utf-8")
    print(f"[wrote {p.relative_to(ROOT)}]")
    return p


# ---------------------------------------------------------------------------------------------------------
# hub queries
# ---------------------------------------------------------------------------------------------------------
def cmd_aqi_check(_args):
    from huggingface_hub import HfApi
    api = HfApi()
    res = {}
    for rt in ("dataset", "model", "space"):
        try:
            res[f"repo_info[{rt}]"] = api.repo_info("aqi-punks/geometry-dash-levels", repo_type=rt).id
        except Exception as e:   # noqa: BLE001 - we want the error text
            res[f"repo_info[{rt}]"] = f"{type(e).__name__}: {str(e).splitlines()[0][:80]}"
    res["datasets by author aqi-punks"] = [d.id for d in api.list_datasets(author="aqi-punks", limit=50)]
    res["models by author aqi-punks"] = [d.id for d in api.list_models(author="aqi-punks", limit=50)]
    res["spaces by author aqi-punks"] = [d.id for d in api.list_spaces(author="aqi-punks", limit=50)]
    res["dataset search 'aqi-punks'"] = [d.id for d in api.list_datasets(search="aqi-punks", limit=50)]
    res["dataset search 'aqi'"] = [d.id for d in api.list_datasets(search="aqi", limit=200)
                                   if any(t in d.id.lower() for t in ("geom", "gd", "dash", "level"))]
    res["dataset search 'geometry' containing 'dash'"] = [
        d.id for d in api.list_datasets(search="geometry", limit=1000) if "dash" in d.id.lower()]
    res["dataset search 'gd-level'/'gdlevel'"] = sorted(
        {d.id for q in ("gd-level", "gdlevel", "gd_level") for d in api.list_datasets(search=q, limit=100)})
    for kind, fn in (("user", api.get_user_overview), ("org", api.get_organization_overview)):
        try:
            fn("aqi-punks")
            res[f"{kind} overview aqi-punks"] = "exists"
        except Exception as e:   # noqa: BLE001
            res[f"{kind} overview aqi-punks"] = f"{type(e).__name__}: {str(e).splitlines()[0][:60]}"
    for k, v in res.items():
        print(f"{k}: {v}")
    dump("m0_aqi_check.json", res)


def cmd_files(_args):
    from huggingface_hub import HfApi
    info = HfApi().dataset_info(REPO, revision=REVISION, files_metadata=True)
    print(f"repo {REPO} sha {info.sha} lastModified {info.last_modified} private={info.private} "
          f"gated={info.gated}\ncard_data: {info.card_data}")
    groups = defaultdict(list)
    for s in info.siblings:
        groups[s.rfilename.split("/")[0]].append(s)
    out = {"repo": REPO, "sha": info.sha, "last_modified": str(info.last_modified),
           "license_in_card": (info.card_data or {}).get("license") if info.card_data else None, "groups": {}}
    for g, files in sorted(groups.items()):
        sizes = [f.size or 0 for f in files]
        out["groups"][g] = {"n_files": len(files), "bytes": sum(sizes),
                            "files": {f.rfilename: {"size": f.size, "sha256": f.lfs.sha256 if f.lfs else None}
                                      for f in files}}
        print(f"{g:28s} files={len(files):3d} total={sum(sizes) / 1e9:7.2f} GB "
              f"min={min(sizes) / 1e6:7.1f} MB max={max(sizes) / 1e6:7.1f} MB")
    dump("m0_files.json", out)


def _download(paths: list[str]) -> None:
    from huggingface_hub import HfApi, hf_hub_download
    info = HfApi().dataset_info(REPO, revision=REVISION, files_metadata=True)
    size = {s.rfilename: s.size or 0 for s in info.siblings}
    total = 0
    for p in paths:
        if p not in size:
            raise SystemExit(f"not in repo: {p}")
        if size[p] > MAX_FILE_BYTES:
            raise SystemExit(f"{p} is {size[p] / 1e9:.2f} GB > per-file budget; stopping")
        if not (RAW / p).exists():
            total += size[p]
    if total > MAX_TOTAL_BYTES:
        raise SystemExit(f"would download {total / 1e9:.2f} GB > budget; stopping")
    print(f"downloading {total / 1e9:.2f} GB")
    for p in paths:
        print(hf_hub_download(REPO, p, repo_type="dataset", revision=REVISION, local_dir=str(RAW)))


def cmd_fetch_meta(_args):
    _download(list(META_FILES.values()) + ["README.md"])


def cmd_fetch_shards(args):
    _download(args.shards)


# ---------------------------------------------------------------------------------------------------------
# metadata statistics
# ---------------------------------------------------------------------------------------------------------
def load_meta(subset: str) -> tuple[list[dict], dict]:
    """Return (normalised records, schema) for one _nodata subset."""
    path = RAW / META_FILES[subset]
    recs, keys, types = [], {}, defaultdict(Counter)
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            raw = json.loads(line)
            for k, v in raw.items():
                keys[k] = keys.get(k, 0) + 1
                t = type(v).__name__
                types[k]["str(empty)" if v == "" else t] += 1
            recs.append((raw, normalise(raw, subset)))
    schema = {k: {"present": n, "types": dict(types[k])} for k, n in keys.items()}
    return recs, schema


def meta_stats(subset: str, pairs: list[tuple[dict, dict]]) -> dict:
    recs = [n for _, n in pairs]
    raw = [r for r, _ in pairs]
    n = len(recs)
    s: dict = {"records": n}
    s["game_version"] = dict(sorted(Counter(r["game_version"] for r in recs).items()))
    s["era"] = dict(Counter(era_of(r["game_version"]) for r in recs).most_common())
    s["stars"] = dict(sorted(Counter(r["stars"] for r in recs).items()))
    s["rated(stars>0)"] = sum(r["stars"] > 0 for r in recs)
    s["difficulty_numerator"] = dict(sorted(Counter(r["difficulty_numerator"] for r in recs).items()))
    s["difficulty_denominator"] = dict(sorted(Counter(r["difficulty_denominator"] for r in recs).items()))
    xt = defaultdict(Counter)
    for r in recs:
        xt[r["stars"]][r["difficulty_numerator"]] += 1
    s["stars_x_difficulty_numerator"] = {k: dict(sorted(v.items())) for k, v in sorted(xt.items())}
    s["demon"] = sum(r["demon"] for r in recs)
    s["auto"] = sum(r["auto"] for r in recs)
    s["demon_difficulty"] = (dict(sorted(Counter(r["demon_difficulty"] for r in recs if r["demon"]).items()))
                             if subset == "2024_300k" else "field absent")
    s["epic"] = dict(sorted(Counter(r["epic"] for r in recs).items()))
    s["featured(feature_score>0)"] = sum(r["feature_score"] > 0 for r in recs)
    s["difficulty_bucket"] = dict(Counter(diff_bucket(r["stars"], r["demon"], r["auto"]) for r in recs).most_common())
    s["length"] = {f"{k} {LENGTH_NAMES.get(k, '?')}": v
                   for k, v in sorted(Counter(r["length"] for r in recs).items())}
    objs = [r["objects"] for r in recs]
    s["objects_quantiles(all)"] = quantiles(objs)
    s["objects_quantiles(objects>0)"] = quantiles([o for o in objs if o > 0])
    s["objects==0"] = sum(o == 0 for o in objs)
    s["objects top values"] = Counter(objs).most_common(8)
    s["objects>=65535"] = sum(o >= 65535 for o in objs)
    by_era = defaultdict(list)
    for r in recs:
        by_era[era_of(r["game_version"])].append(r["objects"])
    s["objects_median_by_era(objects>0)"] = {e: quantiles([o for o in v if o > 0], (0.5,)).get("p50")
                                             for e, v in sorted(by_era.items())}
    s["objects==0_by_era"] = {e: sum(o == 0 for o in v) for e, v in sorted(by_era.items())}
    custom = [r["custom_song_id"] for r in recs if r["custom_song_id"] > 0]
    s["songs"] = {"custom_song_id>0": len(custom), "official (custom_song_id==0)": n - len(custom),
                  "custom id < 10,000,000": sum(c < 10_000_000 for c in custom),
                  "custom id >= 10,000,000": sum(c >= 10_000_000 for c in custom),
                  "distinct custom ids": len(set(custom)),
                  "official_song top": Counter(r["official_song"] for r in recs
                                               if r["custom_song_id"] == 0).most_common(10)}
    s["two_player"] = sum(r["two_player"] for r in recs)
    s["coins"] = dict(sorted(Counter(r["coins"] for r in recs).items()))
    ages = [a for a in (age_years(r["upload_date"]) for r in recs) if a is not None]
    s["upload_age_years_quantiles"] = {k: round(v, 2) for k, v in quantiles(ages).items()}
    s["upload_age_unparsed"] = n - len(ages)
    bins = Counter()
    for a in ages:
        bins["<1y" if a < 1 else f"{int(a)}y"] += 1
    s["upload_age_bins"] = dict(sorted(bins.items(), key=lambda kv: (-1 if kv[0] == "<1y" else int(kv[0][:-1]))))
    s["likes_quantiles"] = quantiles([r["likes"] for r in recs])
    s["downloads_quantiles"] = quantiles([r["downloads"] for r in recs])
    s["level_id_range"] = [min(r["level_id"] for r in recs), max(r["level_id"] for r in recs)]
    likes = [r["likes"] for r in recs]
    s["file_order_sorted_by_likes_desc"] = all(likes[i] >= likes[i + 1] for i in range(n - 1))
    # description encoding
    dec_ok = 0
    for r in raw:
        d = r.get("description") or ""
        try:
            base64.urlsafe_b64decode(d + "=" * (-len(d) % 4)).decode("utf-8")
            dec_ok += bool(d) and bool(re.fullmatch(r"[A-Za-z0-9_\-+/=]+", d))
        except Exception:   # noqa: BLE001
            pass
    s["description_nonempty"] = sum(bool(r.get("description")) for r in raw)
    s["description_base64_utf8_decodable"] = dec_ok
    return s


def cmd_meta_stats(_args):
    out = {"repo": REPO, "revision": REVISION, "schema": {}, "stats": {}}
    ids = {}
    for subset in META_FILES:
        pairs, schema = load_meta(subset)
        out["schema"][subset] = schema
        out["stats"][subset] = meta_stats(subset, pairs)
        ids[subset] = {n["level_id"] for _, n in pairs}
        print(f"\n=== {subset}: {len(pairs)} records, {len(schema)} fields")
        for k, v in schema.items():
            print(f"  {k:24s} present={v['present']:7d} types={v['types']}")
        for k, v in out["stats"][subset].items():
            print(f"  {k}: {v}")
    a, b = ids["2026_50k_rated"], ids["2024_300k"]
    out["overlap_level_ids"] = len(a & b)
    print(f"\nlevel_id overlap between subsets: {len(a & b)}")
    s26, s24 = set(out["schema"]["2026_50k_rated"]), set(out["schema"]["2024_300k"])
    out["fields_only_2026"] = sorted(s26 - s24)
    out["fields_only_2024"] = sorted(s24 - s26)
    out["fields_common"] = sorted(s26 & s24)
    print("fields only in 2026:", out["fields_only_2026"])
    print("fields only in 2024:", out["fields_only_2024"])
    print("fields in both:", out["fields_common"])
    dump("m0_meta_stats.json", out)


# ---------------------------------------------------------------------------------------------------------
# shard decoding
# ---------------------------------------------------------------------------------------------------------
def classify_encoding(s: str) -> str:
    s = s.strip()
    if not s:
        return "empty"
    if s.startswith(("kS", "kA", "1,")) or ";" in s:
        return "plain"
    try:
        blob = base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except Exception:   # noqa: BLE001
        return "bad-base64"
    if blob[:2] == b"\x1f\x8b":
        return "b64-gzip"
    if blob[:1] == b"\x78":
        return "b64-zlib"
    return "b64-unknown"


def x_per_second(speed: float) -> float:
    """Player x speed in units/s: gdgen/sim/triggers.py x_step(speed) * 240 steps/s."""
    _gdgen()
    from gdgen.sim.triggers import x_step
    return x_step(speed) * 240


_CAT = None
_XPS = None


def _init_worker():
    global _CAT, _XPS
    _, objects = _gdgen()
    table = objects.load_objects()
    _CAT = {oid: info.category for oid, info in table.items()}
    # gdgen.objects._category() calls every object whose editor frame starts with "edit_e" a trigger. That also
    # catches objects the table itself types as "Decoration" (914 text, 1586/1700/2065 particles, 1615 counter
    # label). They have no gameplay effect, so this probe counts them as deco.
    for oid, info in table.items():
        if info.type == "Decoration" and info.category == "trigger":
            _CAT[oid] = "deco"
    _XPS = {sp: x_per_second(sp) for sp in HEADER_SPEEDS}


def analyse_line(args) -> dict:
    """Decode one shard record and summarise it. Runs in a worker process."""
    subset, line = args
    if _CAT is None:
        _init_worker()
    levelstring, _ = _gdgen()
    raw = json.loads(line)
    meta = normalise(raw, subset)
    ls = raw.get("level_string") or ""
    out = {k: meta[k] for k in ("subset", "level_id", "level_name", "game_version", "stars", "demon", "auto",
                                "feature_score", "epic", "length", "objects", "two_player", "custom_song_id")}
    out["era"] = era_of(meta["game_version"])
    out["difficulty"] = diff_bucket(meta["stars"], meta["demon"], meta["auto"])
    out["encoding"] = classify_encoding(ls)
    out["string_chars"] = len(ls)
    try:
        text = levelstring.level_text(ls)
    except Exception as e:   # noqa: BLE001
        out["decode_error"] = f"{type(e).__name__}: {e}"[:120]
        return out
    out["text_chars"] = len(text)
    parts = text.split(";")
    header = levelstring.parse_header(parts[0])
    out["header_keys"] = sorted(header.keys(), key=lambda k: (k[:2], to_int(k[2:], 999)))
    out["header_is_kS_old_colors"] = "kS38" not in header and any(k.startswith("kS") for k in header)
    mode_i, speed_i = to_int(header.get("kA2")), to_int(header.get("kA4"))
    out["start_mode"] = HEADER_GAMEMODES[mode_i] if 0 <= mode_i < len(HEADER_GAMEMODES) else f"?{mode_i}"
    start_speed = HEADER_SPEEDS[speed_i] if 0 <= speed_i < len(HEADER_SPEEDS) else 0.9
    out["start_speed"] = SPEED_NAMES[start_speed]
    out["start_mini"] = header.get("kA3") == "1"
    out["start_dual"] = header.get("kA8") == "1"
    out["start_upside_down"] = header.get("kA11") == "1"
    out["header_kA22"] = header.get("kA22")
    cats, trig, portal_ids, unknown_ids = Counter(), Counter(), Counter(), Counter()
    n_obj = key1_not_first = 0
    max_x_all = max_x_play = 0.0
    speed_changes = []
    touch_trig = move_lockY_or_target = 0
    collidable_groups: set[int] = set()          # groups (key 57) holding at least one collidable object
    unsup_targets: set[int] = set()              # target groups (key 51) of triggers the sim does not run
    mover_targets: set[int] = set()              # target groups (key 51) of move/toggle triggers
    for p in parts[1:]:
        if not p:
            continue
        n_obj += 1
        kv = p.split(",")
        if kv[0] != "1":
            key1_not_first += 1
        o = dict(zip(kv[::2], kv[1::2]))
        oid = to_int(o.get("1"), -1)
        cat = _CAT.get(oid, "unknown")
        cats[cat] += 1
        if cat == "unknown":
            unknown_ids[oid] += 1
        try:
            x = float(o.get("2", "0") or 0)
        except ValueError:
            x = 0.0
        max_x_all = max(max_x_all, x)
        if cat == "trigger":
            trig[oid] += 1
            # gdgen/sim/triggers.py parse_triggers(): only move/toggle/spawn/stop are run; for those,
            # touch-triggered (key 11) firing and move lock-Y (59) / to-target (100) are approximations.
            if oid in SIM_ENGINE_TRIGGERS and o.get("11") == "1":
                touch_trig += 1
            if oid == 901 and (o.get("59") == "1" or o.get("100") == "1"):
                move_lockY_or_target += 1
            tgt = to_int(o.get("51"))
            if tgt:
                if oid in SIM_UNSUPPORTED_TRIGGERS:
                    unsup_targets.add(tgt)
                elif oid in (901, 1049):
                    mover_targets.add(tgt)
        elif cat.startswith("portal") or cat in ("speed", "teleport"):
            portal_ids[oid] += 1
            if cat == "speed" and oid in SPEED_PORTALS:
                speed_changes.append((x, SPEED_PORTALS[oid]))
        if cat in COLLIDABLE and o.get("121") != "1":          # gdgen/sim/level.py COLLIDABLE, no-touch key 121
            for g in (o.get("57") or "").split("."):
                if g.isdigit():
                    collidable_groups.add(int(g))
        if cat in ("solid", "slope", "hazard", "orb", "pad", "portal_mode", "portal_gravity", "portal_mirror",
                   "portal_size", "portal_dual", "teleport"):
            max_x_play = max(max_x_play, x)
    out["n_objects"] = n_obj
    out["key1_not_first"] = key1_not_first
    out["categories"] = dict(cats)
    out["triggers"] = {str(k): v for k, v in sorted(trig.items())}
    out["portal_ids"] = {str(k): v for k, v in sorted(portal_ids.items())}
    out["unknown_ids"] = {str(k): v for k, v in sorted(unknown_ids.items())}
    out["max_x_all"] = round(max_x_all, 1)
    out["length_x"] = round(max_x_play, 1)
    # rough duration: integrate speed portals (by x, ignoring whether they are spawn/touch triggered)
    t, x0, sp = 0.0, 0.0, start_speed
    for x, s in sorted(speed_changes):
        if x >= max_x_play:
            break
        if x > x0:
            t += (x - x0) / _XPS[sp]
            x0 = x
        sp = s
    t += max(0.0, max_x_play - x0) / _XPS[sp]
    out["duration_s_est"] = round(t, 1)
    # simulator friendliness flags
    unsup = sorted(k for k in trig if k in SIM_UNSUPPORTED_TRIGGERS)
    out["sim_unsupported_triggers"] = [SIM_UNSUPPORTED_TRIGGERS[k] for k in unsup]
    out["has_dual"] = portal_ids.get(DUAL_PORTAL_ID, 0) > 0 or out["start_dual"]
    out["platformer"] = meta["length"] == 5
    other = sorted(k for k in trig if k not in SIM_ENGINE_TRIGGERS and k not in SIM_UNSUPPORTED_TRIGGERS
                   and k not in VISUAL_TRIGGERS and k != 31)   # 31 = start position (category start_pos anyway)
    out["unclassified_or_logic_triggers"] = other
    out["touch_triggers"] = touch_trig
    out["move_lockY_or_target"] = move_lockY_or_target
    out["unsup_hits_gameplay"] = bool(unsup_targets & collidable_groups)
    out["movers_hit_gameplay"] = bool(mover_targets & collidable_groups)
    base = not out["has_dual"] and not out["platformer"]
    # Tier A (strict): no trigger of gd-levelgen's "not simulated" list anywhere, no dual, not platformer.
    out["friendly_A_sim_list"] = base and not unsup
    # Tier A2 (relaxed): such triggers allowed if none of their target groups holds a collidable object
    # (the same rule gdgen/sim/level.py build_level() uses to decide what it must drop).
    out["friendly_A2_gameplay_unaffected"] = base and not out["unsup_hits_gameplay"]
    # Tier B (best estimate of "sim models the gameplay exactly"): A2 + no trigger outside
    # {engine-simulated, assumed-visual} + no approximated engine behaviour (touch firing, lock-Y, to-target).
    out["friendly_B_conservative"] = (out["friendly_A2_gameplay_unaffected"] and not other and touch_trig == 0
                                      and move_lockY_or_target == 0)
    # Tier C (static gameplay): B + no move/toggle trigger targets a group holding a collidable object.
    out["friendly_C_static"] = out["friendly_B_conservative"] and not out["movers_hit_gameplay"]
    return out


def iter_shard(path: Path, subset: str):
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                yield subset, line


def cmd_scan_shards(args):
    jobs = []
    for rel in args.shards:
        subset = rel.split("/")[0]
        jobs.append((RAW / rel, subset))
    results = []
    with Pool(args.workers, initializer=_init_worker) as pool:
        for path, subset in jobs:
            print(f"scanning {path.relative_to(ROOT)} ...", flush=True)
            for i, r in enumerate(pool.imap(analyse_line, iter_shard(path, subset), chunksize=4)):
                r["shard"] = path.name
                results.append(r)
                if (i + 1) % 1000 == 0:
                    print(f"  {i + 1}", flush=True)
    dump("m0_shard_scan.json", results)
    summarise_scan(results)


def summarise_scan(results: list[dict]) -> dict:
    summary = {}
    for subset in sorted({r["subset"] for r in results}):
        rs = [r for r in results if r["subset"] == subset]
        ok = [r for r in rs if "decode_error" not in r]
        s = {"levels": len(rs), "decode_errors": len(rs) - len(ok),
             "encoding": dict(Counter(r["encoding"] for r in rs)),
             "era": dict(Counter(r["era"] for r in rs).most_common()),
             "difficulty": dict(Counter(r["difficulty"] for r in rs).most_common()),
             "platformer": sum(r["platformer"] for r in rs)}
        tot = Counter()
        for r in ok:
            tot.update(r["categories"])
        n_all = sum(tot.values())
        s["object_category_share(all objects)"] = {k: round(v / n_all, 4) for k, v in tot.most_common()}
        s["n_objects_quantiles"] = quantiles([r["n_objects"] for r in ok])
        def _cmp(r):
            m, d = r["objects"], r["n_objects"]
            if m == 0:
                return "meta 0 (not recorded)"
            if m == 65535:
                return "meta 65535 (cap)"
            if m == d:
                return "equal"
            if abs(m - d) <= max(10, 0.01 * d):
                return "within 1% / 10 objects"
            return "differs"
        s["meta_objects_vs_decoded"] = dict(Counter(_cmp(r) for r in ok).most_common())
        s["levels_with_zero_objects"] = sum(r["n_objects"] == 0 for r in ok)
        unk = Counter()
        for r in ok:
            unk.update(r.get("unknown_ids", {}).keys())
        s["unknown_object_ids(levels, top10)"] = unk.most_common(10)
        s["key1_not_first(levels)"] = sum(r["key1_not_first"] > 0 for r in ok)
        sane = [r for r in ok if 0 < r["length_x"] <= 1e6]     # a few levels park objects at x = 1e9..1e18
        s["length_x>1e6(outliers)"] = sum(r["length_x"] > 1e6 for r in ok)
        s["length_x_quantiles(0<x<=1e6)"] = quantiles([r["length_x"] for r in sane])
        s["duration_s_est_quantiles(0<x<=1e6)"] = quantiles([r["duration_s_est"] for r in sane])
        hk = Counter()
        for r in ok:
            hk.update(r["header_keys"])
        s["header_key_presence(levels)"] = dict(hk.most_common())
        s["header_old_colour_format(no kS38)"] = sum(r["header_is_kS_old_colors"] for r in ok)
        s["start_mode"] = dict(Counter(r["start_mode"] for r in ok).most_common())
        s["start_speed"] = dict(Counter(r["start_speed"] for r in ok).most_common())
        s["levels_with_any_trigger"] = sum(bool(r["triggers"]) for r in ok)
        trig_levels = Counter()
        for r in ok:
            trig_levels.update(r["triggers"].keys())
        s["trigger_id_level_counts(top30)"] = trig_levels.most_common(30)
        unsup = Counter()
        for r in ok:
            unsup.update(r["sim_unsupported_triggers"])
        s["levels_with_sim_unsupported_trigger"] = sum(bool(r["sim_unsupported_triggers"]) for r in ok)
        s["sim_unsupported_trigger_level_counts"] = dict(unsup.most_common())
        s["levels_with_dual"] = sum(r["has_dual"] for r in ok)
        other = Counter()
        for r in ok:
            other.update(r["unclassified_or_logic_triggers"])
        s["levels_with_other_trigger"] = sum(bool(r["unclassified_or_logic_triggers"]) for r in ok)
        s["other_trigger_level_counts(top20)"] = other.most_common(20)
        s["levels_with_touch_trigger"] = sum(r["touch_triggers"] > 0 for r in ok)
        portal_levels = Counter()
        for r in ok:
            portal_levels.update(r["portal_ids"].keys())
        s["portal_id_level_counts"] = portal_levels.most_common()
        for tier in ("friendly_A_sim_list", "friendly_A2_gameplay_unaffected", "friendly_B_conservative",
                     "friendly_C_static"):
            s[tier] = f"{sum(r[tier] for r in ok)}/{len(ok)} ({100 * sum(r[tier] for r in ok) / max(1, len(ok)):.1f}%)"
            by = defaultdict(lambda: [0, 0])
            for r in ok:
                by[r["era"]][0] += r[tier]
                by[r["era"]][1] += 1
            s[tier + "_by_era"] = {e: f"{a}/{b}" for e, (a, b) in sorted(by.items())}
            byd = defaultdict(lambda: [0, 0])
            for r in ok:
                byd[r["difficulty"]][0] += r[tier]
                byd[r["difficulty"]][1] += 1
            s[tier + "_by_difficulty"] = {e: f"{a}/{b}" for e, (a, b) in sorted(byd.items())}
            byf = defaultdict(lambda: [0, 0])
            for r in ok:
                byf["featured" if r["feature_score"] > 0 else "not featured"][0] += r[tier]
                byf["featured" if r["feature_score"] > 0 else "not featured"][1] += 1
            s[tier + "_by_featured"] = {e: f"{a}/{b}" for e, (a, b) in sorted(byf.items())}
        b_no_dual = [r for r in ok if not r["platformer"] and not r["unsup_hits_gameplay"]
                     and not r["unclassified_or_logic_triggers"] and r["touch_triggers"] == 0
                     and r["move_lockY_or_target"] == 0]
        s["B_if_dual_were_supported"] = f"{len(b_no_dual)}/{len(ok)} ({100 * len(b_no_dual) / max(1, len(ok)):.1f}%)"
        s["B_blockers(levels)"] = {
            "dual portal or start dual": sum(r["has_dual"] for r in ok),
            "unsupported trigger targets a collidable group": sum(r["unsup_hits_gameplay"] for r in ok),
            "logic/unclassified trigger": sum(bool(r["unclassified_or_logic_triggers"]) for r in ok),
            "touch-triggered move/toggle/spawn/stop": sum(r["touch_triggers"] > 0 for r in ok),
            "move lock-Y / to-target": sum(r["move_lockY_or_target"] > 0 for r in ok),
            "platformer": sum(r["platformer"] for r in ok)}
        summary[subset] = s
        print(f"\n=== scan summary {subset}")
        for k, v in s.items():
            print(f"  {k}: {v}")
    dump("m0_shard_scan_summary.json", summary)
    return summary


def cmd_summarise(_args):
    results = json.loads((STATS / "m0_shard_scan.json").read_text(encoding="utf-8"))
    summarise_scan(results)


# ---------------------------------------------------------------------------------------------------------
# stratified sample
# ---------------------------------------------------------------------------------------------------------
def share(r: dict, cats: tuple[str, ...]) -> float:
    n = max(1, r["n_objects"])
    return sum(r["categories"].get(c, 0) for c in cats) / n


GROUPS = {
    "solid": ("solid", "slope"), "hazard": ("hazard",), "orb": ("orb",), "pad": ("pad",),
    "portal": ("portal_mode", "portal_gravity", "portal_mirror", "portal_size", "portal_dual", "teleport", "speed"),
    "trigger": ("trigger",), "deco": ("deco",), "other": ("collectible", "start_pos", "unknown"),
}


def cmd_sample(args):
    results = json.loads((STATS / "m0_shard_scan.json").read_text(encoding="utf-8"))
    rng = random.Random(args.seed)
    picked = []
    for subset in sorted({r["subset"] for r in results}):
        rs = [r for r in results if r["subset"] == subset and "decode_error" not in r]
        strata = defaultdict(list)
        for r in rs:
            strata[(r["era"], r["difficulty"])].append(r)
        for v in strata.values():
            rng.shuffle(v)
        keys = sorted(strata)
        quota = args.n // 2
        got = []
        while len(got) < quota and any(strata[k] for k in keys):
            for k in keys:            # round-robin across (era, difficulty) strata
                if strata[k] and len(got) < quota:
                    got.append(strata[k].pop())
        picked += got
    rows = []
    for r in picked:
        trig = r["triggers"]
        modes = sorted({_mode_name(int(k)) for k in r["portal_ids"] if _mode_name(int(k))})
        rows.append({
            "subset": r["subset"][:4], "level_id": r["level_id"], "era": r["era"], "gv": r["game_version"],
            "diff": r["difficulty"], "feat": int(r["feature_score"] > 0), "enc": r["encoding"],
            "objs": r["n_objects"], **{g: round(100 * share(r, c), 1) for g, c in GROUPS.items()},
            "start": f"{r['start_mode']}/{r['start_speed']}" + ("/mini" if r["start_mini"] else ""),
            "mode_portals": ",".join(modes) or "-",
            "portal_ids": ",".join(f"{k}x{v}" for k, v in r["portal_ids"].items()) or "-",
            "trigger_ids": ",".join(sorted(trig, key=int)) or "-",
            "len_x": r["length_x"], "dur_s": r["duration_s_est"],
            "A": int(r["friendly_A_sim_list"]), "A2": int(r["friendly_A2_gameplay_unaffected"]),
            "B": int(r["friendly_B_conservative"]),
            "C": int(r["friendly_C_static"]),
        })
    dump("m0_sample.json", rows)
    # compact Markdown table used in docs/research/datasets.md
    md = ["| # | set | level_id | gv (era) | difficulty | feat | objects | solid/haz/orb/pad/portal/trig/deco % "
          "| start | mode portals | other portal IDs | trigger IDs | len x | est. s | A/A2/B/C |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        mode_ids = {k for k in (r["portal_ids"].split(",") if r["portal_ids"] != "-" else [])}
        other = sorted({int(x.split("x")[0]) for x in mode_ids if not _mode_name(int(x.split("x")[0]))})
        shares = "/".join(f"{r[g]:.0f}" if r[g] >= 1 or r[g] == 0 else f"{r[g]:.1f}"
                          for g in ("solid", "hazard", "orb", "pad", "portal", "trigger", "deco"))
        md.append(f"| {i} | {r['subset']} | {r['level_id']} | {r['gv']} ({r['era']}) | {r['diff']} | {r['feat']} "
                  f"| {r['objs']:,} | {shares} | {r['start']} | {r['mode_portals']} "
                  f"| {','.join(map(str, other)) or '-'} | {r['trigger_ids']} | {r['len_x']:,.0f} | {r['dur_s']} "
                  f"| {r['A']}/{r['A2']}/{r['B']}/{r['C']} |")
    (STATS / "m0_sample_table.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"[wrote {(STATS / 'm0_sample_table.md').relative_to(ROOT)}]")
    cols = list(rows[0].keys())
    print("| " + " | ".join(cols) + " |")
    print("|" + "---|" * len(cols))
    for row in rows:
        print("| " + " | ".join(str(row[c]) for c in cols) + " |")
    print(f"\nsample size {len(rows)}; friendly A {sum(r['A'] for r in rows)}, A2 {sum(r['A2'] for r in rows)}, B {sum(r['B'] for r in rows)}, "
          f"C {sum(r['C'] for r in rows)}")
    print("strata:", Counter((r["era"], r["diff"]) for r in rows))


_MODE_IDS = None


def _mode_name(oid: int) -> str | None:
    global _MODE_IDS
    if _MODE_IDS is None:
        _, objects = _gdgen()
        _MODE_IDS = {i: objects.GAMEMODE_BY_TYPE[o.type] for i, o in objects.load_objects().items()
                     if o.type in objects.GAMEMODE_BY_TYPE}
    return _MODE_IDS.get(oid)


# ---------------------------------------------------------------------------------------------------------
# alternatives + manifest
# ---------------------------------------------------------------------------------------------------------
ALTERNATIVES = [
    "kuzheren/geometry-dash-levels", "kuzheren/geometry-dash-dataset-5k", "kuzheren/geometry-dash-retro-levels",
    "kuzheren/geometry-dash-levels-tensors", "kuzheren/geometry-dash-levels-tensors-2",
    "kuzheren/geometry-dash-retro-tokenized-v2", "EditorAI-Geode/editorai-training-data",
    "Leafly/GD_Level", "moferryt/gd_prompt_to_level", "Moggerd/GeometryDash",
    "YLMJprojectadminister/GeometryDashEdition", "Dagton/geometrydashbreeze", "Realluke/geometry-dash-images",
]


def cmd_alternatives(_args):
    from huggingface_hub import HfApi
    api = HfApi()
    out = {}
    extra = [d.id for d in api.list_datasets(author="kuzheren", limit=200)]
    print("all kuzheren datasets:", extra)
    for rid in dict.fromkeys(ALTERNATIVES + [e for e in extra if "geometry" in e.lower() or "gd" in e.lower()]):
        try:
            info = api.dataset_info(rid, files_metadata=True)
        except Exception as e:   # noqa: BLE001
            out[rid] = {"error": f"{type(e).__name__}: {str(e).splitlines()[0][:80]}"}
            print(rid, out[rid])
            continue
        files = {s.rfilename: s.size for s in info.siblings}
        exts = Counter(Path(f).suffix or f for f in files)
        card = info.card_data.to_dict() if info.card_data else {}
        out[rid] = {"sha": info.sha, "last_modified": str(info.last_modified), "license": card.get("license"),
                    "n_files": len(files), "bytes": sum(v or 0 for v in files.values()),
                    "extensions": dict(exts), "gated": info.gated,
                    "files_sample": dict(list(files.items())[:12]),
                    "card_keys": sorted(card.keys()), "tags": info.tags}
        print(f"{rid}: {len(files)} files {out[rid]['bytes'] / 1e6:.1f} MB licence={card.get('license')} "
              f"ext={dict(exts)} modified={info.last_modified}")
    dump("m0_alternatives.json", out)


def list_remote_zip(url: str) -> list[tuple[str, int]]:
    """List a remote zip's members with HTTP range requests (reads only the central directory, not the data)."""
    import struct

    import requests
    head = requests.head(url, allow_redirects=True, timeout=60)
    size = int(head.headers["Content-Length"])
    tail_len = min(size, 1 << 16)
    tail = requests.get(url, headers={"Range": f"bytes={size - tail_len}-{size - 1}"}, timeout=60).content
    eocd = tail.rfind(b"PK\x05\x06")
    if eocd < 0:
        raise ValueError("no end-of-central-directory record (zip64 not handled)")
    n_entries, cd_size, cd_off = struct.unpack("<HII", tail[eocd + 10:eocd + 20])
    cd = requests.get(url, headers={"Range": f"bytes={cd_off}-{cd_off + cd_size - 1}"}, timeout=120).content
    out, p = [], 0
    while p < len(cd) and cd[p:p + 4] == b"PK\x01\x02":
        usize = struct.unpack("<I", cd[p + 24:p + 28])[0]
        nlen, elen, clen = struct.unpack("<HHH", cd[p + 28:p + 34])
        out.append((cd[p + 46:p + 46 + nlen].decode("utf-8", "replace"), usize))
        p += 46 + nlen + elen + clen
    assert len(out) == n_entries or n_entries == 0xFFFF, (len(out), n_entries)
    return out


ZIPS = {"kuzheren/geometry-dash-levels": ("a54812294a", "dataset.zip"),
        "kuzheren/geometry-dash-dataset-5k": ("bb2ee2e570", "GeometryDashLevels.zip")}


def cmd_alt_zips(_args):
    from huggingface_hub import HfApi, hf_hub_url
    out = {}
    for rid, (_, fname) in ZIPS.items():
        sha = HfApi().dataset_info(rid).sha
        members = list_remote_zip(hf_hub_url(rid, fname, repo_type="dataset", revision=sha))
        exts = Counter(Path(n).suffix for n, _ in members if not n.endswith("/"))
        out[rid] = {"revision": sha, "file": fname, "members": len(members), "extensions": dict(exts),
                    "uncompressed_bytes": sum(s for _, s in members), "first_members": members[:8]}
        print(rid, json.dumps(out[rid], indent=1))
    dump("m0_alt_zips.json", out)


def cmd_manifest(_args):
    from huggingface_hub import HfApi
    info = HfApi().dataset_info(REPO, revision=REVISION, files_metadata=True)
    remote = {s.rfilename: (s.size, s.lfs.sha256 if s.lfs else None) for s in info.siblings}
    rows = []
    for p in sorted(RAW.rglob("*")):
        if not p.is_file() or ".cache" in p.parts:
            continue
        rel = p.relative_to(RAW).as_posix()
        digest = sha256_file(p)
        rsize, rsha = remote.get(rel, (None, None))
        rows.append({"source": f"hf://datasets/{REPO}@{REVISION}/{rel}", "local": p.relative_to(ROOT).as_posix(),
                     "bytes": p.stat().st_size, "sha256": digest, "remote_bytes": rsize,
                     "sha256_matches_hub_lfs": (digest == rsha) if rsha else "n/a (not LFS)"})
    for r in rows:
        print(f"{r['local']}  {r['bytes']:,} B  sha256={r['sha256']}  hub_match={r['sha256_matches_hub_lfs']}")
    print(f"total {sum(r['bytes'] for r in rows) / 1e9:.3f} GB")
    dump("m0_manifest.json", {"repo": REPO, "revision": REVISION, "files": rows})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("aqi-check").set_defaults(fn=cmd_aqi_check)
    sub.add_parser("files").set_defaults(fn=cmd_files)
    sub.add_parser("fetch-meta").set_defaults(fn=cmd_fetch_meta)
    sub.add_parser("meta-stats").set_defaults(fn=cmd_meta_stats)
    p = sub.add_parser("fetch-shards")
    p.add_argument("--shards", nargs="+", default=DEFAULT_SHARDS)
    p.set_defaults(fn=cmd_fetch_shards)
    p = sub.add_parser("scan-shards")
    p.add_argument("--shards", nargs="+", default=DEFAULT_SHARDS)
    p.add_argument("--workers", type=int, default=4)
    p.set_defaults(fn=cmd_scan_shards)
    sub.add_parser("summarise").set_defaults(fn=cmd_summarise)
    p = sub.add_parser("sample")
    p.add_argument("--n", type=int, default=50)
    p.add_argument("--seed", type=int, default=0)
    p.set_defaults(fn=cmd_sample)
    sub.add_parser("alternatives").set_defaults(fn=cmd_alternatives)
    sub.add_parser("alt-zips").set_defaults(fn=cmd_alt_zips)
    sub.add_parser("manifest").set_defaults(fn=cmd_manifest)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
