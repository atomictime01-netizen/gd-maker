"""The user's options (web tab) and how they become generator config."""
import json
from pathlib import Path

import pytest

from gdmaker import options

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "configs" / "generate_copy_c1.json").read_text(encoding="utf-8"))


def test_defaults_are_filled_in_and_unknown_things_refused():
    assert options.clean(None) == options.DEFAULTS
    assert options.clean({"modes": ["ship", "ship", "wave"]})["modes"] == ["ship", "wave"]
    for bad in ({"difficulty": "impossible"}, {"modes": ["swing"]}, {"decoration": "glitter"}, {"count": 9},
                {"length_s": 45}, {"presses": "frantic"}, {"other_modes": "all"}, {"style": "castle"},
                {"amount": "max"}, {"colour": "red"}):
        with pytest.raises(ValueError):
            options.clean(bad)


def test_options_become_config_without_changing_the_original():
    before = json.dumps(CFG, sort_keys=True)
    cfg = options.apply(CFG, {"difficulty": "easy", "modes": [], "decoration": "ai", "length_s": 60,
                              "presses": "busy", "other_modes": "fewer", "style": "forge", "amount": "rich",
                              "pulses": False})
    assert json.dumps(CFG, sort_keys=True) == before
    assert (cfg["cube"]["copy"]["max_stars"], cfg["cube"]["copy"]["min_window_ms"]) == (3, 120)
    assert cfg["ship"]["copy"]["max_stars"] == 3 and cfg["ship"]["copy"]["modes"] == []
    assert cfg["cube"]["copy"]["full_copy"] is False and cfg["decoration"] == "ai"
    assert cfg["max_seconds"] == 60 and cfg["mode_every"] == 3
    lo, hi = CFG["cube"]["accents"]["taps_per_s"]
    assert cfg["cube"]["accents"]["taps_per_s"] == [round(lo * 1.3, 3), round(hi * 1.3, 3)]
    assert cfg["options"]["style"] == "forge" and cfg["options"]["pulses"] is False


def test_copied_decoration_is_the_only_one_that_pastes_source_objects():
    assert options.apply(CFG, {"decoration": "copied"})["cube"]["copy"]["full_copy"] is True
    assert options.apply(CFG, {"decoration": "bare"})["cube"]["copy"]["full_copy"] is False
