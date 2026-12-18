"""Translate a SONORA plan into bounded, independent s7 phrase requests."""
import math

import numpy as np

from gdmaker.generate.design.director import transition
from gdmaker.ir.taxonomy import UNITS_PER_SECOND
from gdmaker.learned import contract_v2 as C


def requests(tl, plan, band="easy", speed="1x"):
    velocity = UNITS_PER_SECOND[speed]
    previous = None
    for index, p in enumerate(plan):
        if p.mode not in ("cube", "ship"):
            raise ValueError("s7 v1 supports only cube and ship")
        # Keep ship requests inside the training range of 50 blocks.
        upper = 1500 if p.mode == "ship" else C.STEP * C.T_MAX - 120
        span = min(upper / velocity, max(1., tl.beat_period * 8))
        bounds = np.linspace(p.t0, p.t1, 1 + max(1, math.ceil((p.t1-p.t0) / span)))
        for start, end in zip(bounds, bounds[1:]):
            energy = float(np.mean([tl.intensity(t) for t in np.arange(start, end, .125)]))
            drop = (start == p.t0 and p.drop_at_start) or any(start <= d < end for d in tl.drops)
            tr = transition(previous, energy, drop)
            previous = energy
            steps = C.n_steps((end - start) * velocity)
            yq = 2 if p.mode == "cube" else 6
            gap = tl.beat_period * max(1, p.stride)
            cad = "burst" if gap < .30 else "busy" if gap < .46 else "steady" if gap < 1.30 else "sparse"
            cond = dict(mode=C.MODES.index(p.mode), speed=C.SPEEDS.index(speed), band=C.BANDS.index(band),
                        mini=0, upside=0, int=int(np.clip(round(4 * energy), 0, 4)), cad=C.CADS.index(cad),
                        tr=C.TRS.index(tr), entry=C.entry_class(yq), length=C.length_class(steps))
            yield dict(segment=index, start=float(start), end=float(end), mode=p.mode, transition=tr,
                       steps=steps, yq=yq, cond=cond)


def models(folder):
    from gdmaker.learned import infer_v2 as I
    if not I.check_parity(folder)["ok"]:
        raise ValueError("local inference failed parity")
    _cfg, stage1, stage2, _pins = I.load_models(folder)      # stage 2 knows the loss weight it was trained with
    return stage1, stage2


def propose(folder, tl, plan, seed, speed="1x", n=2, limit=None, band="easy"):
    """Probe one phrase per segment. Only verified nonempty samples can influence composition."""
    from gdmaker.learned.assemble_v2 import generate
    from gdmaker.ir.taxonomy import category
    stage1, stage2 = models(folder)
    rng = np.random.default_rng(seed)
    seen = set()
    for r in requests(tl, plan, band, speed):
        k = r["segment"]
        if k in seen:
            continue
        if limit is not None and len(seen) >= limit:
            break
        seen.add(k)
        batch = generate(stage1, stage2, r["cond"], r["yq"], r["steps"], n=n, rng=rng)
        diagnostics = []
        for c in batch["candidates"]:
            layout = c["layout"]
            hazards = sum(category(int(o[0])) == "hazard" for o in layout["objects"])
            diagnostics.append(dict(passed=bool(c["result"].get("pass")), presses=c["result"].get("presses"),
                                    hazards=hazards, solids=len(layout["rects"]),
                                    vertical_blocks=float(np.ptp(c["path"]["yq"])) / 4))
        best = batch["best"]
        cue = None
        if best is not None:
            d = diagnostics[best]
            if d["presses"] is not None and (d["hazards"] or d["solids"]):
                cue = dict(presses_per_beat=d["presses"] * tl.beat_period / (r["end"] - r["start"]),
                           vertical_blocks=d["vertical_blocks"])
        yield dict(**r, candidates=diagnostics, best=best, cue=cue)
