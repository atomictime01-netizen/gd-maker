"""The motif vocabulary: one required press between two places where the player stands.

A motif is described relative to its **anchor** (x = 0): the floor the player runs on (row ``r``) ends at the anchor,
``gap`` blocks of spike bed follow, and the next floor (row ``r + dh``) starts at ``30 * gap``. ``top_spikes``
puts spikes on a floor that does not end (the anchor is the left edge of the first spike).

    gap  dh  top   shape                                         press
    0    0   n     n spikes standing on the floor                jump over them
    g    0   0     pit of g blocks between two floors            jump across
    0    +d  0     wall of the next terrace, d rows up           jump up onto it
    g    +d  0     pit, then a terrace d rows up                 jump across and up (tighter window)
    g    -d  0     pit, then a terrace d rows down               jump across and down

Only objects the game has confirmed are used (allow-list ``playtest-ok``: block 1, spike 8, yellow and pink pads).
Pads (slice 1) need no press: the player is launched across a pit, and the launch is put on a drop's first
downbeat. Stairs are chains of ``u1`` measured for the song's hit times (``chain.py``), not motifs of their own. Whether a motif is used at all, and where its window is, is decided
by calibration (``calibrate.py``), never assumed from these shapes.
"""
from __future__ import annotations

from dataclasses import dataclass

from gdmaker.generate.templates import GRID


@dataclass(frozen=True)
class Motif:
    name: str
    gap: int = 0          # blocks of spike bed after the anchor
    dh: int = 0           # row change from the entry floor to the exit floor
    top: int = 0          # spikes standing on the floor (only with gap 0 and dh 0)
    orb: tuple[float, int] | None = None   # yellow orb at (blocks from the anchor, rows above the entry floor)
    pad: float | None = None               # yellow pad on the entry floor, its centre this many blocks from the anchor
    pad_name: str = "yellow_pad"

    @property
    def presses(self) -> int:
        """Required presses: none for a pad (it launches the player), two for a jump to an orb, one otherwise."""
        return 0 if self.pad is not None else (2 if self.orb is not None else 1)

    def __post_init__(self):
        if self.top and (self.gap or self.dh):
            raise ValueError(f"{self.name}: top spikes only on a floor that does not end")
        if not self.top and not self.gap and self.dh <= 0:
            raise ValueError(f"{self.name}: needs a gap, a step up or spikes")
        if self.gap == 1:
            raise ValueError(f"{self.name}: a gap of one block is a slot, not a pit (terrain.MIN_GAP)")
        if self.pad is not None and (self.orb is not None or self.top or not self.gap):
            raise ValueError(f"{self.name}: a pad launches across a pit, alone")

    @property
    def ends_floor(self) -> bool:
        """True when the entry floor stops at the anchor (a new floor starts at ``exit_dx``)."""
        return not self.top

    @property
    def exit_dx(self) -> float:
        """Where the exit floor starts, from the anchor (for top spikes: where the spikes end)."""
        return GRID * (self.top if self.top else self.gap)

    def fits_row(self, row: int, max_row: int) -> bool:
        out = row + self.dh
        if not 0 <= out <= max_row:
            return False
        if self.gap and self.dh == 0 and row == 0:
            return False          # a pit at ground level is a spike bed: use the top-spike motifs for that
        if row == 0 and self.gap >= 3:
            return False          # three spikes in a row on the player's own floor: the grid triple (bar T7)
        return True


# Slice 0 vocabulary. Names: s = spikes, p = pit, u = up, d = down; the digits are sizes.
# Calibration at 1x (2026-12-15) rejects some cases on its own: a 2-block pit with a 1-row drop, and a 2- or 3-block
# pit with a 2-row drop, are crossed by falling, with no press, except where the exit floor is the ground (then the
# spike bed is at the landing height). They stay in the list; calibration decides per case.
VOCABULARY: tuple[Motif, ...] = (
    Motif("s1", top=1),
    Motif("s2", top=2),
    Motif("p2", gap=2),
    Motif("p3", gap=3),
    Motif("p4", gap=4),
    Motif("u1", dh=1),
    Motif("u2", dh=2),
    Motif("p2u1", gap=2, dh=1),
    Motif("p3u1", gap=3, dh=1),
    Motif("p2d1", gap=2, dh=-1),
    Motif("p3d1", gap=3, dh=-1),
    Motif("p4d1", gap=4, dh=-1),
    Motif("p3d2", gap=3, dh=-2),
    Motif("p4d2", gap=4, dh=-2),
    # slice 1b (2026-12-15): calibrated at 1x before use (TRAJECTORY_PLAN §12); used only where a config weights them
    Motif("p2u2", gap=2, dh=2),
    Motif("p3u2", gap=3, dh=2),
    Motif("p4u1", gap=4, dh=1),
    Motif("p5d1", gap=5, dh=-1),
    Motif("p5d2", gap=5, dh=-2),
)

# Slice 1: pads on the last block of a floor, launching across a pit and up (no press). Calibration keeps only the
# ones a plain jump cannot do without the pad (a validator path jumped over an optional pad in Werq s1, 2026-12-15);
# the launch is 40.6 units before the anchor at 1x.
# Orbs on their own are not motifs: a single press that clears an orb motif turned out to be a plain jump from the
# floor that never touches the orb (its window equals the jump's), so the orb would be an object without a purpose.
PADS: tuple[Motif, ...] = tuple(
    Motif(f"y{g}u{dh}", gap=g, dh=dh, pad=-0.5) for g in (2, 3, 4, 5) for dh in (1, 2, 3, 4)
)

BY_NAME = {m.name: m for m in VOCABULARY + PADS}
