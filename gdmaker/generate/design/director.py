"""Musical intentions and diagnostics for original design phrases."""
from __future__ import annotations

from collections import Counter
from statistics import mean


def transition(previous, current, drop):
    if drop:
        return "drop"
    if previous is None:
        return "steady"
    delta = current - previous
    return "build" if delta >= .12 else "break" if delta <= -.12 else "steady"


def describe(phrases, energy, beat_len, callback=None, cue=None):
    """Compare phrase rhythm to local energy. Only score phrases that passed their individual checks."""
    if not phrases or any(not p.check or not p.check.ok for p in phrases):
        return {"score": None}
    names = [p.pattern for p in phrases]
    active = [n for n in names if n not in ("run", "drop", "descend")]
    counts = Counter(active)
    repeats = sum(a == b for a, b in zip(names, names[1:]))
    returns = sum(n in names[:i-1] and n != names[i-1] and n in counts
                  for i, n in enumerate(names) if i >= 2)
    errors, columns, blocks, spikes = [], set(), 0, 0
    for p in phrases:
        beats = max(1, (p.c1 - p.c0) / beat_len)
        target = .1 + .65 * energy((p.c0 + p.c1) / 2)
        errors.append(abs(len(p.check.presses_x) / beats - target))
        columns.update(c for c, r in p.cells)
        blocks += sum(v == "block" for v in p.cells.values())
        spikes += sum(v != "block" for v in p.cells.values())
    width = max(1, phrases[-1].c1 - phrases[0].c0)
    recall = bool(callback and callback in active)
    # Experimental preferences. Keep components visible for playtest review.
    score = (-mean(errors) + .12 * min(2, returns) + .15 * recall
             - .3 * repeats / len(names) - .12 * max(0, blocks / width - .8))
    if cue:
        first = phrases[0]
        pace = len(first.check.presses_x) / max(1, (first.c1 - first.c0) / beat_len)
        score -= .18 * abs(pace - min(1., cue["presses_per_beat"]))
        score -= .03 * abs(first.row_out - min(5., cue["vertical_blocks"]))
    return dict(score=round(score, 5), mean_pace_error=round(mean(errors), 4), returns=returns,
                immediate_repeats=repeats, callback=callback, recalled=recall,
                motif=counts.most_common(1)[0][0] if counts else None,
                empty_column_share=round(1 - len(columns) / width, 4), blocks=blocks, hazards=spikes)
