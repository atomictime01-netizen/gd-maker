"""scripts/s7_benchmarks.py: the parts that need no level file and no simulator."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import s7_benchmarks as B  # noqa: E402


def test_inputs_are_rebuilt_from_the_saved_presses():
    got = B.inputs_of({"ticks": 10, "presses": [[2, 4], [7, 8]]})
    assert got == [False, False, True, True, False, False, False, True, False, False]
    assert B.inputs_of({}) == []


def _trace(ticks, changes):
    point = lambda t: SimpleNamespace(tick=t)
    return SimpleNamespace(points=[point(0), point(ticks)], transitions=[point(t) for t in changes])


def test_taps_are_counted_in_the_loud_and_the_quiet_third():
    # 30 s of song: quiet for 10 s, middle for 10 s, loud for 10 s; four taps in the loud part, one in the quiet
    values = [-30.0] * 100 + [-20.0] * 100 + [-10.0] * 100
    taps = [{"t_window": [t - 0.05, t + 0.05], "window_ms": w} for t, w in
            ((2.0, 100), (21.0, 60), (23.0, 200), (25.0, 80), (27.0, 90))]
    rep = {"sync": {"required_taps": 5, "on_beat": 2, "median_abs_offset_ms": 40.0, "taps": taps},
           "music": {"drops": [20.5]}}
    result = {"loudness_curve": {"hop_s": 0.1, "values": values},
              "sections": [{"start": 0.0}, {"start": 10.0}, {"start": 20.0}]}
    got = B.music_part(rep, {}, _trace(30 * 240, [int(10.4 * 240), int(24.0 * 240)]), result)
    assert got["on_beat_share"] == 0.4
    assert got["raw_path_tap_windows"] == {"tightest_ms": 60.0, "median_ms": 90.0, "share_under_70_ms": 0.2}
    assert got["loudness"]["required_taps_per_s_in_the_loudest_third"] == 0.4
    assert got["loudness"]["required_taps_per_s_in_the_quietest_third"] == 0.1
    # boundaries at 10 s and 20 s; state changes at 10.4 s and 24 s
    assert got["sections"]["boundaries_with_a_change_within_1_s"] == 1
    assert got["drops"] == [{"t": 20.5, "nearest_change_s": 3.5}]


def test_a_level_without_a_sync_measurement_gives_empty_numbers():
    got = B.music_part({}, {}, _trace(240, []), None)
    assert got["required_taps"] is None and got["raw_path_tap_windows"]["tightest_ms"] is None
