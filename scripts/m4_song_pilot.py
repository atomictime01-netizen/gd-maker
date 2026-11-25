r"""M4 song pilot (decision D-013; approved by the developer on 2026-11-25 with the limits below).

Goal: pair a small set of real songs with dataset levels and check that the levels line up with their songs.

Limits (hard-coded on purpose):
- at most MAX_SONGS = 300 songs;
- song-link lookups on RobTop's server (getGJSongInfo) at most once every LOOKUP_DELAY = 4 s, backing off when
  the server says to slow down (client: gd-levelgen's GDClient, MIT);
- each audio file is deleted as soon as its features are extracted; at most one audio file is on disk at a time;
- nothing is redistributed; data\songs\ is git-ignored.

Steps (each is resumable):
  select    pick the most-used custom songs among usable local levels (no dual, <= 10% moved obstacles; then
            <= 20% if fewer than MAX_SONGS)                           -> data\songs\pilot\songs.json
  urls      find each song's download link                             -> data\songs\pilot\urls.jsonl
  fetch     download -> features (beats, onsets; gdmaker.music.supplement.standalone) -> delete the audio
                                                                       -> data\songs\features\<id>.json.gz
  align     per level: do its orbs and pads fall on the song's onsets and beat grid?
                                                                       -> data\songs\pilot\alignment.json

Go / no-go for more songs (written 2026-11-25 BEFORE the first alignment result; the developer allowed up to
1,000 songs "if the alignment check shows levels do line up with their songs"):
  GO when, over levels with at least 10 orbs/pads inside the song,
    - the median lift (share of orbs/pads within +-50 ms of an onset, minus the same after random time shifts)
      is at least 0.10, and
    - at least half of the levels have a lift above 0.10.
  Otherwise stop at 300 and report.

Result 2026-11-26: NO-GO (median lift 0.007; 14% of levels above 0.10), so the pilot stopped at 300 songs.
Looking into it afterwards showed the rule measures at the wrong moment: averaged over all levels, orbs and pads
match onsets best when shifted about 80 ms EARLIER (the player touches an object roughly a block before its
centre reaches the object's centre). 'align' therefore also reports ``lift_contact`` (markers shifted by
CONTACT_S). That number is post hoc: it is reported, never used for the go/no-go. docs/RESEARCH.md section 2.16.

  align --all-levels   uses every usable level of --dataset whose song already has features (no downloads); this is
                       how the older 2024 levels in v1 are tested against the 289 pilot songs.

Usage:  .venv\Scripts\python.exe -I scripts\m4_song_pilot.py select|urls|fetch|align [--dataset v0] [--max-songs N]
        .venv\Scripts\python.exe -I scripts\m4_song_pilot.py align --dataset v1 --all-levels
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MAX_SONGS = 300
LOOKUP_DELAY = 4.0
DOWNLOAD_DELAY = 1.5
MAX_BYTES = 30 * 1024 * 1024
LIBRARY_MIN_ID = 10_000_000
# Music-library songs sit at a fixed CDN address [REPORTED gd-levelgen scripts/fetch_song_urls.py @9496709].
LIBRARY_URL = "https://geometrydashfiles.b-cdn.net/music/{id}.ogg"
PILOT = ROOT / "data" / "songs" / "pilot"
FEATURES = ROOT / "data" / "songs" / "features"
AUDIO_TMP = ROOT / "data" / "songs" / "tmp_audio"
# Post-hoc contact correction for 'align' (see the module docstring): measured peak of the all-level lag curve.
CONTACT_S = 0.08


def iter_levels(dataset: str):
    for split in ("train", "val", "test"):
        with gzip.open(ROOT / "data" / "processed" / dataset / f"{split}.jsonl.gz", "rt", encoding="utf-8") as f:
            for line in f:
                yield json.loads(line)


def usable(rec: dict, max_moved: float) -> bool:
    f = rec["flags"]
    return not f["dual"] and f["moved_share"] <= max_moved and rec["custom_song_id"] > 0


def cmd_select(args) -> int:
    counts, levels = Counter(), {}
    tiers = {0.10: [], 0.20: []}
    for rec in iter_levels(args.dataset):
        for thr in tiers:
            if usable(rec, thr):
                tiers[thr].append((rec["custom_song_id"], rec["level_id"]))
    chosen: list[int] = []
    for thr in (0.10, 0.20):
        c = Counter(s for s, _ in tiers[thr])
        for sid, _ in sorted(c.items(), key=lambda kv: (-kv[1], kv[0])):
            if sid not in chosen and len(chosen) < MAX_SONGS:
                chosen.append(sid)
    for sid, lid in tiers[0.20]:
        if sid in chosen:
            levels.setdefault(sid, []).append(lid)
            counts[sid] += 1
    PILOT.mkdir(parents=True, exist_ok=True)
    out = {"dataset": args.dataset, "max_songs": MAX_SONGS,
           "songs": [{"id": s, "levels": sorted(levels[s])} for s in chosen]}
    (PILOT / "songs.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    n_lib = sum(1 for s in chosen if s >= LIBRARY_MIN_ID)
    print(f"{len(chosen)} songs ({n_lib} music-library, {len(chosen) - n_lib} Newgrounds) covering "
          f"{sum(counts.values())} usable levels; strict tier (<=10% moved): {len(tiers[0.10])} levels")
    return 0


def _songs() -> list[dict]:
    return json.loads((PILOT / "songs.json").read_text(encoding="utf-8"))["songs"][:MAX_SONGS]


def _read_jsonl(path: Path) -> dict[int, dict]:
    if not path.exists():
        return {}
    return {r["id"]: r for r in (json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l)}


def cmd_urls(args) -> int:
    sys.path.insert(0, str(ROOT / "external" / "gd-levelgen"))
    import urllib.parse

    from gdgen.server import GDClient, RateLimited, ServerError, parse_kv
    out_path = PILOT / "urls.jsonl"
    done = _read_jsonl(out_path)
    todo = [s["id"] for s in _songs() if s["id"] not in done]
    print(f"{len(done)} already resolved, {len(todo)} to go (one request every {LOOKUP_DELAY:.0f} s)", flush=True)
    client = GDClient(delay=LOOKUP_DELAY)
    backoff = 0.0
    with open(out_path, "a", encoding="utf-8") as out:
        for n, sid in enumerate(todo, 1):
            if sid >= LIBRARY_MIN_ID:
                rec = {"id": sid, "url": LIBRARY_URL.format(id=sid), "source": "library"}
            else:
                for attempt in range(6):
                    try:
                        text = client.post("getGJSongInfo.php", songID=str(sid))
                        backoff = 0.0
                        break
                    except RateLimited as e:
                        backoff = min(max(backoff * 2, 60), 900)
                        print(f"  rate limited ({str(e)[:60]}); pausing {backoff:.0f} s", flush=True)
                    except ServerError as e:
                        backoff = min(max(backoff * 2, 15), 900)
                        print(f"  server error ({str(e)[:60]}); retry in {backoff:.0f} s", flush=True)
                    time.sleep(backoff)
                else:
                    print("  giving up for now (server keeps refusing); run 'urls' again later", flush=True)
                    return 2
                if text.strip() in ("-1", "-2", ""):
                    rec = {"id": sid, "url": None, "source": "missing"}
                else:
                    kv = parse_kv(text, "~|~")
                    url = urllib.parse.unquote(kv.get("10", "") or "")
                    rec = {"id": sid, "url": url if url.startswith("http") else None,
                           "source": "info" if url.startswith("http") else "missing",
                           "name": kv.get("2", ""), "artist": kv.get("4", ""), "mb": kv.get("5", "")}
            out.write(json.dumps(rec) + "\n")
            out.flush()
            if n % 25 == 0:
                print(f"  {n}/{len(todo)} resolved ({client.n_requests} server requests)", flush=True)
    res = _read_jsonl(out_path)
    print("sources:", dict(Counter(r["source"] for r in res.values())), "| server requests:", client.n_requests)
    return 0


def cmd_fetch(args) -> int:
    import requests

    from gdmaker.music import supplement
    urls = _read_jsonl(PILOT / "urls.jsonl")
    FEATURES.mkdir(parents=True, exist_ok=True)
    AUDIO_TMP.mkdir(parents=True, exist_ok=True)
    log_path = PILOT / "fetch.jsonl"
    done = _read_jsonl(log_path)
    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (research; audio feature extraction)"
    todo = [s["id"] for s in _songs() if s["id"] in urls and s["id"] not in done]
    print(f"{len(done)} done, {len(todo)} to fetch", flush=True)
    total_bytes = 0
    with open(log_path, "a", encoding="utf-8") as log:
        for n, sid in enumerate(todo, 1):
            rec = {"id": sid, "status": "missing"}
            url = urls[sid].get("url")
            tmp = AUDIO_TMP / f"{sid}{Path(url.split('?')[0]).suffix[:5] if url else '.bin'}"
            try:
                if url:
                    time.sleep(DOWNLOAD_DELAY)
                    with session.get(url, stream=True, timeout=60) as r:
                        if r.status_code != 200:
                            rec["status"] = f"http-{r.status_code}"
                        else:
                            size = 0
                            with open(tmp, "wb") as f:
                                for chunk in r.iter_content(1 << 16):
                                    size += len(chunk)
                                    if size > MAX_BYTES:
                                        break
                                    f.write(chunk)
                            if size > MAX_BYTES:
                                rec["status"] = "too-large"
                            else:
                                total_bytes += size
                                sup, duration = supplement.standalone(tmp)
                                feat = {"id": sid, "duration": round(duration, 3),
                                        "tempo_bpm": round(60.0 / float(np.median(np.diff(sup.beats))), 2)
                                        if len(sup.beats) > 1 else None,
                                        "downbeat_phase": sup.downbeat_phase,
                                        "beats": [round(float(b), 3) for b in sup.beats],
                                        "onset_times": [round(float(t), 3) for t in sup.onset_times],
                                        "onset_strength": [round(float(v), 3) for v in sup.onset_strength],
                                        "onset_low": [round(float(v), 3) for v in sup.onset_low],
                                        "source": urls[sid]["source"], "bytes": size}
                                with gzip.open(FEATURES / f"{sid}.json.gz", "wt", encoding="utf-8") as f:
                                    json.dump(feat, f)
                                rec.update(status="ok", bytes=size, duration=feat["duration"])
            except Exception as e:  # noqa: BLE001 — one bad file must not stop the pilot
                rec["status"] = f"error: {type(e).__name__}: {str(e)[:120]}"
            finally:
                if tmp.exists():
                    tmp.unlink()                      # the audio never outlives its feature extraction
            log.write(json.dumps(rec) + "\n")
            log.flush()
            if n % 20 == 0:
                print(f"  {n}/{len(todo)}  ({total_bytes / 1e6:.0f} MB downloaded so far)", flush=True)
    res = _read_jsonl(log_path)
    left = list(AUDIO_TMP.glob("*"))
    print("status:", dict(Counter(r["status"].split(":")[0] for r in res.values())),
          f"| audio files left on disk: {len(left)}")
    return 0


def _alignment(markers: np.ndarray, feat: dict, rng: np.random.Generator) -> dict:
    on = np.asarray(feat["onset_times"])
    beats = np.asarray(feat["beats"])

    def hit(m, tol=0.05):
        if not len(on) or not len(m):
            return 0.0
        i = np.clip(np.searchsorted(on, m), 1, len(on) - 1)
        d = np.minimum(np.abs(on[i - 1] - m), np.abs(on[i] - m))
        return float((d <= tol).mean())

    m = markers[(markers > beats[0]) & (markers < beats[-1])] if len(beats) > 8 else markers[:0]
    if len(m) < 10:
        return {"n": int(len(m))}
    base = float(np.mean([hit(m + s) for s in rng.uniform(0.25, 2.0, 30) * rng.choice([-1, 1], 30)]))
    lags = np.arange(-0.30, 0.3001, 0.01)
    by_lag = [hit(m + lag) for lag in lags]
    # phase of each marker inside its beat (0..1), then how concentrated the phases are (in half-beat units,
    # so on-beats and off-beats both count as "on the grid")
    idx = np.clip(np.searchsorted(beats, m) - 1, 0, len(beats) - 2)
    phase = (m - beats[idx]) / (beats[idx + 1] - beats[idx])
    r = float(np.abs(np.exp(2j * np.pi * 2 * phase).mean()))
    return {"n": int(len(m)), "hit": round(hit(m), 3), "baseline": round(base, 3),
            "hit_contact": round(hit(m - CONTACT_S), 3),
            "best_lag_ms": round(float(np.median(lags[np.isclose(by_lag, max(by_lag))])) * 1000),   # middle of ties
            "best_hit": round(max(by_lag), 3),
            "grid_concentration": round(r, 3)}


def cmd_align(args) -> int:
    from gdmaker.ir import taxonomy
    wanted = {lid: s["id"] for s in _songs() for lid in s["levels"]}
    have = {int(p.name.split(".")[0]) for p in FEATURES.glob("*.json.gz")}
    rng = np.random.default_rng(0)
    rows = []
    feats: dict[int, dict] = {}
    for rec in iter_levels(args.dataset):
        if args.all_levels:
            sid = rec["custom_song_id"] if usable(rec, 0.20) and rec["custom_song_id"] in have else None
        else:
            sid = wanted.get(rec["level_id"])
        if sid is None or sid not in have:
            continue
        if sid not in feats:
            feats[sid] = json.loads(gzip.open(FEATURES / f"{sid}.json.gz", "rt", encoding="utf-8").read())
        feat = feats[sid]
        cats = np.array([taxonomy.category(int(o[3])) for o in rec["objects"]])
        t = np.array([o[0] for o in rec["objects"]])
        a = _alignment(np.unique(np.round(t[np.isin(cats, ("orb", "pad"))], 3)), feat, rng)
        a.update(level_id=rec["level_id"], song_id=sid, band=rec["band"], moved_share=rec["flags"]["moved_share"],
                 subset=rec.get("subset"), static=rec["flags"]["static_gameplay"], game_version=rec.get("game_version"),
                 level_s=rec["duration_s"], song_s=feat["duration"], song_offset=rec["song_offset"])
        rows.append(a)
    ok = [r for r in rows if "hit" in r]
    lift = np.array([r["hit"] - r["baseline"] for r in ok])
    lift_c = np.array([r["hit_contact"] - r["baseline"] for r in ok])

    def group(name: str, sel: list[bool]) -> dict:
        s = np.array(sel, dtype=bool)
        if not s.any():
            return {"group": name, "levels": 0}
        return {"group": name, "levels": int(s.sum()), "median_lift": round(float(np.median(lift[s])), 3),
                "median_lift_contact": round(float(np.median(lift_c[s])), 3),
                "share_lift_contact_over_0.10": round(float((lift_c[s] > 0.10).mean()), 3)}

    groups = [group(f"subset {k}", [str(r["subset"]) == k for r in ok]) for k in sorted({str(r["subset"]) for r in ok})]
    groups += [group("static gameplay", [bool(r["static"]) for r in ok]),
               group("not static", [not r["static"] for r in ok])]
    summary = {
        "dataset": args.dataset, "all_levels": bool(args.all_levels),
        "levels_with_features": len(rows), "levels_with_10+_orbs_pads": len(ok),
        "median_hit": round(float(np.median([r["hit"] for r in ok])), 3) if ok else None,
        "median_baseline": round(float(np.median([r["baseline"] for r in ok])), 3) if ok else None,
        "median_lift": round(float(np.median(lift)), 3) if ok else None,
        "share_lift_over_0.10": round(float((lift > 0.10).mean()), 3) if ok else None,
        "go_for_more_songs": bool(ok and float(np.median(lift)) >= 0.10 and float((lift > 0.10).mean()) >= 0.5),
        "post_hoc_contact_ms": round(CONTACT_S * 1000),
        "median_lift_contact": round(float(np.median(lift_c)), 3) if ok else None,
        "share_lift_contact_over_0.10": round(float((lift_c > 0.10).mean()), 3) if ok else None,
        "groups": groups,
        "share_best_lag_within_30ms": round(float(np.mean([abs(r["best_lag_ms"]) <= 30 for r in ok])), 3) if ok else None,
        "median_grid_concentration": round(float(np.median([r["grid_concentration"] for r in ok])), 3) if ok else None,
        "share_level_longer_than_song": round(float(np.mean([r["level_s"] > r["song_s"] + 2 for r in rows])), 3) if rows else None,
    }
    out_name = f"alignment_{args.dataset}_all.json" if args.all_levels else "alignment.json"
    (PILOT / out_name).write_text(json.dumps({"summary": summary, "levels": rows}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["select", "urls", "fetch", "align"])
    ap.add_argument("--dataset", default="v0")
    ap.add_argument("--max-songs", type=int, default=300,
                    help="300 = the approved pilot; up to 1000 only after a GO from 'align' (developer, 2026-11-25)")
    ap.add_argument("--all-levels", action="store_true",
                    help="align: every usable level of --dataset whose song already has features (no downloads)")
    args = ap.parse_args()
    global MAX_SONGS
    if not 1 <= args.max_songs <= 1000:
        raise SystemExit("--max-songs must be between 1 and 1000 (the developer's approved ceiling)")
    MAX_SONGS = args.max_songs
    return {"select": cmd_select, "urls": cmd_urls, "fetch": cmd_fetch, "align": cmd_align}[args.step](args)


if __name__ == "__main__":
    sys.exit(main())
