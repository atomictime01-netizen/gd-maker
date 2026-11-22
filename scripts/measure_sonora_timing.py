"""Measure the timing accuracy of a sonora result.json against known ground truth.

Why: gameplay placement needs beat, accent and drop times to within roughly +-20 ms.
This script compares what sonora exports (beats, sections, events, loudness curve) with
the ground truth written by scripts/make_synthetic_track.py, and, with --onsets, also
tests a candidate supplementary step: librosa onset detection on the same audio.

Usage (the --onsets part needs librosa, e.g. run it with sonora's backend venv):
    python scripts/measure_sonora_timing.py data/audio/synthetic_128.json \
        data/sonora_runs/synthetic_128/deep/result.json [--audio data/audio/synthetic_128.wav --onsets]

It prints a report and writes <result.json dir>/timing_report.json.
The matching is one-to-one and greedy by distance (closest pairs first), within a tolerance.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def match(truth: list[float], det: list[float], tol: float) -> dict:
    """One-to-one greedy matching of detected times to true times within +-tol seconds."""
    t = np.asarray(truth, dtype=float)
    d = np.asarray(det, dtype=float)
    pairs = []
    if t.size and d.size:
        dist = np.abs(t[:, None] - d[None, :])
        for i, j in zip(*np.nonzero(dist <= tol)):
            pairs.append((dist[i, j], i, j))
    pairs.sort()
    used_t, used_d, errs = set(), set(), []
    for _, i, j in pairs:
        if i in used_t or j in used_d:
            continue
        used_t.add(i)
        used_d.add(j)
        errs.append(d[j] - t[i])
    e = np.asarray(errs)
    n_m = len(errs)
    prec = n_m / d.size if d.size else 0.0
    rec = n_m / t.size if t.size else 0.0
    return {
        "tol_ms": round(tol * 1000, 1),
        "n_truth": int(t.size), "n_detected": int(d.size), "matched": n_m,
        "missed": int(t.size - n_m), "extra": int(d.size - n_m),
        "precision": round(prec, 3), "recall": round(rec, 3),
        "f1": round(2 * prec * rec / (prec + rec), 3) if prec + rec else 0.0,
        "mean_signed_ms": round(float(e.mean()) * 1000, 1) if n_m else None,
        "mean_abs_ms": round(float(np.abs(e).mean()) * 1000, 1) if n_m else None,
        "max_abs_ms": round(float(np.abs(e).max()) * 1000, 1) if n_m else None,
        "share_within_20ms": round(float((np.abs(e) <= 0.020).mean()), 3) if n_m else None,
    }


def grid_fit(beats: list[float]) -> tuple[float, float]:
    """Least-squares constant-tempo grid through detected beats: t = t0 + k * period.

    Beat indices k are counted interval by interval (each gap rounded to whole periods), so a
    slightly wrong starting period does not make k drift over a long track.
    """
    b = np.asarray(beats, dtype=float)
    period = float(np.median(np.diff(b)))
    steps = np.maximum(1, np.round(np.diff(b) / period))
    k = np.concatenate([[0.0], np.cumsum(steps)])
    A = np.vstack([np.ones_like(k), k]).T
    t0, per = np.linalg.lstsq(A, b, rcond=None)[0]
    return float(t0), float(per)


def loudness_steps(curve: dict, truth_times: list[float]) -> list[dict]:
    """For each true step time, find the steepest short-term loudness rise near it.

    values[i] is the loudness of audio [i*hop, i*hop + window] (sonora loudness.py:162-169).
    A step up at time T first enters the window when the window END reaches T, and in dB the
    curve rises fastest right then. So we take the steepest 1 s rise (values[i] - values[i-lag])
    within +-4 s of T and time it by the window end at the START of that rise:
    t_est = (i - lag) * hop + window.
    """
    v = np.asarray(curve["values"], dtype=float)
    hop, win = curve["hop_s"], curve["window_s"]
    end_t = np.arange(v.size) * hop + win
    lag = int(round(1.0 / hop))
    rise = np.full(v.size, -np.inf)
    rise[lag:] = v[lag:] - v[:-lag]
    out = []
    for T in truth_times:
        sel = np.nonzero(np.abs(end_t - lag * hop - T) <= 4.0)[0]
        if not sel.size:
            continue
        i = int(sel[np.argmax(rise[sel])])
        t_est = float(end_t[i] - lag * hop)
        pre = float(np.median(v[max(0, i - 3 * lag - lag):max(1, i - lag)]))
        post = float(np.median(v[min(v.size - 1, i + int(win / hop)):min(v.size, i + int(win / hop) + 2 * lag)]))
        out.append({"truth_s": T, "steepest_rise_at_s": round(t_est, 2), "error_s": round(t_est - T, 2),
                    "rise_1s_lu": round(float(rise[i]), 2), "level_before_lufs": round(pre, 1),
                    "level_after_lufs": round(post, 1)})
    return out


def _logmel_flux(y: np.ndarray, sr: int, hop: int, fmax_hz: float | None = None) -> np.ndarray:
    """Log-mel spectral-flux onset envelope, the same recipe as sonora features.py:103-142."""
    import librosa

    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop)) ** 2
    mel = librosa.filters.mel(sr=sr, n_fft=2048, n_mels=128, fmin=20.0, fmax=sr / 2) @ S
    mel_db = librosa.power_to_db(mel, ref=1.0, top_db=None)
    if fmax_hz is not None:
        mel_db = mel_db[librosa.mel_frequencies(n_mels=128, fmin=20.0, fmax=sr / 2) < fmax_hz]
    # hop_length and n_fft must be passed so librosa's frame-alignment padding is right.
    return librosa.onset.onset_strength(S=mel_db, sr=sr, hop_length=hop, n_fft=2048)


def onset_tests(audio: Path, truth: dict, sonora_beats: list[float]) -> dict:
    """Candidate supplementary step: librosa onset detection on the same audio.

    hop 512 with no backtracking reproduces the onset list sonora computes internally but does
    not export (features.py:250, timeline.py:107).
    """
    import librosa

    sr = 22050
    y, _ = librosa.load(str(audio), sr=sr, mono=True)
    kinds = ("kick", "hihat", "clap", "stab")
    all_onsets = sorted(set(round(t, 6) for k in kinds for t in truth["onsets"][k]))
    results = {}
    fine = None
    for hop in (512, 256, 128):
        env = _logmel_flux(y, sr, hop)
        for backtrack in (False, True):
            on = list(librosa.onset.onset_detect(onset_envelope=env, sr=sr, hop_length=hop, units="time",
                                                 backtrack=backtrack))
            if hop == 128 and not backtrack:
                fine = on
            m20 = match(all_onsets, on, 0.020)
            m50 = match(all_onsets, on, 0.050)
            results[f"hop{hop}_{round(hop / sr * 1000, 1)}ms{'_backtrack' if backtrack else ''}"] = {
                "within_20ms": {k: m20[k] for k in ("n_detected", "matched", "missed", "extra", "precision", "recall",
                                                    "mean_signed_ms", "max_abs_ms")},
                "within_50ms": {k: m50[k] for k in ("matched", "precision", "recall", "mean_signed_ms", "mean_abs_ms",
                                                    "max_abs_ms", "share_within_20ms")},
                "recall_20ms_by_instrument": {k: match(truth["onsets"][k], on, 0.020)["recall"] for k in kinds},
            }
    out = {"sr": sr, "n_true_onsets": len(all_onsets), "configs": results}

    # Beat refinement: snap each sonora beat to the nearest fine (hop 128) onset within +-50 ms.
    if fine and sonora_beats:
        f = np.asarray(fine)
        refined = []
        for b in sonora_beats:
            j = int(np.argmin(np.abs(f - b)))
            refined.append(float(f[j]) if abs(f[j] - b) <= 0.050 else b)
        out["sonora_beats_snapped_to_hop128_onsets"] = match(truth["beats"], refined, 0.070)

    # Downbeat phase, sonora's own recipe (features.py:276-277): which beat phase (0-3) has the
    # strongest low-frequency (< 200 Hz) onset? Not exported in result.json; recomputed here.
    if sonora_beats:
        hop = 512
        low = _logmel_flux(y, sr, hop, fmax_hz=200.0)
        bf = np.round(np.asarray(sonora_beats) * sr / hop).astype(int)
        idx = np.clip(np.stack([bf - 1, bf, bf + 1]), 0, low.size - 1)
        at_beats = low[idx].max(axis=0)
        means = [float(at_beats[p::4].mean()) for p in range(4)]
        phase = int(np.argmax(means))
        est_down = list(np.asarray(sonora_beats)[phase::4])
        out["downbeat_phase_sonora_recipe"] = {"phase": phase, "phase_means": [round(m, 3) for m in means],
                                               "vs_truth_downbeats_70ms": match(truth["downbeats"], est_down, 0.070)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("truth", type=Path)
    ap.add_argument("result", type=Path)
    ap.add_argument("--audio", type=Path)
    ap.add_argument("--onsets", action="store_true", help="also test librosa onset detection (needs librosa)")
    args = ap.parse_args()
    truth = json.loads(args.truth.read_text(encoding="utf-8"))
    res = json.loads(args.result.read_text(encoding="utf-8"))

    beats = res.get("beats") or []
    rep: dict = {"result": str(args.result), "mode": res["analysis"]["mode"], "bpm_reported": res["fingerprint"]["bpm"],
                 "bpm_truth": truth["bpm"]}
    rep["beats_70ms"] = match(truth["beats"], beats, 0.070)
    rep["beats_20ms"] = match(truth["beats"], beats, 0.020)
    if len(beats) >= 4:
        t0, per = grid_fit(beats)
        n = int(np.floor((truth["duration_s"] - t0) / per)) + 1
        k0 = int(np.ceil(-t0 / per))
        grid = [t0 + k * per for k in range(k0, n) if 0 <= t0 + k * per < truth["duration_s"]]
        rep["beat_grid_fit"] = {"t0": round(t0, 4), "period_s": round(per, 5), "bpm": round(60 / per, 3),
                                "vs_truth_70ms": match(truth["beats"], grid, 0.070)}
    rep["sections"] = [{"start": s["start"], "end": s["end"], "name": s["name"], "label": s.get("label"),
                        "loudness_lufs": s.get("loudness_lufs")} for s in res.get("sections") or []]
    bounds = [s["start"] for s in res.get("sections") or []][1:]
    rep["section_boundaries_vs_truth"] = [
        {"truth_s": T, "nearest_boundary_s": (min(bounds, key=lambda b: abs(b - T)) if bounds else None),
         "error_s": (round(min(bounds, key=lambda b: abs(b - T)) - T, 2) if bounds else None)}
        for T in (truth["section_change_s"], truth["drop_s"])]
    rep["events"] = [{"time": e["time"], "type": e["type"], "magnitude": e["magnitude"]} for e in res.get("events") or []]
    rep["loudness_steps"] = loudness_steps(res["loudness_curve"], [truth["section_change_s"], truth["drop_s"]])
    if args.onsets and args.audio:
        rep["onset_detection"] = onset_tests(args.audio, truth, beats)
    out = args.result.parent / "timing_report.json"
    out.write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep, indent=2))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
