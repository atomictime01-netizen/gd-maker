"""sonora adapter: sonora's ``result.json`` (+ the supplementary step) -> ``MusicTimeline``.

The ``MusicTimeline`` is the only music object the rest of gd-maker sees (docs/MUSIC_INTEGRATION.md §3):

    duration, tempo_bpm (fitted to the beats; sonora's ``bpm`` is lag-quantised), beat_period
    beats (refined, s), downbeats (s), onsets (time, strength, low-band strength)
    sections: start, end, label, energy 0-100, intensity 0-100, loudness LUFS
    intensity(t): 0-1 from sonora's short-term loudness curve (window-END anchor, §3)
    drops: times where the music gets clearly louder (section starts and loudness jumps), snapped to downbeats

Schema handling: only ``"sonora.analysis/1"`` deep-mode results are accepted; anything else fails loudly
(SPEC FR-3). The ``dynamic_drop`` event in the first 4 s is ignored (sonora smoothing artefact, §3).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from gdmaker.music import supplement

SCHEMA = "sonora.analysis/1"


class SchemaError(ValueError):
    pass


@dataclass
class Section:
    start: float
    end: float
    label: str | None
    energy: float          # 0-100
    intensity: float       # 0-100
    loudness_lufs: float
    cluster: str | None = None   # sonora's repetition label: sections with the same letter sound alike


@dataclass
class MusicTimeline:
    duration: float
    tempo_bpm: float
    beat_period: float
    beats: np.ndarray
    downbeats: np.ndarray
    onset_times: np.ndarray
    onset_strength: np.ndarray
    onset_low: np.ndarray
    sections: list[Section]
    loud_t: np.ndarray                  # loudness curve times (window end), s
    loud_v: np.ndarray                  # 0-1 normalised loudness
    drops: list[float] = field(default_factory=list)
    beat_offset_ms: float = 0.0
    source: dict = field(default_factory=dict)

    def clipped(self, seconds: float) -> "MusicTimeline":
        """The first ``seconds`` of the song as a timeline of its own (for a short level; the audio is not cut).
        Sections that would be left with under 4 s are dropped and the one before them runs to the end."""
        if seconds <= 0 or seconds >= self.duration:
            return self
        from dataclasses import replace
        sections = [s for s in self.sections if s.start < seconds - 4.0]
        if sections:
            sections = sections[:-1] + [replace(sections[-1], end=seconds)]
        on, loud = self.onset_times <= seconds, self.loud_t <= seconds
        return replace(self, duration=float(seconds), beats=self.beats[self.beats <= seconds],
                       downbeats=self.downbeats[self.downbeats <= seconds], onset_times=self.onset_times[on],
                       onset_strength=self.onset_strength[on], onset_low=self.onset_low[on], sections=sections,
                       loud_t=self.loud_t[loud], loud_v=self.loud_v[loud],
                       drops=[d for d in self.drops if d < seconds - 2.0])

    def intensity(self, t: float) -> float:
        return float(np.interp(t, self.loud_t, self.loud_v)) if len(self.loud_t) else 0.5

    def accent(self, t: float, window: float = 0.035) -> float:
        """Strongest onset within +-window of t (0 when none): how much the music 'hits' at t."""
        return self._near(self.onset_strength, t, window)

    def accent_low(self, t: float, window: float = 0.035) -> float:
        """Strongest low-band (< 200 Hz, kick drum) onset within +-window of t."""
        return self._near(self.onset_low, t, window)

    def _near(self, values: np.ndarray, t: float, window: float) -> float:
        if not len(self.onset_times):
            return 0.0
        i0, i1 = np.searchsorted(self.onset_times, [t - window, t + window])
        return float(values[i0:i1].max()) if i1 > i0 else 0.0

    def onset_rate(self, t0: float, t1: float) -> float:
        """Onsets per second in [t0, t1): how busy the music is there."""
        if t1 <= t0 or not len(self.onset_times):
            return 0.0
        i0, i1 = np.searchsorted(self.onset_times, [t0, t1])
        return (i1 - i0) / (t1 - t0)

    def grid(self) -> list[tuple[float, int, bool]]:
        """Beats and half-beats as (time, beat index, is_offbeat). Half-beats are midway between two beats."""
        out = []
        for i, b in enumerate(self.beats):
            out.append((float(b), i, False))
            if i + 1 < len(self.beats):
                out.append((float(self.beats[i] + self.beats[i + 1]) / 2.0, i, True))
        return out


def load_result(path: Path | str) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise SchemaError(f"{path}: expected schema {SCHEMA!r}, got {data.get('schema')!r}")
    mode = data.get("analysis", {}).get("mode")
    if mode != "deep" or not data.get("sections"):
        raise SchemaError(f"{path}: need a deep-mode analysis with sections (got mode {mode!r})")
    return data


def build_timeline(result_path: Path | str, audio_path: Path | str | None) -> MusicTimeline:
    """``audio_path`` None skips the supplementary step (sonora beats only; for tests without audio)."""
    data = load_result(result_path)
    raw_beats = [float(b) for b in data["beats"]]
    if audio_path is not None:
        sup = supplement.compute(audio_path, raw_beats)
        beats, phase, onsets = sup.beats, sup.downbeat_phase, (sup.onset_times, sup.onset_strength, sup.onset_low)
        offset = sup.beat_offset_ms
    else:
        beats, phase, onsets, offset = np.asarray(raw_beats), 0, (np.zeros(0), np.zeros(0), np.zeros(0)), 0.0
    period = float(np.median(np.diff(beats))) if len(beats) > 1 else 0.5
    downbeats = beats[phase::4]

    lc = data["loudness_curve"]
    v = np.asarray(lc["values"], float)
    t_end = np.arange(len(v)) * lc["hop_s"] + lc["window_s"]
    lo, hi = np.percentile(v[v > -70], [5, 95]) if (v > -70).any() else (-60.0, -10.0)
    loud = np.clip((v - lo) / max(1e-6, hi - lo), 0.0, 1.0)

    sections = [Section(float(s["start"]), float(s["end"]), s.get("label"), float(s.get("energy") or 50),
                        float(s.get("intensity") or 50), float(s.get("loudness_lufs") or -20), s.get("cluster"))
                for s in data["sections"]]

    # Drops: section starts that are clearly louder than the section before, plus energy_surge events.
    cands = [s.start for prev, s in zip(sections, sections[1:]) if s.loudness_lufs - prev.loudness_lufs >= 2.0]
    cands += [float(e["time"]) for e in data.get("events", []) if e.get("type") == "energy_surge"]
    drops = sorted({float(downbeats[np.argmin(np.abs(downbeats - c))]) for c in cands if len(downbeats)})

    return MusicTimeline(
        duration=float(data["track"]["duration"]), tempo_bpm=round(60.0 / period, 2), beat_period=period,
        beats=beats, downbeats=downbeats, onset_times=onsets[0], onset_strength=onsets[1], onset_low=onsets[2],
        sections=sections, loud_t=t_end, loud_v=loud, drops=drops, beat_offset_ms=offset,
        source={"schema": data["schema"], "engine": data.get("engine", {}).get("version"),
                "sonora_bpm": data["fingerprint"].get("bpm"), "result": str(result_path),
                "supplementary": audio_path is not None},
    )


def standalone_timeline_from_samples(
    y: np.ndarray,
    sr: int,
    sup: supplement.Supplement,
    audio_label: str = "audio",
) -> MusicTimeline:
    """Build a ``MusicTimeline`` directly from decoded mono samples and a ``Supplement`` (no sonora required)."""
    duration = float(len(y) / sr) if len(y) else 0.0
    beats = np.asarray(sup.beats, float)
    period = float(np.median(np.diff(beats))) if len(beats) > 1 else 0.5
    downbeats = beats[sup.downbeat_phase::4]

    # Short-term RMS loudness curve in dB (2.0 s window, 0.5 s hop; window-END timestamps match build_timeline).
    win_s, hop_s = 2.0, 0.5
    win_n = max(1, int(round(win_s * sr)))
    hop_n = max(1, int(round(hop_s * sr)))
    if len(y) >= win_n:
        starts = np.arange(0, len(y) - win_n + 1, hop_n)
        rms = np.array([float(np.sqrt(np.mean(y[s : s + win_n] ** 2))) for s in starts], dtype=float)
        t_end = (starts + win_n) / float(sr)
    else:
        rms = np.array([float(np.sqrt(np.mean(y ** 2))) if len(y) else 0.0], dtype=float)
        t_end = np.array([max(duration, hop_s)], dtype=float)
    v_db = 20.0 * np.log10(np.maximum(rms, 1e-6))
    lo, hi = np.percentile(v_db[v_db > -70], [5, 95]) if (v_db > -70).any() else (-60.0, -10.0)
    loud = np.clip((v_db - lo) / max(1e-6, hi - lo), 0.0, 1.0)

    # Partition into ~16 s sections snapped to downbeats (merging a short < 6 s tail into the previous section).
    target_span = 16.0
    bounds = [0.0]
    t_cur = 0.0
    while t_cur + target_span < duration - 6.0:
        target = t_cur + target_span
        if len(downbeats):
            cand = float(downbeats[np.argmin(np.abs(downbeats - target))])
            if cand > t_cur + 6.0 and cand < duration - 6.0:
                target = cand
        bounds.append(target)
        t_cur = target
    bounds.append(duration)

    sections: list[Section] = []
    for idx, (s0, s1) in enumerate(zip(bounds, bounds[1:])):
        mask = (t_end >= s0) & (t_end <= s1)
        sec_db = float(np.mean(v_db[mask])) if mask.any() else float(np.mean(v_db))
        sec_norm = float(np.mean(loud[mask])) if mask.any() else 0.5
        energy = round(sec_norm * 100.0, 1)
        label = "intro" if idx == 0 else ("outro" if idx == len(bounds) - 2 else ("chorus" if sec_norm >= 0.65 else "verse"))
        sections.append(Section(round(s0, 3), round(s1, 3), label, energy, energy, round(sec_db, 2), None))

    cands = [s.start for prev, s in zip(sections, sections[1:]) if s.loudness_lufs - prev.loudness_lufs >= 2.0]
    drops = sorted({float(downbeats[np.argmin(np.abs(downbeats - c))]) for c in cands if len(downbeats)})

    return MusicTimeline(
        duration=duration, tempo_bpm=round(60.0 / period, 2), beat_period=period,
        beats=beats, downbeats=downbeats, onset_times=sup.onset_times, onset_strength=sup.onset_strength,
        onset_low=sup.onset_low, sections=sections, loud_t=t_end, loud_v=loud, drops=drops,
        beat_offset_ms=sup.beat_offset_ms,
        source={"schema": "gdmaker.standalone/1", "engine": "librosa", "sonora_bpm": None,
                "result": None, "audio": audio_label, "supplementary": True},
    )


def build_standalone_timeline(audio_path: Path | str) -> MusicTimeline:
    """Analyse an audio file directly with FFmpeg + librosa (no sonora checkout required)."""
    audio = Path(audio_path).resolve()
    if not audio.is_file():
        raise FileNotFoundError(audio)
    y = supplement.decode(audio)
    import librosa
    S = np.abs(librosa.stft(y, n_fft=supplement.N_FFT, hop_length=512)) ** 2
    mel_db = librosa.power_to_db(
        librosa.filters.mel(sr=supplement.SR, n_fft=supplement.N_FFT, n_mels=128, fmin=20.0, fmax=supplement.SR / 2) @ S,
        ref=1.0, top_db=None,
    )
    env = librosa.onset.onset_strength(S=mel_db, sr=supplement.SR)
    _, frames = librosa.beat.beat_track(onset_envelope=env, sr=supplement.SR, hop_length=512, trim=False)
    beats = librosa.frames_to_time(frames, sr=supplement.SR, hop_length=512)
    sup = supplement._compute(y, list(beats))
    return standalone_timeline_from_samples(y, supplement.SR, sup, audio_label=audio.name)
