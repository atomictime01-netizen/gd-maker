"""The gameplay level intermediate representation (IR).

A ``LevelIR`` is what every stage of gd-maker passes around: the generator writes it, the validator
simulates it, the renderer draws it and the exporter turns it into a file the game can import.

    LevelIR
      settings      LevelSettings: start mode, speed, mini, gravity, song offset, physics-fix flags
      objects       [LevelObject]: id, x, y, rotation, flips (+ any other keys, kept verbatim)
      header_extra  other level-header pairs (colours, editor flags), kept verbatim and in order

Coordinates are GD level units: one grid block is 30 units, x grows to the right, y = 0 is the top of the
ground, and an object's (x, y) is its centre. A block in grid column c, row r sits at
(15 + 30c, 15 + 30r). [VERIFIED 2026-11-22 gd-levelgen sim/level.py + the six simulator fixtures]

Round trip guarantee (tested in tests/test_ir.py):
- ``LevelIR.from_text(ir.to_text()) == ir`` exactly;
- for any level text t, ``to_text(from_text(t))`` holds the same objects in the same order with
  numerically equal values. It may differ in number spelling ("15.0" -> "15"), drop default-valued
  flip/rotation keys ("4,0"), and move the settings keys to the end of the header.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from gdmaker.ir import codec
from gdmaker.ir.codec import Pairs
from gdmaker.ir.taxonomy import GAME_MODES, HEADER_TO_SPEED, REPO_ROOT, SPEED_TO_HEADER

# Object keys with a typed field in LevelObject. [VERIFIED gd-levelgen sim/level.py:15 KEY_ID .. KEY_ROT]
KEY_ID, KEY_X, KEY_Y, KEY_FLIP_X, KEY_FLIP_Y, KEY_ROTATION = "1", "2", "3", "4", "5", "6"
_TYPED_OBJECT_KEYS = {KEY_ID, KEY_X, KEY_Y, KEY_FLIP_X, KEY_FLIP_Y, KEY_ROTATION}

# Header keys with a typed field in LevelSettings. [VERIFIED gd-levelgen sim/level.py:230-259 (kA2, kA3, kA4,
# kA8, kA11, kA32, kA39) and gdgen/music.py (kA13 song offset); see docs/research/gd-levelgen.md §4.4]
SETTINGS_KEYS = ("kA2", "kA4", "kA3", "kA11", "kA8", "kA13", "kA32", "kA39")

DEFAULT_HEADER_FILE = REPO_ROOT / "configs" / "level_header_2.2091.json"


@dataclass(frozen=True)
class LevelSettings:
    """Level-wide start state. Defaults are what an *absent* header key means to the game/simulator.

    New levels should start from :func:`new_level_settings`, which matches a fresh 2.209x editor level.
    """
    start_mode: str = "cube"            # kA2, one of GAME_MODES
    start_speed: str = "1x"             # kA4, one of "0.5x", "1x", "2x", "3x", "4x"
    start_mini: bool = False            # kA3
    start_upside_down: bool = False     # kA11 (gravity flipped at the start)
    start_dual: bool = False            # kA8 (not simulated; must stay False in generated levels)
    song_offset: float = 0.0            # kA13, seconds into the song where the level starts
    fix_gravity_bug: bool = False       # kA32 (on in new 2.2 levels)
    fix_radius_collision: bool = False  # kA39 (on in new 2.2 levels)

    def __post_init__(self) -> None:
        if self.start_mode not in GAME_MODES:
            raise ValueError(f"unknown start mode {self.start_mode!r}; expected one of {GAME_MODES}")
        if self.start_speed not in SPEED_TO_HEADER:
            raise ValueError(f"unknown start speed {self.start_speed!r}; expected one of {tuple(SPEED_TO_HEADER)}")

    def to_pairs(self) -> Pairs:
        b = lambda v: "1" if v else "0"  # noqa: E731
        return (
            ("kA2", str(GAME_MODES.index(self.start_mode))),
            ("kA4", str(SPEED_TO_HEADER[self.start_speed])),
            ("kA3", b(self.start_mini)),
            ("kA11", b(self.start_upside_down)),
            ("kA8", b(self.start_dual)),
            ("kA13", codec.format_number(self.song_offset)),
            ("kA32", b(self.fix_gravity_bug)),
            ("kA39", b(self.fix_radius_collision)),
        )

    @classmethod
    def from_pairs(cls, pairs: Pairs) -> "LevelSettings":
        h = {k: v for k, v in pairs}

        def as_int(key: str) -> int:
            return int(codec.parse_number(h.get(key, "0")))

        mode = as_int("kA2")
        speed = as_int("kA4")
        return cls(
            start_mode=GAME_MODES[mode] if 0 <= mode < len(GAME_MODES) else "cube",
            start_speed=HEADER_TO_SPEED.get(speed, "1x"),
            start_mini=as_int("kA3") == 1,
            start_upside_down=as_int("kA11") == 1,
            start_dual=as_int("kA8") == 1,
            song_offset=codec.parse_number(h.get("kA13", "0")),
            fix_gravity_bug=as_int("kA32") == 1,
            fix_radius_collision=as_int("kA39") == 1,
        )


@dataclass(frozen=True)
class LevelObject:
    """One placed object. ``extra`` keeps every other key of the object verbatim, in order."""
    id: int
    x: float
    y: float
    rotation: float = 0.0     # degrees, clockwise (key 6)
    flip_x: bool = False      # key 4
    flip_y: bool = False      # key 5
    extra: Pairs = ()

    def to_pairs(self) -> Pairs:
        pairs: list[tuple[str, str]] = [
            (KEY_ID, str(self.id)),
            (KEY_X, codec.format_number(self.x)),
            (KEY_Y, codec.format_number(self.y)),
        ]
        if self.flip_x:
            pairs.append((KEY_FLIP_X, "1"))
        if self.flip_y:
            pairs.append((KEY_FLIP_Y, "1"))
        if self.rotation != 0.0:
            pairs.append((KEY_ROTATION, codec.format_number(self.rotation)))
        return tuple(pairs) + self.extra

    @classmethod
    def from_pairs(cls, pairs: Pairs) -> "LevelObject":
        d = dict(pairs)
        return cls(
            id=int(codec.parse_number(d.get(KEY_ID, "0"))),
            x=codec.parse_number(d.get(KEY_X, "0")),
            y=codec.parse_number(d.get(KEY_Y, "0")),
            rotation=codec.parse_number(d.get(KEY_ROTATION, "0")),
            flip_x=d.get(KEY_FLIP_X) == "1",
            flip_y=d.get(KEY_FLIP_Y) == "1",
            extra=tuple((k, v) for k, v in pairs if k not in _TYPED_OBJECT_KEYS),
        )

    def extra_dict(self) -> dict[str, str]:
        return dict(self.extra)


@dataclass
class LevelIR:
    settings: LevelSettings = field(default_factory=LevelSettings)
    objects: list[LevelObject] = field(default_factory=list)
    header_extra: Pairs = ()

    # ---- text form -------------------------------------------------------------------------------------

    def header_pairs(self) -> Pairs:
        """Full header: the verbatim extra pairs (settings keys removed) followed by the settings."""
        rest = tuple(p for p in self.header_extra if p[0] not in SETTINGS_KEYS)
        return rest + self.settings.to_pairs()

    def to_text(self) -> str:
        """Raw level string ``header;obj;obj;...;``."""
        return codec.join_level(self.header_pairs(), [o.to_pairs() for o in self.objects])

    def to_level_string(self) -> str:
        """Compressed level string (``urlsafe_base64(gzip(text))``), the form stored in save/export files."""
        return codec.encode(self.to_text())

    @classmethod
    def from_text(cls, text: str) -> "LevelIR":
        """Raw or compressed level string -> LevelIR."""
        header, objects = codec.split_level(codec.decode(text))
        return cls(
            settings=LevelSettings.from_pairs(header),
            objects=[LevelObject.from_pairs(o) for o in objects],
            header_extra=tuple(p for p in header if p[0] not in SETTINGS_KEYS),
        )

    # ---- convenience -----------------------------------------------------------------------------------

    def sim_input(self) -> tuple[dict[str, str], list[dict[str, str]]]:
        """(header dict, object dicts) in the form gd-levelgen's ``build_level`` expects."""
        header, objects = codec.split_level(self.to_text())
        return dict(header), [dict(o) for o in objects]

    def sorted_by_x(self) -> "LevelIR":
        return replace(self, objects=sorted(self.objects, key=lambda o: (o.x, o.y, o.id)))

    @property
    def length_x(self) -> float:
        """x of the right-most object (0 for an empty level)."""
        return max((o.x for o in self.objects), default=0.0)


def default_header_extra(path: Path = DEFAULT_HEADER_FILE) -> Pairs:
    """Header pairs of a new, empty 2.209x editor level (see the config's ``source``), minus the settings keys."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "gdmaker.header/1":
        raise ValueError(f"{path}: unknown header schema {data.get('schema')!r}")
    return tuple((k, v) for k, v in data["pairs"] if k not in SETTINGS_KEYS)


def new_level_settings(**overrides) -> LevelSettings:
    """Settings of a fresh 2.209x editor level (kA32 and kA39 on, as in the reference export), with overrides."""
    base = LevelSettings(fix_gravity_bug=True, fix_radius_collision=True)
    return replace(base, **overrides)
