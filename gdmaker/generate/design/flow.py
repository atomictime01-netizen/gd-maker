"""Song-driven variation on a checked cube/ship design. Every edit is provisional until validation."""
from dataclasses import replace

from gdmaker.generate.design.refine import refine
from gdmaker.generate.templates import GRID, TEMPLATES, calibrate, obj
from gdmaker.ir.taxonomy import UNITS_PER_SECOND


def activations(level, inputs, assists):
    """Measure actual trigger ticks. Solving a route can bypass a placed orb or pad."""
    from gdmaker import sim
    from gdmaker.ir.taxonomy import category
    collide, _, _, _ = sim._gdgen()
    built = sim._build(level)
    engine = collide.Simulator(built)
    player = engine.initial_state()
    fired = {}
    for tick, hold in enumerate(inputs, 1):
        player = engine.step(player, hold)
        for index in player.activated:
            if index not in fired and index < len(built.objects):
                fired[index] = tick
    records = []
    for cue in assists:
        kind = "orb" if cue["kind"] == "orb_up" else "pad"
        tick = next((t for i, t in fired.items() if category(built.objects[i].id) == kind
                     and abs(built.objects[i].x - cue["x"]) < .1), None)
        records.append(dict(kind=kind, beat=cue["beat"], tick=tick,
                            offset_ms=None if tick is None else round((tick / 240 - cue["beat"]) * 1000, 1)))
    return records


def beat_replay(level, report, assists, fired):
    """Test a separate performance with orb presses on target beats. Never alter the validator's path.

    For each orb the press that used it is moved onto the beat. If that alone fails, the jump before it is tried
    as a tap at other moments as well: the orb sits one row up, and a jump that peaks at the orb carries the player
    over it on the beat (Werq Flow, 2026-12-18: the search jumped 208 ms before the beat; 108-192 ms works).
    A change is kept only if the whole level is still survived on the planned route and the orb fires within
    50 ms of its beat. ``changes[i]["lead_in"]`` says where the jump went, in ticks from the beat."""
    from gdmaker import sim
    inputs = report.inputs()
    route = [tuple(p) for p in report.route]

    def works(trial, cue_index, target):
        trace = sim.replay(level, trial)
        if trace.dead or trace.end.x < report.search["goal_x"] or [p[:3] for p in trace.route()] != route:
            return False
        tick = activations(level, trial, assists)[cue_index]["tick"]
        return tick is not None and abs(tick - target) <= 12

    changes, orbs = [], 0
    for cue_index, event in enumerate(fired):
        if event["kind"] != "orb" or event["tick"] is None:
            continue
        orbs += 1
        target = round(event["beat"] * 240)
        press = next(((a, b) for a, b in report.presses if a == event["tick"] - 1 and abs(target - a) <= 48), None)
        if press is None or target < 1 or target + press[1] - press[0] >= len(inputs):
            continue
        start, end = press
        duration = end - start
        lead = next(((a, b) for a, b in reversed(report.presses) if b <= start and start - a <= 150), None)
        trials = [(None, None)] + ([(lead, js) for js in range(target - 60, target - 18, 4)] if lead else [])
        for moved, js in trials:
            trial = inputs.copy()
            trial[start:end] = [False] * duration
            if moved:
                trial[moved[0]:moved[1]] = [False] * (moved[1] - moved[0])
                trial[js:js + 4] = [True] * 4
            if any(trial[i] for i in range(target - 1, target + duration + 1)):
                continue
            trial[target:target + duration] = [True] * duration
            if works(trial, cue_index, target):
                inputs = trial
                changes.append(dict(start=start, target=target, duration=duration,
                                    lead_in=None if not moved else dict(start=moved[0], end=moved[1],
                                                                        new_start_from_beat=js - target)))
                break
    if not changes:
        return None
    trace = sim.replay(level, inputs)
    if trace.dead or trace.end.x < report.search["goal_x"] or [p[:3] for p in trace.route()] != route:
        return None
    events = activations(level, inputs, assists)
    if any(q["tick"] is None for q in events):
        return None
    return dict(changes=changes, orbs=orbs, activations=events, finish_x=trace.end.x)


def cues(design, tl, speed):
    """Alternate assisted and manual jumps on beats with space to land and reset."""
    velocity = UNITS_PER_SECOND[speed]
    last = -100.
    count = 0
    for section in design.values():
        for phrase in section["phrases"]:
            if phrase.get("rows") != [0, 0] or phrase.get("pattern") not in ("blocks", "spikes", "chandeliers"):
                continue
            a, b = phrase["cols"]
            start, end = a * GRID, b * GRID
            preferred = "pad_over" if count % 2 == 0 else "orb_up"
            if speed not in TEMPLATES[preferred].speeds:
                continue
            cal = calibrate(preferred, speed)
            if not cal.ok:
                continue
            dx = cal.press_dx if cal.press_dx is not None else cal.event_dx
            choices = []
            for beat in tl.beats:
                t = float(beat)
                x = t * velocity - dx
                if t - last < max(8, 20 * tl.beat_period) or t < section["t0"] + 2 or t > section["t1"] - 2:
                    continue
                if start + 2 * GRID <= x <= end - (TEMPLATES[preferred].length_blocks + 1) * GRID:
                    strength = tl.accent(t) + .5 * tl.accent_low(t)
                    choices.append((strength, -t, x))
            if choices:
                _, neg, x = max(choices)
                last = -neg
                count += 1
                yield dict(kind=preferred, beat=last, x=x, span=[start, end])


def exit_ledges(objects, design, velocity):
    """Alternate a low landing with an elevated handoff where the next cube phrase leaves room."""
    exits = []
    flights = [k for k, s in design.items() if s.get("mode") == "ship"]
    for k in flights[1::2]:
        x = design[k]["t1"] * velocity
        if any(x + 1.5 * GRID < o.x < x + 6 * GRID for o in objects):
            continue
        gate = next((o for o in objects if o.id == 12 and abs(o.x - x) < .01), None)
        if gate is None:
            continue
        objects.remove(gate)
        objects[:] = [o for o in objects if not (o.id == 1 and x - .01 <= o.x <= x + GRID + .01
                                                and abs(o.y - 105) < .01)]
        objects.append(obj("cube_portal", x, 2))
        objects.extend(obj("block", x + i * GRID, 0) for i in range(-1, 3))
        exits.append(x)
    return exits


def tight_spans(report, edits):
    """Return the phrase starts that contain failed tap windows."""
    import re
    xs = [float(x) for v in report.violations for x in re.findall(r"tap-window at x=([0-9.]+)", v)]
    return {a for a, b in (cue["span"] for cue in edits["assists"]) if any(a <= x < b for x in xs)}


def arrange(level, design, trace, tl, speed, *, ledges=True, omit=()):
    velocity = UNITS_PER_SECOND[speed]
    candidate, log = refine(level, design, trace, tl, velocity)
    objects = list(candidate.objects)
    log["assists"] = []
    for cue in cues(design, tl, speed):
        a, b = cue["span"]
        if a in omit or any(o.id not in (1, 8) for o in objects if a <= o.x < b):
            continue
        objects = [o for o in objects if not a <= o.x < b]
        objects.extend(TEMPLATES[cue["kind"]].place(cue["x"]))
        log["steps"] = [c for c in log["steps"] if not a <= (c + .5) * GRID < b]
        log["assists"].append(cue)
    log["raised_exits"] = exit_ledges(objects, design, velocity) if ledges else []
    log["omitted_starts"] = sorted(omit)
    return replace(candidate, objects=sorted(objects, key=lambda o: (o.x, o.y))), log
