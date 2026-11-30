r"""Write the training file of the section model from the section dataset (M5 redesign, step 3).

Reads the finished parts of data\sections\<name>\ and writes data\sections\<name>\kaggle\section_tokens.json:
the vocabulary and the training and validation sequences as integers (gdmaker.generate.section_tokens). The
file holds no level IDs, names or creators. It is still derived from other players' levels: upload it only as
a PRIVATE Kaggle dataset, licence "unknown", and only with the developer's OK (CLAUDE.md).

Usage:  .venv\Scripts\python.exe -I scripts\export_section_tokens.py --name s1 [--mode cube] [--max-levels 2000]
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def levels_of(folder: Path):
    for part in sorted(folder.glob("part-*.jsonl.gz")):
        with gzip.open(part, "rt", encoding="utf-8") as f:
            for line in f:
                yield json.loads(line)


def main() -> int:
    from gdmaker.generate import section_tokens as T
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="s1")
    ap.add_argument("--mode", default="cube")
    ap.add_argument("--max-words", type=int, default=1024)
    ap.add_argument("--min-count", type=int, default=3)
    ap.add_argument("--max-levels", type=int, default=None)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    folder = ROOT / "data" / "sections" / args.name
    data = T.training_file(levels_of(folder), args.mode, args.max_words, args.min_count, args.seed, args.max_levels)
    data["info"]["parts"] = len(list(folder.glob("part-*.jsonl.gz")))
    out = folder / "kaggle"
    out.mkdir(exist_ok=True)
    (out / "section_tokens.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(json.dumps(dict(data["info"], vocab=len(data["vocab"])), indent=1))
    print("->", out / "section_tokens.json", f"{(out / 'section_tokens.json').stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
