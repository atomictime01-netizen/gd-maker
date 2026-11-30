"""The language-model side of the decoration designer, as two small commands (no network here).

    messages <result.json>          print the chat messages (JSON) to send to a model: the song's measurements
                                    and moods (no audio, title, artist or file name) and the task
    check <answer.txt>              read a model's answer; print the checked design, or why it was refused

The caller (sonora's backend, for the web tab) sends the messages to its own model and hands the answer to
``generate_level.py --design-brief``. Kept apart so that gd-maker itself never talks to an outside service.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker.decorate import design  # noqa: E402


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] not in ("messages", "check"):
        print(__doc__)
        return 2
    text = Path(sys.argv[2]).read_text(encoding="utf-8")
    if sys.argv[1] == "messages":
        print(json.dumps(design.messages(json.loads(text))))
        return 0
    try:
        print(json.dumps(design.to_json(design.from_brief(text)), indent=1))
        return 0
    except ValueError as e:
        print(f"refused: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
