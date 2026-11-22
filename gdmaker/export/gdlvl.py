"""Write and read ``.gdlvl`` files: the native level export/import format added in GD 2.209.

Format [VERIFIED 2026-11-22 by decoding a 2.209x in-game export, see docs/research/game-version-and-export.md
§4.1; REPORTED gdlvl.js / gmdkit / gdlvl_gmd_converter]:

    file  = urlsafe_base64( gzip( plist XML ) )
    plist = <plist version="1.0" gjver="2.0"><dict> ...GJGameLevel keys... </dict></plist>
    k4    = urlsafe_base64( gzip( raw level string ) )

The developer imports the file in-game with *Create → My Levels → Import*. Nothing here touches the game's
save files (docs/RESEARCH.md D-003).

Keys we write ("full" variant, mirroring the reference export; meanings from GDDocs level.md [REPORTED]):
    kCEK 4 (GJGameLevel)   k2 name   k4 level string   k101 twenty zeros   k13 editable (true)
    k21 2 (local level)    k80 editor time (s)          k50 51 (binary version of 2.209x)
    k48 object count       kI1/kI2/kI3 editor camera x, y, zoom   kI5 editor tab   kI6 editor tab pages
    k45 custom song ID, or k8 official song index (only when not the default song)
We leave out k156 (unknown meaning; contains a timestamp in the reference export).

The "minimal" variant writes only kCEK, k2, k4, k13, k21, k50, k48 (+ song). It exists so a failed import
can be narrowed down: if "full" fails and "minimal" works (or the other way round), we learn which keys matter.

ASSUMPTION: the game accepts a file written by an outside tool. First in-game test: ROADMAP M1.
"""
from __future__ import annotations

import base64
import gzip
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from gdmaker.ir.model import LevelIR

BINARY_VERSION_2_209 = 51   # [VERIFIED decode of a 2.209x export: k50 = 51; REPORTED gd-levelgen gd_save.py comment]
_GZIP_OS_BYTE = 0x0A        # what the game's own exports carry (zlib on Windows); cosmetic


@dataclass(frozen=True)
class SongRef:
    """Which song the level plays. Default: official song 0 (the game's default when no key is set)."""
    custom_id: int | None = None      # k45: Newgrounds ID, or music-library ID (>= 10,000,000)
    official_index: int = 0           # k8: official (main-level) song index


def _gzip(data: bytes) -> bytes:
    out = bytearray(gzip.compress(data, compresslevel=9, mtime=0))
    out[9] = _GZIP_OS_BYTE
    return bytes(out)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii")


def _unb64(text: str | bytes) -> bytes:
    raw = text.strip().encode("ascii") if isinstance(text, str) else text.strip()
    return base64.urlsafe_b64decode(raw + b"=" * (-len(raw) % 4))


def _kv(key: str, tag: str, value: str | None = None) -> str:
    if tag == "t":
        return f"<k>{key}</k><t />"
    return f"<k>{key}</k><{tag}>{value}</{tag}>"


def build_plist(level: LevelIR, name: str, song: SongRef = SongRef(), variant: str = "full") -> str:
    """The plist XML of a .gdlvl (before compression)."""
    if variant not in ("full", "minimal"):
        raise ValueError(f"unknown variant {variant!r}")
    k4 = _b64(_gzip(level.to_text().encode("utf-8")))
    parts = [
        _kv("kCEK", "i", "4"),
        _kv("k2", "s", escape(name)),
        _kv("k4", "s", k4),
    ]
    if variant == "full":
        parts.append(_kv("k101", "s", ",".join(["0"] * 20)))
    parts += [_kv("k13", "t"), _kv("k21", "i", "2")]
    if variant == "full":
        parts.append(_kv("k80", "i", "0"))
    parts += [_kv("k50", "i", str(BINARY_VERSION_2_209)), _kv("k48", "i", str(len(level.objects)))]
    if song.custom_id is not None:
        parts.append(_kv("k45", "i", str(int(song.custom_id))))
    elif song.official_index:
        parts.append(_kv("k8", "i", str(int(song.official_index))))
    if variant == "full":
        x0 = level.objects[0].x if level.objects else 0.0
        parts += [
            _kv("kI1", "r", f"{x0:g}"), _kv("kI2", "r", "150"), _kv("kI3", "r", "1"),
            _kv("kI5", "i", "3"),
            "<k>kI6</k><d>" + "".join(f"<k>{i}</k><s>0</s>" for i in range(14)) + "</d>",
        ]
    return '<?xml version="1.0"?><plist version="1.0" gjver="2.0"><dict>' + "".join(parts) + "</dict></plist>"


def write_gdlvl(level: LevelIR, path: Path | str, name: str, song: SongRef = SongRef(),
                variant: str = "full") -> Path:
    """Write ``level`` as a .gdlvl file. Returns the path written."""
    path = Path(path)
    if path.suffix != ".gdlvl":
        raise ValueError(f"expected a .gdlvl path, got {path}")
    xml = build_plist(level, name, song, variant)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_b64(_gzip(xml.encode("utf-8"))), encoding="ascii")
    return path


# ---- reading (for tests and for inspecting the developer's own exports) ------------------------------------

def _plist_value(el: ET.Element):
    tag = el.tag
    if tag == "s":
        return el.text or ""
    if tag == "i":
        return int(el.text or 0)
    if tag == "r":
        return float(el.text or 0)
    if tag == "t":
        return True
    if tag == "f":
        return False
    if tag == "d":
        return _plist_dict(el)
    raise ValueError(f"unexpected plist element <{tag}>")


def _plist_dict(d: ET.Element) -> dict:
    children = list(d)
    out = {}
    for k, v in zip(children[::2], children[1::2]):
        if k.tag != "k":
            raise ValueError(f"plist dict: expected <k>, got <{k.tag}>")
        out[k.text or ""] = _plist_value(v)
    return out


def read_gdlvl(path: Path | str) -> tuple[dict, LevelIR]:
    """Decode a .gdlvl file -> (top-level plist dict with k4 left encoded, LevelIR from k4)."""
    xml = gzip.decompress(_unb64(Path(path).read_bytes())).decode("utf-8")
    root = ET.fromstring(xml)
    top = root.find("dict")
    if top is None:
        raise ValueError(f"{path}: no <dict> in plist")
    data = _plist_dict(top)
    level = LevelIR.from_text(data.get("k4", ""))
    return data, level
