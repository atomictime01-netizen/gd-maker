"""Trajectory generator: original terrain whose required presses fall on musical hits (docs/TRAJECTORY_PLAN.md).

A separate generator family. Copy mode (``gdmaker.generate.copy``, D-018) is untouched and stays the fallback.

    terrain.py    floors (terraces) and spike beds -> plain grid objects
    motifs.py     the vocabulary: one press between two standing spots
    calibrate.py  each motif simulated alone: where its press window is, how wide, where the player lands
    compose.py    one motif per hit, placed so its window centre is on the hit
"""
