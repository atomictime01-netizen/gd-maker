"""Build a separate playtest edition from a design run, retaining its original music."""
import argparse
import json
from pathlib import Path

from gdmaker import sim
from gdmaker.export import SongRef, read_gdlvl, write_gdlvl
from gdmaker.generate.design.refine import refine
from gdmaker.ir.taxonomy import UNITS_PER_SECOND
from gdmaker.manifest import sha256_file
from gdmaker.music import build_timeline
from gdmaker.render import render_level
from gdmaker.sync import measure
from gdmaker.validate import ValidationReport, validate


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--name", required=True)
    ap.add_argument("--flow", action="store_true", help="include beat-aligned assists and elevated exits")
    ap.add_argument("--prior-validation", type=Path, help="avoid tight assists from this design's earlier run")
    args = ap.parse_args()
    src, out = args.source, args.out
    m = json.loads((src / "manifest.json").read_text())
    r = json.loads((src / "report.json").read_text())
    source = src / (src.name.rsplit("_s", 1)[0] + ".gdlvl")
    if not r["playable"] or not r["design"] or r.get("decoration"):
        ap.error("requires an undecorated verified design")
    if out.resolve() == src.resolve():
        ap.error("use a separate output")
    audio, analysis = [Path(i["path"]) for i in m["inputs"]]
    if any(sha256_file(Path(i["path"])) != i["sha256"] for i in m["inputs"]):
        ap.error("music inputs changed")
    tl = build_timeline(analysis, audio).clipped(r["music"]["duration"])
    src_level = read_gdlvl(source)[1]
    ref = ValidationReport(**r["validation"])
    trace = sim.replay(src_level, ref.inputs())
    if trace.dead or trace.end.x < ref.search["goal_x"]:
        ap.error("original replay failed")
    if args.flow:
        from gdmaker.generate.design.flow import arrange, tight_spans
        level, edits = arrange(src_level, r["design"], trace, tl, m["config"]["speed"])
        if args.prior_validation:
            prior = ValidationReport(**json.loads(args.prior_validation.read_text()))
            level, edits = arrange(src_level, r["design"], trace, tl, m["config"]["speed"],
                                   omit=tight_spans(prior, edits))
    else:
        level, edits = refine(src_level, r["design"], trace, tl, UNITS_PER_SECOND[m["config"]["speed"]])
    print(edits, flush=True)
    out.mkdir(parents=True, exist_ok=True)
    rep = validate(level, band=ref.band, expected_route=ref.route, max_frontier=1000, input_period=4)
    if args.flow and tight_spans(rep, edits):
        omit = tight_spans(rep, edits).union(edits["omitted_starts"])
        level, edits = arrange(src_level, r["design"], trace, tl, m["config"]["speed"], omit=omit)
        rep = validate(level, band=ref.band, expected_route=ref.route, max_frontier=1000, input_period=4)
    print(rep.summary(), flush=True)
    (out / "validation.json").write_text(rep.to_json())
    if not rep.playable:
        raise SystemExit(1)
    file = out / (out.name + ".gdlvl")
    write_gdlvl(level, file, name=args.name, song=SongRef(custom_id=r["song"]["custom_song_id"]))
    replay = sim.replay(read_gdlvl(file)[1], rep.inputs())
    if replay.dead or replay.end.x < rep.search["goal_x"] or [v[:3] for v in replay.route()] != rep.route:
        raise RuntimeError("export replay failed")
    sync = measure(level, rep.inputs(), tl, [])
    print(sync.summary(), flush=True)
    render_level(level, out / "preview.png", replay, scale=.25, row_width_px=2000, title=args.name)
    summary = dict(edits=edits, source=sha256_file(source), sha256=sha256_file(file), replay_x=replay.end.x,
                   sync=sync.__dict__, synced=sync.synced)
    if args.flow:
        from gdmaker.generate.design.flow import activations, beat_replay
        saved = read_gdlvl(file)[1]
        summary["activations"] = activations(saved, rep.inputs(), edits["assists"])
        summary["beat_replay"] = beat_replay(saved, rep, edits["assists"], summary["activations"])
    (out / "report.json").write_text(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
