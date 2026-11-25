r"""Change the custom song ID (k45) of an exported .gdlvl without regenerating the level.

Each song you install with scripts\install_song.py needs its own ID, so two generated levels can't share one.
Usage:  .venv\Scripts\python.exe scripts\relink_song.py <level.gdlvl> --id 1600002
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker.export import SongRef, read_gdlvl, write_gdlvl  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("gdlvl", type=Path)
    ap.add_argument("--id", type=int, required=True)
    args = ap.parse_args()
    data, level = read_gdlvl(args.gdlvl)
    write_gdlvl(level, args.gdlvl, name=data.get("k2", "gdmaker level"), song=SongRef(custom_id=args.id))
    print(f"{args.gdlvl.name}: custom song ID {data.get('k45')} -> {args.id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
