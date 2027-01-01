"""Music input: sonora adapter, standalone librosa fallback, and supplementary onset step (docs/MUSIC_INTEGRATION.md)."""
from gdmaker.music.adapter import (
    MusicTimeline,
    SchemaError,
    Section,
    build_standalone_timeline,
    build_timeline,
    load_result,
    standalone_timeline_from_samples,
)

__all__ = [
    "MusicTimeline",
    "SchemaError",
    "Section",
    "build_standalone_timeline",
    "build_timeline",
    "load_result",
    "standalone_timeline_from_samples",
]
