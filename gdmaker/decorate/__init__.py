"""Decoration for bare levels, designed from the song (decoration d2, 2026-11-30; d1 was rejected in the game the
same day for having no colour, see playtests/2026-11-30_decoration.md).

``design``  what the level should look like: a theme, colours for each part of the song, background shapes.
            From a language model's brief (checked and repaired) or from rules on the song's numbers.
``place``   turns a design into objects on a validated bare level, without touching anything the player can
            touch, and proves it by replaying the validated run on the result.

d2 has not been seen in the game yet: the pictures come from gd-levelgen's renderer, which draws the game's
sprites but no glow blending as the game does, no pulses and no animations. See docs/MODEL_DESIGN.md.
"""
from gdmaker.decorate.design import adjust, choose, from_brief, from_rules, load_config, prompt, to_json  # noqa: F401
from gdmaker.decorate.place import decorate, same_play  # noqa: F401
