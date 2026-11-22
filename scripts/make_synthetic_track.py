"""Render a short synthetic dance track with known ground truth, for testing music analysis.

Why: to measure how accurately sonora (or any onset/beat/section detector) finds beats,
section changes and drops, we need audio whose true event times are known exactly.
Real songs have no such labels. This script synthesises one, deterministically.

What it renders (defaults: 128 BPM, 4/4, 44.1 kHz mono, 16-bit, 40.0 s):

    0.00 - 0.50 s   silence (lead-in, so the first kick is not at the file edge)
    bars 0-3        INTRO  (0.5-8.0 s):  quiet kick on every beat, quiet off-beat hats, soft pad
    bars 4-11       GROOVE (8.0-23.0 s): louder kick + hats, bass note on every downbeat,
                                         chord progression (section change at 8.0 s)
       bars 10-11   riser (19.25-23.0 s): rising filtered-noise build inside the groove
    bars 12-20      DROP   (23.0-40.0 s): loudest; kick, hats, claps on beats 2 and 4,
                                         sub-bass, 3-3-2 syncopated saw-chord stabs

Every percussive event starts exactly on its grid time (sample-accurate), so the onset
ground truth is the grid time itself. The JSON written next to the WAV lists beats,
downbeats, every onset by instrument, section boundaries and the drop time.

Usage (any Python 3.12 with numpy; no other dependency):
    python scripts/make_synthetic_track.py
    python scripts/make_synthetic_track.py --out-dir data/audio --name synthetic_128

Outputs (data/ is git-ignored; see CLAUDE.md):
    data/audio/synthetic_128.wav
    data/audio/synthetic_128.json
"""

from __future__ import annotations

import argparse
import json
import wave
from pathlib import Path

import numpy as np

SR = 44100
BPM = 128.0
BEAT = 60.0 / BPM            # 0.46875 s
BAR = 4 * BEAT               # 1.875 s
FIRST_BEAT = 0.5             # s
N_BARS = 21                  # 84 beats; last beat at 39.40625 s
DURATION = 40.0              # s
SEED = 128

# Section layout in bars (start bar inclusive, end bar exclusive).
INTRO = (0, 4)
GROOVE = (4, 12)
RISER = (10, 12)
DROP = (12, N_BARS)

# A minor progression, one chord per bar in the groove and drop (root MIDI note, triad intervals).
PROGRESSION = [(57, (0, 3, 7)), (53, (0, 4, 7)), (48, (0, 4, 7)), (55, (0, 4, 7))]  # Am F C G

ROOT = Path(__file__).resolve().parent.parent


def midi_hz(n: float) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def t_beat(i: int) -> float:
    return FIRST_BEAT + i * BEAT


def t_bar(b: int) -> float:
    return FIRST_BEAT + b * BAR


def bar_of(t: float) -> int:
    return int(np.floor((t - FIRST_BEAT) / BAR + 1e-9))


def in_bars(t: float, span: tuple[int, int]) -> bool:
    return span[0] <= bar_of(t) < span[1]


# ---------------------------------------------------------------------------
# Instruments. Each returns a mono float array that starts at its onset sample.
# ---------------------------------------------------------------------------

def kick(dur: float = 0.35) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    f = 50 + 110 * np.exp(-t / 0.03)               # pitch sweep 160 Hz -> 50 Hz
    phase = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(phase) * np.exp(-t / 0.12)
    click = np.exp(-t / 0.002) * 0.6               # 2 ms transient so the attack is sharp
    return (body + click).astype(np.float64)


def hat(rng: np.random.Generator, dur: float = 0.06) -> np.ndarray:
    n = int(dur * SR)
    noise = rng.standard_normal(n)
    hp = np.diff(noise, prepend=0.0)               # first difference = crude high-pass
    return hp * np.exp(-np.arange(n) / SR / 0.015) * 0.5


def clap(rng: np.random.Generator, dur: float = 0.2) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    noise = rng.standard_normal(n)
    bp = np.convolve(np.diff(noise, prepend=0.0), np.ones(4) / 4, mode="same")  # rough band-pass
    env = np.exp(-t / 0.06)
    for k in (0.0, 0.010, 0.020):                  # three micro-bursts, the first at t=0
        env += 0.8 * np.exp(-np.clip(t - k, 0, None) / 0.004) * (t >= k)
    return bp * env * 0.6


def tone(freqs: list[float], dur: float, attack: float, release: float, kind: str = "sine") -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for f in freqs:
        if kind == "saw":
            # Band-limited saw from the first harmonics.
            for h in range(1, 12):
                if f * h > SR / 2.5:
                    break
                out += np.sin(2 * np.pi * f * h * t) / h
        else:
            out += np.sin(2 * np.pi * f * t)
    env = np.minimum(1.0, t / max(attack, 1e-4)) * np.minimum(1.0, (dur - t) / max(release, 1e-4))
    return out / max(1, len(freqs)) * np.clip(env, 0, 1)


def riser(rng: np.random.Generator, dur: float) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    noise = rng.standard_normal(n + 64)
    # Gradually less smoothing = brighter as it rises; amplitude ramps up quadratically.
    out = np.zeros(n)
    block = SR // 20
    for s in range(0, n, block):
        frac = s / n
        k = max(1, int(24 * (1 - frac)) + 1)
        seg = np.convolve(noise[s:s + block + k], np.ones(k) / k, mode="valid")[: min(block, n - s)]
        out[s:s + seg.size] = seg
    return out * (t / dur) ** 2 * 0.5


# ---------------------------------------------------------------------------

def render(seed: int = SEED) -> tuple[np.ndarray, dict]:
    rng = np.random.default_rng(seed)
    y = np.zeros(int(DURATION * SR) + SR)
    onsets: dict[str, list[float]] = {"kick": [], "hihat": [], "clap": [], "stab": [], "bass": []}

    def put(sig: np.ndarray, t0: float, gain: float) -> None:
        i = int(round(t0 * SR))
        j = min(y.size, i + sig.size)
        y[i:j] += gain * sig[: j - i]

    k = kick()
    n_beats = 4 * N_BARS
    beats = [t_beat(i) for i in range(n_beats)]
    downbeats = [t_bar(b) for b in range(N_BARS)]

    for i, tb in enumerate(beats):
        level = 0.18 if in_bars(tb, INTRO) else 0.5 if in_bars(tb, GROOVE) else 0.75
        put(k, tb, level)
        onsets["kick"].append(tb)
        # Off-beat hi-hat (the "and" of every beat).
        th = tb + BEAT / 2
        if th < DURATION - 0.2:
            put(hat(rng), th, 0.05 if in_bars(tb, INTRO) else 0.12 if in_bars(tb, GROOVE) else 0.16)
            onsets["hihat"].append(th)
        # Claps on beats 2 and 4 in the drop.
        if in_bars(tb, DROP) and i % 4 in (1, 3):
            put(clap(rng), tb, 0.35)
            onsets["clap"].append(tb)

    # Pad: Am through the intro, then the progression (one chord per bar).
    put(tone([midi_hz(57 + iv) for iv in (0, 3, 7)], t_bar(INTRO[1]) - t_bar(0), 0.8, 0.3), t_bar(0), 0.05)
    for b in range(GROOVE[0], N_BARS):
        root, ivs = PROGRESSION[b % 4]
        gain = 0.07 if in_bars(t_bar(b), GROOVE) else 0.06
        put(tone([midi_hz(root + iv) for iv in ivs], BAR, 0.05, 0.05), t_bar(b), gain)
        # Bass note on every downbeat (soft 8 ms attack), an octave+ below the chord root.
        put(tone([midi_hz(root - 24)], BAR * 0.95, 0.008, 0.05), t_bar(b), 0.22 if in_bars(t_bar(b), GROOVE) else 0.34)
        onsets["bass"].append(t_bar(b))
        if in_bars(t_bar(b), DROP):
            # Sub-bass layer and 3-3-2 saw stabs (eighth-note positions 0, 3, 6 = beats 0, 1.5, 3).
            put(tone([midi_hz(root - 36)], BAR * 0.95, 0.008, 0.05), t_bar(b), 0.25)
            for pos in (0.0, 1.5, 3.0):
                ts = t_bar(b) + pos * BEAT
                put(tone([midi_hz(root + 12 + iv) for iv in ivs], BEAT * 0.6, 0.003, 0.03, "saw"), ts, 0.18)
                onsets["stab"].append(ts)

    # Riser into the drop.
    put(riser(rng, t_bar(RISER[1]) - t_bar(RISER[0])), t_bar(RISER[0]), 0.25)

    y = y[: int(DURATION * SR)]
    peak = float(np.abs(y).max())
    y = y / peak * 10 ** (-1.0 / 20)              # normalise to -1 dBFS sample peak

    truth = {
        "generator": "gd-maker/scripts/make_synthetic_track.py",
        "seed": seed,
        "sample_rate": SR,
        "duration_s": DURATION,
        "bpm": BPM,
        "beat_period_s": BEAT,
        "beats_per_bar": 4,
        "first_beat_s": FIRST_BEAT,
        "beats": [round(t, 6) for t in beats],
        "downbeats": [round(t, 6) for t in downbeats],
        "onsets": {k_: [round(t, 6) for t in sorted(v)] for k_, v in onsets.items()},
        "sections": [
            {"name": "intro", "start": 0.0, "end": t_bar(INTRO[1])},
            {"name": "groove", "start": t_bar(GROOVE[0]), "end": t_bar(GROOVE[1])},
            {"name": "drop", "start": t_bar(DROP[0]), "end": DURATION},
        ],
        "section_change_s": t_bar(GROOVE[0]),
        "riser": {"start": t_bar(RISER[0]), "end": t_bar(RISER[1])},
        "drop_s": t_bar(DROP[0]),
        "notes": "All onsets are sample-accurate grid times. Kick on every beat; hats on every off-beat; "
                 "claps on beats 2 and 4 in the drop; 3-3-2 stabs (beats 0, 1.5, 3 of each bar) in the drop.",
    }
    return y, truth


def write_wav(path: Path, y: np.ndarray) -> None:
    pcm = np.clip(np.round(y * 32767), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out-dir", type=Path, default=ROOT / "data" / "audio")
    ap.add_argument("--name", default="synthetic_128")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    y, truth = render(args.seed)
    wav = args.out_dir / f"{args.name}.wav"
    write_wav(wav, y)
    (args.out_dir / f"{args.name}.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
    print(f"wrote {wav} ({DURATION:.1f} s, {len(truth['beats'])} beats, drop at {truth['drop_s']:.3f} s)")
    print(f"wrote {args.out_dir / (args.name + '.json')}")


if __name__ == "__main__":
    main()
