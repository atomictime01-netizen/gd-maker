"""The validator: one call that decides whether a level is playable, and explains why or why not.

    report = validate(level_ir, band="easy", expected_route=None)
    report.playable       # True only if every check below passes
    report.verdict        # simulator: "pass" / "fail" / "unknown"
    report.summary()      # one readable line

What it runs (docs/ARCHITECTURE.md; decisions D-005, D-010 in docs/RESEARCH.md):
1. **IR checks** (gdmaker.ir.check_level): only allow-listed objects, no dual, no unsupported keys.
2. **Path search** (gdmaker.sim.search): does any input sequence survive to the end?
3. **Replay** of the best path: the route taken (mode/gravity/speed changes) and, if it died, where and on
   which object. With ``expected_route`` the route must match it (the search may find shortcuts).
4. **Band limits** (gdmaker.boundaries): structure (spike runs, speeds, modes, mode changes, flying-mode
   gaps) and timing (every required tap tolerates enough timing error).
5. **Metrics** (gdmaker.metrics.summary) for the report.

Determinism: the search is bounded by ticks and its state cap, so its result is reproducible. ``time_limit`` is
only a safety stop. It is wall-clock time, so a busy PC can hit it; then the verdict is "unknown" (with
"timed out" in the reasons), never "fail". Keep it generous. [VERIFIED 2026-11-22: at 120 s the M1 level's
verdict flipped from pass to unknown while another job loaded all cores]

"Playable" = verdict pass + no IR errors + route as planned (if given) + no band violations. Physics is the
2.2081 simulator, provisional for the pinned 2.2091 except for objects marked playtest-ok in the allow-list.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from gdmaker import boundaries, metrics, sim
from gdmaker.ir import check_level, taxonomy
from gdmaker.ir.model import LevelIR
from gdmaker.playability import press_intervals

# Player hitbox height per mode at normal size: 20 for wave, 27 for spider, 30 otherwise.
# [VERIFIED gd-levelgen sim/physics.py:31 BOUNDS_HEIGHT]
PLAYER_HEIGHT = {"wave": 20.0, "spider": 27.0}


@dataclass
class Death:
    x: float
    tick: int
    cause: str                    # "object", "squished", "out-of-bounds"
    object_index: int | None
    object_id: int | None
    object_name: str | None

    def __str__(self) -> str:
        what = self.object_name or (f"object {self.object_id}" if self.object_id else self.cause)
        return f"died at x={self.x:.0f} (col {(self.x - 15) / 30:.1f}) on {what}"


@dataclass
class ValidationReport:
    band: str
    verdict: str
    playable: bool
    reasons: list[str] = field(default_factory=list)       # why not playable (empty when playable)
    search: dict = field(default_factory=dict)
    death: Death | None = None
    route: list[tuple[str, bool, str]] = field(default_factory=list)
    route_ok: bool | None = None
    presses: list[tuple[int, int]] = field(default_factory=list)   # (start tick, end tick), 240 ticks/s
    ticks: int = 0                                                   # length of the best input sequence
    issues: list[str] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    def inputs(self) -> list[bool]:
        """The best input sequence (one hold flag per 1/240 s tick), rebuilt from ``presses``."""
        out = [False] * self.ticks
        for a, b in self.presses:
            out[a:b] = [True] * (b - a)
        return out

    def summary(self) -> str:
        head = "PLAYABLE" if self.playable else "NOT PLAYABLE"
        tail = f" — {'; '.join(self.reasons)}" if self.reasons else ""
        slow = " [python engine]" if self.search.get("engine") == "python" else ""
        return f"{head} ({self.band}): simulator {self.verdict}{slow}{tail}"

    def to_json(self) -> str:
        d = asdict(self)
        return json.dumps(d, indent=2, default=str)


def validate(level: LevelIR, band: str = "easy", expected_route: list[tuple[str, bool, str]] | None = None,
             time_limit: float = 900.0, max_frontier: int = 4000, check_timing: bool = True,
             extra_ids: frozenset[int] = frozenset(), extra_keys: frozenset[str] = frozenset(),
             input_period: int = 1) -> ValidationReport:
    """``extra_ids`` / ``extra_keys``: accepted on top of the allow-list (see gdmaker.ir.checks.check_level).
    ``input_period``: the search may change the input only every N ticks (gdmaker.sim.search). A path found
    that way is a real path; "fail" from a narrowed search means "unknown" (see validate_quick)."""
    reasons: list[str] = []
    issues = check_level(level, extra_ids=frozenset(extra_ids), extra_keys=frozenset(extra_keys))
    issue_errors = [i for i in issues if i.severity == "error"]
    if issue_errors:
        reasons.append(f"{len(issue_errors)} IR error(s), first: {issue_errors[0]}")

    limits = boundaries.load(band)
    out = sim.search(level, max_frontier=max_frontier, time_limit=time_limit, input_period=input_period)
    trace = sim.replay(level, out.inputs, extra_ticks=0 if out.passed else 480)
    # Hazard runs are judged along the path when there is one (a spike bed under a platform is not a run to jump).
    violations = (boundaries.check_structure(level, limits, trace if out.passed else None)
                  + boundaries.check_flying(level, limits))
    death = None
    if trace.dead:
        idx = trace.death_object
        oid = level.objects[idx].id if idx is not None and 0 <= idx < len(level.objects) else None
        name = taxonomy.allowlist()[oid].name if oid in taxonomy.allowlist() else None
        death = Death(x=trace.death_x or 0.0, tick=len(trace.points), cause=trace.death_cause or "unknown",
                      object_index=idx, object_id=oid, object_name=name)
    route = [(m, u, s) for m, u, s, _ in trace.route()]
    route_ok = None if expected_route is None else route == list(map(tuple, expected_route))

    verdict = out.verdict
    if verdict == "unknown":
        # A flying section with a column whose largest open gap is smaller than the player can't be passed at
        # all. That proves "fail" even when the search was cut off. (Mini size isn't allowed in generated levels.)
        for g in metrics.flying_gaps(level):
            if g.tightest < PLAYER_HEIGHT.get(g.mode, 30.0):
                verdict = "fail"
                reasons.append(f"{g.mode} section is blocked at x={g.at_x:.0f} (col {(g.at_x - 15) / 30:.1f}): "
                               f"largest opening {g.tightest:.0f} units, player needs "
                               f"{PLAYER_HEIGHT.get(g.mode, 30.0):.0f}")
                break
    if verdict == "fail" and out.verdict == "fail":
        reasons.append(f"no input sequence survives ({death or 'died'})")
    elif verdict == "unknown":
        reasons.append(f"search inconclusive (got to x={out.max_x:.0f} of {out.goal_x:.0f}; "
                       f"{'timed out' if out.timed_out else 'pruned'})")
    if route_ok is False:
        reasons.append("the path skips or changes the planned route")
    if verdict == "pass" and check_timing:
        violations += boundaries.check_timing(level, out.inputs, limits)
    if violations:
        reasons.append(f"{len(violations)} {band}-band violation(s), first: {violations[0]}")

    playable = verdict == "pass" and not issue_errors and route_ok is not False and not violations
    return ValidationReport(
        band=band, verdict=verdict, playable=playable, reasons=reasons,
        search={"engine": out.engine, "seconds": round(out.seconds, 1), "max_x": round(out.max_x, 1),
                "goal_x": round(out.goal_x, 1), "frontier_peak": out.frontier_peak,
                "max_frontier": out.max_frontier, "unsupported": out.unsupported},
        death=death, route=route, route_ok=route_ok, presses=press_intervals(out.inputs), ticks=len(out.inputs),
        issues=[str(i) for i in issues], violations=[str(v) for v in violations],
        metrics=metrics.summary(level),
    )


def validate_quick(level: LevelIR, **kw) -> ValidationReport:
    """validate(), trying a narrow search first: 1,000 states, input free to change every 4 ticks (60 times a
    second). Flying parts are where the full search spends its time (the frontier stays at its cap); the narrow
    search passed 20 of 20 real ship sections in about 3 s each where the full one passed none in 10 s
    [VERIFIED 2026-11-30]. If the narrow search does not pass, the full search decides as before."""
    rep = validate(level, max_frontier=1000, input_period=4, **kw)
    return rep if rep.verdict == "pass" else validate(level, **kw)
