r"""Why does the simulator fail real, rated (so completable) easy levels? (ROADMAP risk R13)

Takes the easy/normal levels whose path search ended in "fail" in a playability-study run, searches again,
replays the best path to the death and reports the killing object and what else is near it: object IDs,
categories and the non-position keys they carry (groups, scale, multi-activate, ...).

Usage:  .venv\Scripts\python.exe -I scripts\m2_sim_failures.py runs\m2_playability_study\<stamp>
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import sim  # noqa: E402
from gdmaker.ir import LevelIR, taxonomy  # noqa: E402


def main() -> int:
    run = Path(sys.argv[1])
    rows = [json.loads(l) for l in open(run / "levels.jsonl", encoding="utf-8")]
    fails = {r["level_id"]: r for r in rows if r.get("band") in ("easy", "normal") and r.get("sim", {}).get("verdict") == "fail"}
    print(len(fails), "failing easy/normal levels")
    shards = sorted((ROOT / "data" / "raw" / "yusp48" / "2026_50k_rated").glob("levels-*.jsonl"))
    killers, near_keys = Counter(), Counter()
    for path in shards:
        for line in open(path, encoding="utf-8"):
            rec = json.loads(line)
            if rec.get("level_id") not in fails:
                continue
            level = LevelIR.from_text(rec["level_string"])
            out = sim.search(level, time_limit=45)
            tr = sim.replay(level, out.inputs, extra_ticks=480)
            if not tr.dead:
                print(f"{rec['level_id']}: no death on replay ({out.verdict})")
                continue
            last = tr.points[-1]
            k = level.objects[tr.death_object] if tr.death_object is not None else None
            kdesc = f"id {k.id} ({taxonomy.category(k.id)}) at ({k.x:.0f},{k.y:.0f}) rot {k.rotation:g} keys {[a for a, _ in k.extra][:8]}" if k else tr.death_cause
            killers[(k.id, taxonomy.category(k.id)) if k else tr.death_cause] += 1
            near = [o for o in level.objects if abs(o.x - tr.death_x) < 90 and taxonomy.category(o.id) not in ("deco", "unknown")]
            for o in near:
                for key, _ in o.extra:
                    if key not in ("155", "20", "61", "21", "22", "24", "25", "41", "42", "43", "44"):
                        near_keys[key] += 1
            print(f"{rec['level_id']} ({rec.get('game_version')}): {out.verdict}, died x={tr.death_x:.0f} mode={last.mode} "
                  f"speed={last.speed} upside={last.upside_down} by {kdesc}; nearby gameplay: "
                  f"{Counter(taxonomy.category(o.id) for o in near).most_common(5)}")
    print("killers:", killers.most_common())
    print("unusual keys near deaths:", near_keys.most_common(15))
    return 0


if __name__ == "__main__":
    sys.exit(main())
