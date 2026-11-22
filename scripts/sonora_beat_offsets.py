"""How far are sonora's beats from the nearest fine-resolution onset? (works without ground truth)

Why: on real songs we have no true beat times, but we can still measure a systematic offset:
detect onsets at a fine hop (128 samples = 5.8 ms) and, for every sonora beat, find the nearest
onset within +-50 ms. On the synthetic track the fine onsets themselves lag the truth by ~5 ms
(see docs/research/sonora.md), so "beat minus nearest onset" approximates sonora's beat latency.

Audio is decoded exactly like sonora does it (FFmpeg -> 32-bit float, 22 050 Hz, mono;
sonora backend/sonora/audio/io.py:180-212), so both see the same sample timeline.
The script also checks that FFmpeg and librosa/soundfile decode the file with the same start
offset (MP3 encoder delay handling).

Usage (needs librosa and ffmpeg; e.g. run with sonora's backend venv, from gd-maker/):
    python -I scripts/sonora_beat_offsets.py "werq|<path>/werq.mp3|data/sonora_runs/werq/deep/result.json" ...
Each argument is "name|audio path|result.json path". Prints a JSON report.
"""

from __future__ import annotations

import json
import subprocess
import sys

import librosa
import numpy as np

SR = 22050


def ffmpeg_decode(path: str, sr: int = SR) -> np.ndarray:
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-i", path, "-map", "0:a:0", "-vn", "-sn", "-dn",
           "-ac", "1", "-ar", str(sr), "-f", "f32le", "-acodec", "pcm_f32le", "pipe:1"]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype="<f4").astype(np.float32)


def fine_onsets(y: np.ndarray, hop: int = 128) -> np.ndarray:
    """Log-mel spectral-flux onsets (sonora's recipe, features.py:103-138) at a finer hop."""
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop)) ** 2
    mel = librosa.filters.mel(sr=SR, n_fft=2048, n_mels=128, fmin=20.0, fmax=SR / 2) @ S
    env = librosa.onset.onset_strength(S=librosa.power_to_db(mel, ref=1.0, top_db=None), sr=SR,
                                       hop_length=hop, n_fft=2048)
    return librosa.onset.onset_detect(onset_envelope=env, sr=SR, hop_length=hop, units="time")


def report(audio: str, result_path: str) -> dict:
    y = ffmpeg_decode(audio)
    on = fine_onsets(y)
    beats = np.asarray(json.load(open(result_path, encoding="utf-8"))["beats"])
    j = np.searchsorted(on, beats)
    cand = np.stack([on[np.clip(j - 1, 0, len(on) - 1)], on[np.clip(j, 0, len(on) - 1)]])
    nearest = cand[np.argmin(np.abs(cand - beats), axis=0), np.arange(beats.size)]
    off = beats - nearest
    w = np.abs(off) <= 0.050
    rec = {
        "beats": int(beats.size), "fine_onsets": int(on.size), "onsets_per_s": round(on.size / (len(y) / SR), 2),
        "share_beats_with_onset_within_50ms": round(float(w.mean()), 3),
        "beat_minus_onset_ms_median": round(float(np.median(off[w])) * 1000, 1),
        "beat_minus_onset_ms_mean": round(float(off[w].mean()) * 1000, 1),
        "beat_minus_onset_ms_p10_p90": [round(float(np.percentile(off[w], q)) * 1000, 1) for q in (10, 90)],
        "share_within_20ms_of_onset": round(float((np.abs(off) <= 0.020).mean()), 3),
    }
    # Decoder start-offset check: cross-correlate seconds 1-15 of both decodes (+-2000 samples).
    y2, _ = librosa.load(audio, sr=SR, mono=True, duration=20.0)
    c = np.correlate(y[SR:SR * 15], y2[SR - 2000: SR * 15 + 2000], mode="valid")
    rec["ffmpeg_vs_librosa_lag_samples"] = int(np.argmax(c) - 2000)
    return rec


def main() -> None:
    out = {}
    for arg in sys.argv[1:]:
        name, audio, result_path = arg.split("|")
        out[name] = report(audio, result_path)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
