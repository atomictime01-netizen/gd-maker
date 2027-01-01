"""Unit tests for the standalone librosa music-timeline fallback (no sonora checkout needed)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from gdmaker.music import standalone_timeline_from_samples
from gdmaker.music.runner import sonora_available
from gdmaker.music.supplement import Supplement
from gdmaker.plan import make_plan

ROOT = Path(__file__).resolve().parents[1]


def test_sonora_available_false_for_missing_dir(tmp_path: Path) -> None:
    assert not sonora_available(audio=None, sonora=tmp_path / "does_not_exist")


def test_standalone_timeline_and_plan_from_samples() -> None:
    sr = 22050
    dur = 48.0
    n = int(sr * dur)
    t = np.arange(n, dtype=np.float32) / sr
    # Quiet intro (0-16 s), loud chorus (16-32 s), quieter outro (32-48 s)
    amp = np.where((t >= 16.0) & (t < 32.0), 0.4, 0.05).astype(np.float32)
    y = amp * np.sin(2.0 * np.pi * 220.0 * t).astype(np.float32)

    beats = np.arange(0.5, dur - 0.25, 0.5)  # 120 BPM
    sup = Supplement(
        onset_times=beats.copy(),
        onset_strength=np.ones_like(beats),
        onset_low=np.where(np.arange(len(beats)) % 4 == 0, 1.0, 0.2),
        beats=beats,
        beat_offset_ms=0.0,
        downbeat_phase=0,
    )

    tl = standalone_timeline_from_samples(y, sr, sup, audio_label="synthetic.wav")
    assert abs(tl.duration - dur) < 0.05
    assert abs(tl.tempo_bpm - 120.0) < 0.5
    assert len(tl.sections) >= 2
    assert tl.sections[0].start == 0.0
    assert abs(tl.sections[-1].end - dur) < 0.1
    assert np.all((tl.loud_v >= 0.0) & (tl.loud_v <= 1.0))
    assert tl.source["schema"] == "gdmaker.standalone/1"
    assert tl.source["engine"] == "librosa"
    # Drop detected near the 16 s loudness jump
    assert any(abs(d - 16.0) <= 2.5 for d in tl.drops), f"expected drop near 16 s, got {tl.drops}"

    # Verify clipped timeline and planner compatibility
    clipped = tl.clipped(24.0)
    assert clipped.duration == 24.0
    cfg = json.loads((ROOT / "configs" / "generate_design_d1.json").read_text(encoding="utf-8"))
    plan = make_plan(clipped, cfg)
    assert len(plan) >= 1
    assert plan[0].t0 == 0.0
    assert plan[-1].t1 <= 24.01
