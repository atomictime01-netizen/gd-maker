"""Compare same-song design runs without reducing enjoyment to a single score."""
import argparse
import json
from pathlib import Path
from statistics import mean


def summarize(report):
    stretches = list(report["design"].values())
    cubes = [v for v in stretches if v.get("mode") != "ship"]
    ships = [v for v in stretches if v.get("mode") == "ship"]
    choices = [v["selection"] for v in cubes if v.get("selection", {}).get("score") is not None]
    phrases = [p for v in cubes for p in v["phrases"]]
    windows = [p["min_window_ms"] for p in phrases if p.get("min_window_ms") is not None]
    seconds = sum(v["t1"] - v["t0"] for v in cubes)
    flight = sum(v["t1"] - v["t0"] for v in ships)
    sync = report.get("sync") or {}
    return {
        "simulator": report["validation"]["verdict"],
        "passed_band": report["playable"],
        "synced": report["synced"],
        "on_beat": sync.get("on_beat"),
        "required": sync.get("required_taps"),
        "median_offset_ms": sync.get("median_abs_offset_ms"),
        "cube_phrases": len(phrases),
        "cube_patterns": len({p["pattern"] for p in phrases}),
        "cube_min_phrase_window_ms": min(windows, default=None),
        "cube_rows": sorted({row for v in cubes for row in v["rows_used"]}),
        "motif_returns": sum(v["returns"] for v in choices) if choices else None,
        "immediate_repeats": sum(v["immediate_repeats"] for v in choices) if choices else None,
        "mean_stretch_pace_error": round(mean(v["mean_pace_error"] for v in choices), 3) if choices else None,
        "cube_blocks_per_second": (round(sum(v["blocks"] for v in choices) / seconds, 2)
                                   if seconds and len(choices) == len(cubes) else None),
        "ship_hazards_per_second": (round(sum(v["hazards"] for v in ships) / flight, 2)
                                    if flight and all("hazards" in v for v in ships) else None),
        "ship_patterns": sorted({p["kind"] for v in ships for p in v["phrases"]}),
        "stretch_repairs": sum(len(v["repairs"]) for v in stretches),
        "whole_level_repairs": len(report.get("trajectory_whole_level_repairs") or []),
    }


def compare(folders):
    key = None
    results = {}
    for folder in folders:
        report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        current = (manifest["inputs"], report["music"]["duration"], report["seed"], report["validation"]["band"])
        if key is not None and key != current:
            raise ValueError("use matching input files, duration, seed and difficulty")
        key = current
        results[folder.name] = summarize(report)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    print(json.dumps(compare(parser.parse_args().folders), indent=2))
