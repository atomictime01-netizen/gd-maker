"""Refine a previously validated design without changing its song or portal times."""
from collections import defaultdict
from dataclasses import replace

from gdmaker.generate.design import cube
from gdmaker.generate.templates import GRID, obj


def accents(objects, trace, spans, beat_x):
    """Put short spike groups on long flat faces, with space around the reference flight."""
    flights = defaultdict(list)
    for p in trace.points:
        if p.mode == "ship":
            flights[int(p.x // GRID)].append(p.y)
    filled = {(round(o.x, 2), o.y) for o in objects}
    blocks = {(round(o.x, 2), o.y) for o in objects if o.id == 1}
    added = []
    for left, right in spans:
        last = -1000
        for x, y in sorted(blocks):
            if not left + 10 * GRID <= x <= right - 8 * GRID or x - last < 4 * GRID:
                continue
            if not all((round(x + d * GRID, 2), y) in blocks for d in (-1, 1)):
                continue
            col = int(x // GRID)
            path = [v for c in range(col - 1, col + 2) for v in flights[c]]
            if not path:
                continue
            side = 1 if y < min(path) else -1
            spike_y = y + side * GRID
            if min((v - spike_y) * side for v in path) < 1.65 * GRID:
                continue
            if any((round(x + d * GRID, 2), spike_y) in filled for d in (-1, 0, 1)):
                continue
            if beat_x and min(abs(x - b) for b in beat_x) > 1.6 * GRID:
                continue
            added.append(obj("spike", x, (spike_y - 15) / GRID, rotation=180 if side < 0 else 0))
            last = x
    return added


def approach(start, row, portal_x, height, spacing):
    """Continue an elevated motif on separated landings, then give the ship a level launch."""
    end = int(portal_x // GRID)
    landing = end - 6
    if landing - start < 9 or abs(height - row) > 1:
        raise ValueError("short or steep portal approach")
    cells = {c: row for c in range(start, start + 2)}
    for i, c in enumerate(range(start + spacing, landing - 2, spacing)):
        for j in range(2 if i % 2 == 0 else 3):
            cells[c + j] = row if i % 2 == 0 else max(row - 1, height - 1)
    cells.update({c: height for c in range(landing, end + 1)})
    out = [obj("block", cube.cx(c), h - 1) for c, h in cells.items()]
    out += [obj("spike", cube.cx(c), 0) for c in range(start, landing) if c not in cells]
    out += [obj("block", cube.cx(end), r) for r in range(height - 1)]
    out += [obj("block", cube.cx(c), height + 2) for c in range(end - 2, end + 2)]
    out.append(obj("ship_portal", portal_x, height))
    return out


def refine(level, design, trace, tl, speed):
    objects = list(level.objects)
    spans, raised, variations = [], [], []
    for k, section in design.items():
        if section.get("mode") != "ship":
            continue
        xp, xe = section["t0"] * speed, section["t1"] * speed
        spans.append((xp, xe))
        prev = design[str(int(k) - 1)]["phrases"]
        if not prev or prev[-1]["pattern"] != "descend":
            continue
        q = prev[-1]
        start, row = q["cols"][0], q["rows"][0]
        if row < 2 or int(xp // GRID) - start < 15:
            continue
        height = min(4, row + (len(raised) % 2 == 0))
        if abs(height - row) > 1:
            continue
        spacing = max(4, min(5, round(tl.beat_period * speed / GRID)))
        objects = [o for o in objects if not (start * GRID <= o.x < xp + 2 * GRID)]
        objects.extend(approach(start, row, xp, height, spacing))
        raised.append(dict(x=xp, row=height, section=k))
    # Change the second of recurring ground spike groups into a low step or a short deck.
    for section in design.values():
        previous = None
        for q in section["phrases"]:
            if q.get("pattern") != "spikes" or q["rows"] != [0, 0]:
                continue
            c = q["cols"][0] + q["params"]["lead"]
            if previous is not None and c - previous < 34:
                x = cube.cx(c)
                group = q["params"]["groups"][0]
                width = max(group, 1 + len(variations) % 2)
                if (not any(o.id != 8 or o.y != 15 for o in objects if x <= o.x < x + width * GRID)
                        and q["cols"][1] - c >= width + 2):
                    objects = [o for o in objects if not x <= o.x < x + group * GRID]
                    objects.extend(obj("block", cube.cx(c + j), 0) for j in range(width))
                    variations.append(c)
                    previous = None
                    continue
            previous = c
    extra = accents(objects, trace, spans, [float(b) * speed for b in tl.beats])
    objects.extend(extra)
    return replace(level, objects=sorted(objects, key=lambda o: (o.x, o.y))), {
        "raised": raised, "steps": variations, "ship_spikes": len(extra),
        "spikes_per_flight": [sum(a < o.x < b for o in extra) for a, b in spans]}
