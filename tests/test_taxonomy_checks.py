"""Object taxonomy, allow-list and level invariant checks."""
import hashlib
from pathlib import Path

import pytest

from gdmaker.ir import LevelBuilder, LevelIR, LevelObject, check_level, errors, new_level_settings, taxonomy

ROOT = Path(__file__).resolve().parents[1]


def test_allowlist_loads_and_matches_table():
    allowed = taxonomy.allowlist()          # raises if any entry disagrees with the object table
    assert len(allowed) == 37
    assert all(o.parity == "unverified" or o.parity.startswith("playtest-ok:") for o in allowed.values())
    assert allowed[36].parity.startswith("playtest-ok:")               # yellow orb: M1 v2 playtest


@pytest.mark.parametrize("object_id", [286, 287, 45, 46, 747, 31, 901, 1346])
def test_unsupported_mechanics_are_not_allowed(object_id):
    # dual/solo, mirror, teleport, start position, move and rotate triggers
    assert not taxonomy.is_allowed(object_id)


def test_known_ids_and_lookups():
    assert taxonomy.id_of("ship_portal") == 13
    assert taxonomy.portal_mode(660) == "wave"
    assert taxonomy.portal_speed(202) == "2x"
    assert taxonomy.category(36) == "orb"
    assert taxonomy.category(999999) == "unknown"


def test_vendored_table_matches_clone_if_present():
    clone = ROOT / "external" / "gd-levelgen" / "gdgen" / "data" / "objects_2.2081.json"
    if not clone.exists():
        pytest.skip("external/gd-levelgen not fetched")
    vendored = ROOT / "gdmaker" / "vendor" / "gdlevelgen" / "data" / "objects_2.2081.json"
    assert hashlib.sha256(vendored.read_bytes()).digest() == hashlib.sha256(clone.read_bytes()).digest()


def test_clean_level_has_no_errors():
    level = LevelBuilder().add("spike", 12).add("ship_portal", 20, 1).fill("block", range(22, 30), row=4).build()
    assert errors(check_level(level)) == []


def test_checks_catch_problems():
    level = LevelIR(settings=new_level_settings(start_dual=True), objects=[
        LevelObject(286, 100, 45),                                  # dual portal: not allowed
        LevelObject(1, 200, 15, rotation=45),                       # solid at 45 degrees
        LevelObject(8, 300, 15, extra=(("57", "3"),)),              # spike in a group
        LevelObject(123456, 400, 15),                               # unknown ID
        LevelObject(8, 500, 15), LevelObject(8, 500, 15),           # exact duplicate (warning)
        LevelObject(1, -20, 15),                                    # left of the start (warning)
    ])
    codes = {(i.code, i.severity) for i in check_level(level)}
    assert ("dual-start", "error") in codes
    assert ("not-allowed", "error") in codes
    assert ("bad-rotation", "error") in codes
    assert ("unsupported-key", "error") in codes
    assert ("unknown-id", "error") in codes
    assert ("duplicate", "warning") in codes
    assert ("out-of-area", "warning") in codes
