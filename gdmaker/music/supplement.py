"""SUPPLEMENTARY music features: fine onsets, refined beats and downbeats (decision D-004).

sonora's exported beats sit about 18 ms late and it exports no onset times or downbeats
(docs/MUSIC_INTEGRATION.md §4). This module adds only those missing pieces, re-using sonora's own recipe:

1. decode the audio exactly as sonora does: FFmpeg -> mono float32 at 22,050 Hz (sonora audio/io.py);
2. log-mel spectral-flux onset envelope (128 mels, 20 Hz-11 kHz; sonora features.py:103-138) at a hop of
   128 samples (5.8 ms) instead of sonora's 512 (23.2 ms), plus a low band (< 200 Hz, kicks);
3. onsets = librosa.onset.onset_detect on that envelope, without backtracking;
4. beat refinement: snap each sonora beat to the nearest fine onset within +-50 ms; beats with no onset nearby
   are shifted by the median snap offset;
5. downbeat phase: the beat phase (0-3) whose low-band onset strength is highest (sonora features.py:275-277).

Measured on the synthetic 128 BPM track: 88% onset recall, all within +-20 ms; refined beats 98% within
+-20 ms (sonora's own: 61%). [VERIFIED 2026-11-22 scripts/measure_sonora_timing.py, docs/research/sonora.md §5]
Nothing here changes sonora. If sonora later exports these fields (upstream proposal, MUSIC_INTEGRATION.md §6),
this module can be dropped.
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SR = 22050          # sonora's DSP rate [VERIFIED sonora features.py:16-19]
FINE_HOP = 128      # 5.8 ms
N_FFT = 2048
SNAP_S = 0.050


class AudioError(RuntimeError):
    pass


def decode(path: Path | str, sr: int = SR) -> np.ndarray:
    """Mono float32 samples, decoded with FFmpeg like sonora (audio/io.py `_ffmpeg_decode_cmd`)."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise AudioError("ffmpeg is not on PATH")
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-i", str(path), "-map", "0:a:0", "-vn", "-sn",
           "-dn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-acodec", "pcm_f32le", "pipe:1"]
    proc = subprocess.run(cmd, capture_output=True, timeout=300)
    if proc.returncode != 0 or not proc.stdout:
        raise AudioError(proc.stderr.decode("utf-8", "replace").strip()[-200:] or "decoding failed")
    return np.frombuffer(proc.stdout, dtype="<f4").astype(np.float32)


def _logmel_flux(y: np.ndarray, fmax_hz: float | None = None) -> np.ndarray:
    import librosa
    S = np.abs(librosa.stft(y, n_fft=N_FFT, hop_length=FINE_HOP)) ** 2
    mel = librosa.filters.mel(sr=SR, n_fft=N_FFT, n_mels=128, fmin=20.0, fmax=SR / 2) @ S
    mel_db = librosa.power_to_db(mel, ref=1.0, top_db=None)
    if fmax_hz is not None:
        mel_db = mel_db[librosa.mel_frequencies(n_mels=128, fmin=20.0, fmax=SR / 2) < fmax_hz]
    return librosa.onset.onset_strength(S=mel_db, sr=SR, hop_length=FINE_HOP, n_fft=N_FFT)


@dataclass
class Supplement:
    onset_times: np.ndarray       # s
    onset_strength: np.ndarray    # 0-1 (full-band envelope at the onset, normalised to the track's max)
    onset_low: np.ndarray         # 0-1 (< 200 Hz envelope at the onset): kicks
    beats: np.ndarray             # refined beat times, s
    beat_offset_ms: float         # median (refined - sonora) shift
    downbeat_phase: int           # beats[phase::4] are downbeats


def compute(audio: Path | str, sonora_beats: list[float]) -> Supplement:
    """The supplement for one song. This is the only step of gd-maker that needs librosa (and through it scipy).

    On the dev PC Windows Smart App Control sometimes refuses scipy's compiled files in gd-maker's environment,
    on 2026-11-30 for good (the same files, byte for byte, load from sonora's environment; a reinstall and a copy
    outside OneDrive were refused too). When librosa cannot be imported here, the same code is run by sonora's
    interpreter, which gd-maker already uses to run sonora's analysis. Nothing in the sonora repository is
    changed or imported: only its Python and its installed librosa are used, to run this very file."""
    try:
        # librosa loads its numerical parts lazily, so importing it proves nothing: ask scipy itself
        import scipy.interpolate  # noqa: F401
        import scipy.signal  # noqa: F401
        import librosa  # noqa: F401
    except (ImportError, OSError):
        return _compute_elsewhere(Path(audio), sonora_beats)
    return _compute(decode(audio), sonora_beats)


def _compute_elsewhere(audio: Path, sonora_beats: list[float]) -> Supplement:
    import json
    import sys
    import tempfile
    from gdmaker.music.runner import DEFAULT_SONORA
    sonora = Path(DEFAULT_SONORA)
    py = sonora / "backend" / ".venv" / "Scripts" / "python.exe"
    if not py.exists():
        py = sonora / "backend" / ".venv" / "bin" / "python"
    if not py.exists():
        raise AudioError("librosa cannot be loaded here and sonora's Python was not found")
    with tempfile.TemporaryDirectory() as tmp:
        beats_file, out_file = Path(tmp) / "beats.json", Path(tmp) / "supplement.json"
        beats_file.write_text(json.dumps(list(map(float, sonora_beats))), encoding="utf-8")
        last = ""
        for _ in range(6):                      # the other interpreter can meet the same first-load refusals
            proc = subprocess.run([str(py), str(Path(__file__).resolve()), str(audio), str(beats_file), str(out_file)],
                                  capture_output=True, text=True, timeout=600)
            if proc.returncode == 0 and out_file.exists():
                d = json.loads(out_file.read_text(encoding="utf-8"))
                return Supplement(np.array(d["onset_times"]), np.array(d["onset_strength"]), np.array(d["onset_low"]),
                                  np.array(d["beats"]), float(d["beat_offset_ms"]), int(d["downbeat_phase"]))
            last = (proc.stderr or proc.stdout or "").strip()[-300:]
        print(f"supplement: sonora's interpreter failed too: {last}", file=sys.stderr)
        raise AudioError(f"the beat refinement could not be run: {last}")


def standalone(audio: Path | str) -> tuple[Supplement, float]:
    """Features for a song *without* running sonora: (Supplement, duration in seconds).

    Used for bulk dataset songs (M4), where a full sonora analysis per song would take too long. The beats come
    from the same tracker call sonora uses (librosa.beat.beat_track on a hop-512 log-mel flux envelope,
    trim=False; sonora features.py:209-212), then get the same refinement as in ``compute``.
    """
    import librosa
    y = decode(audio)
    S = np.abs(librosa.stft(y, n_fft=N_FFT, hop_length=512)) ** 2
    mel_db = librosa.power_to_db(librosa.filters.mel(sr=SR, n_fft=N_FFT, n_mels=128, fmin=20.0, fmax=SR / 2) @ S,
                                 ref=1.0, top_db=None)
    env = librosa.onset.onset_strength(S=mel_db, sr=SR)
    _, frames = librosa.beat.beat_track(onset_envelope=env, sr=SR, hop_length=512, trim=False)
    beats = librosa.frames_to_time(frames, sr=SR, hop_length=512)
    return _compute(y, list(beats)), len(y) / SR


def _compute(y: np.ndarray, sonora_beats: list[float]) -> Supplement:
    import librosa
    env = _logmel_flux(y)
    low = _logmel_flux(y, fmax_hz=200.0)
    frames = librosa.onset.onset_detect(onset_envelope=env, sr=SR, hop_length=FINE_HOP, backtrack=False)
    times = librosa.frames_to_time(frames, sr=SR, hop_length=FINE_HOP)
    norm = lambda e: e / (e.max() or 1.0)  # noqa: E731
    strength, low_s = norm(env)[frames], norm(low)[np.minimum(frames, len(low) - 1)]

    beats = np.asarray(sonora_beats, float)
    refined = beats.copy()
    snapped = np.zeros(len(beats), bool)
    if len(times):
        idx = np.clip(np.searchsorted(times, beats), 1, len(times) - 1)
        nearest = np.where(np.abs(times[idx - 1] - beats) <= np.abs(times[idx] - beats), times[idx - 1], times[idx])
        snapped = np.abs(nearest - beats) <= SNAP_S
        refined[snapped] = nearest[snapped]
    offset = float(np.median(refined[snapped] - beats[snapped])) if snapped.any() else 0.0
    refined[~snapped] = beats[~snapped] + offset
    refined = np.maximum.accumulate(refined)          # keep beats in order

    bf = np.minimum(np.round(refined * SR / FINE_HOP).astype(int), len(low) - 1)
    low_at = norm(low)[bf]
    phase = int(np.argmax([low_at[p::4].mean() if low_at[p::4].size else 0.0 for p in range(4)]))
    return Supplement(times, strength, low_s, refined, round(offset * 1000.0, 1), phase)


if __name__ == "__main__":
    # Run by another interpreter (see _compute_elsewhere): <audio> <beats.json> <out.json>. Only this file is
    # loaded, by path, so the other environment needs numpy and librosa and nothing of gd-maker.
    import json
    import sys
    _audio, _beats, _out = sys.argv[1:4]
    _s = _compute(decode(_audio), json.loads(Path(_beats).read_text(encoding="utf-8")))
    Path(_out).write_text(json.dumps({
        "onset_times": _s.onset_times.tolist(), "onset_strength": _s.onset_strength.tolist(),
        "onset_low": _s.onset_low.tolist(), "beats": _s.beats.tolist(), "beat_offset_ms": _s.beat_offset_ms,
        "downbeat_phase": _s.downbeat_phase}), encoding="utf-8")
