"""gd-maker: turn a song into an original, playable Geometry Dash level.

Pipeline (see docs/ARCHITECTURE.md): sonora analysis -> music adapter -> gameplay plan -> level IR
-> validation (simulator) -> export. This package currently contains the M1 pieces: the level IR and
codec (gdmaker.ir), the .gdlvl exporter (gdmaker.export), a thin simulator bridge (gdmaker.sim) and a
debug renderer (gdmaker.render).
"""

__version__ = "0.1.0"
