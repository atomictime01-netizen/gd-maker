"""The *design* of a level's decoration: a theme, colours for each part of the song, background shapes, amounts.

A design comes from one of two places:

* a **brief** written by a language model. The model is shown the song's moods and measurements (never the audio)
  and the list of things it may choose from (``configs/decoration_d2.json``: kits, motifs), and answers with JSON.
  ``from_brief`` reads that answer. The model only *chooses*: every colour is checked for contrast and repaired,
  unknown names are dropped, numbers are clamped. A brief that cannot be read is refused (ValueError) and the
  caller falls back to the rules;
* **rules** (``from_rules``): the same choices made from the song's numbers, with no model. Always available,
  fully deterministic.

Both return the same plain dict, which ``gdmaker.decorate.place`` turns into objects:

    {"source": "model" | "rules", "title", "concept", "kit",
     "glow": 0-1, "pulse": 0-1, "density": 0-1,
     "scenes": [{"energy": "low" | "mid" | "high", "background", "ground", "fill", "outline", "glow", "accent",
                 "danger", "motifs": [...]}, ...]}          # colours are (r, g, b)

There are two ways a scene can be coloured, and every scene is one of them (``bright_blocks`` tells which):
vivid blocks on a dark background, or dark blocks on a vivid background. Rated levels do one or the other
(RESEARCH section 2.27); d1 did neither (dark blocks on a dark background) and the developer saw "no colour".

A *scene* is the look of one part of the song. ``scene_plan`` gives every section of the music a scene by how
loud it is compared with the rest of the song, so that the level changes when the music does.
"""
from __future__ import annotations

import colorsys
import json
import re
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2] / "configs" / "decoration_d2.json"
ENERGIES = ("low", "mid", "high")
COLOUR_KEYS = ("background", "ground", "fill", "outline", "glow", "accent", "danger")
RGB = tuple[int, int, int]


def load_config(path: Path = CONFIG) -> dict:
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    if cfg.get("schema") != "gdmaker.decoration/2":
        raise ValueError(f"{path}: unknown decoration schema {cfg.get('schema')!r}")
    return cfg


# ---- colour arithmetic ---------------------------------------------------------------------------------------

def hex_rgb(text) -> RGB:
    """'#rrggbb' or 'rrggbb' or [r, g, b] -> (r, g, b); ValueError otherwise."""
    if isinstance(text, (list, tuple)) and len(text) == 3:
        return tuple(max(0, min(255, int(v))) for v in text)  # type: ignore[return-value]
    m = re.fullmatch(r"\s*#?([0-9a-fA-F]{6})\s*", str(text))
    if not m:
        raise ValueError(f"not a colour: {text!r}")
    h = m.group(1)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_hex(c: RGB) -> str:
    return "#%02x%02x%02x" % tuple(c)


def hsv(h_deg: float, s: float, v: float) -> RGB:
    r, g, b = colorsys.hsv_to_rgb((h_deg % 360.0) / 360.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return round(r * 255), round(g * 255), round(b * 255)


def to_hsv(c: RGB) -> tuple[float, float, float]:
    h, s, v = colorsys.rgb_to_hsv(c[0] / 255, c[1] / 255, c[2] / 255)
    return h * 360.0, s, v


def luminance(c: RGB) -> float:
    """WCAG relative luminance, 0 (black) to 1 (white)."""
    def lin(u: float) -> float:
        u /= 255.0
        return u / 12.92 if u <= 0.03928 else ((u + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2])


def contrast(a: RGB, b: RGB) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a: RGB, b: RGB, k: float) -> RGB:
    return tuple(round(a[i] + (b[i] - a[i]) * k) for i in range(3))  # type: ignore[return-value]


def turn_hue(c: RGB, degrees: float) -> RGB:
    h, s, v = to_hsv(c)
    return hsv(h + degrees, s, v)


def _darken_to(c: RGB, max_lum: float) -> RGB:
    h, s, v = to_hsv(c)
    while luminance(hsv(h, s, v)) > max_lum and v > 0.02:
        v *= 0.92
    return hsv(h, s, v)


def _lighten_until(c: RGB, others: list[tuple[RGB, float]]) -> RGB:
    """Move c towards white until it reaches each (colour, contrast ratio) in others."""
    k = 0.0
    out = c
    while k <= 1.0 and any(contrast(out, o) < need for o, need in others):
        k += 0.05
        out = mix(c, (255, 255, 255), min(1.0, k))
    return out


def _darken_until(c: RGB, other: RGB, need: float) -> RGB:
    """Move c towards black until it reaches the contrast ratio against other."""
    k = 0.0
    out = c
    while k <= 1.0 and contrast(out, other) < need:
        k += 0.05
        out = mix(c, (0, 0, 0), min(1.0, k))
    return out


def vivid(c: RGB, limits: dict) -> bool:
    """A colour one would call a colour: saturated and not dark."""
    _h, s, v = to_hsv(c)
    return s >= limits["vivid"][0] and v >= limits["vivid"][1]


def bright_blocks(scene: dict) -> bool:
    """True: the blocks are lighter than the background (vivid blocks on dark); False: dark blocks on a vivid
    background. The placer colours many small things differently for the two."""
    return luminance(scene["fill"]) > luminance(scene["background"])


def _saturate(c: RGB, limits: dict, hue_from: RGB) -> RGB:
    """c made vivid. A grey has no hue of its own, so it takes the hue of ``hue_from``."""
    h, s, v = to_hsv(c)
    if s < 0.1:
        h = to_hsv(hue_from)[0]
    return hsv(h, max(s, limits["vivid"][0] + 0.2), max(v, limits["vivid"][1] + 0.25))


def repair_scene(scene: dict, limits: dict) -> dict:
    """The scene with colours that read and that are colours:

    1. the background is not lighter than the limit;
    2. blocks and background differ by the block contrast: on a dark background the blocks are lightened, on any
       other they are darkened;
    3. blocks or background is vivid; if neither is, the lighter of the two is saturated (and 1-2 are redone);
    4. the outline is the lightest thing and stands off the darker of blocks and background; glow, accent and
       danger stand off the background; danger does not share the outline's hue."""
    s = dict(scene)
    hi = limits["background_luminance"][1]
    need = limits["block_contrast"]

    def separate() -> None:
        # keep the way round the designer chose (blocks lighter or darker than the background) where possible
        s["background"] = _darken_to(s["background"], hi)
        if contrast(s["fill"], s["background"]) >= need:
            return
        if luminance(s["fill"]) >= luminance(s["background"]):
            s["fill"] = _lighten_until(s["fill"], [(s["background"], need)])
            s["background"] = _darken_until(s["background"], s["fill"], need)
            return
        s["fill"] = _darken_until(s["fill"], s["background"], need)
        h, sat, v = to_hsv(s["background"])                  # too dark to carry dark blocks: brighten it
        while contrast(s["fill"], s["background"]) < need and v < 1.0 and luminance(hsv(h, sat, v * 1.05)) <= hi:
            v = min(1.0, v * 1.05)
            s["background"] = hsv(h, sat, v)
        if contrast(s["fill"], s["background"]) < need:      # a saturated blue or violet never gets light enough
            s["fill"] = _lighten_until(s["fill"], [(s["background"], need)])

    separate()
    if not (vivid(s["background"], limits) or vivid(s["fill"], limits)):
        key = "fill" if bright_blocks(s) else "background"
        s[key] = _saturate(s[key], limits, s["glow"])
        separate()
    s["ground"] = _darken_to(s["ground"], hi)
    darker, lighter = sorted((s["background"], s["fill"]), key=luminance)
    s["outline"] = _lighten_until(s["outline"], [(darker, limits["outline_contrast"]), (lighter, 1.25)])
    if luminance(s["outline"]) < luminance(lighter):
        s["outline"] = mix(lighter, (255, 255, 255), 0.7)
    s["glow"] = _lighten_until(s["glow"], [(s["background"], 2.0)])
    s["accent"] = _lighten_until(s["accent"], [(s["background"], 2.0)])
    dh = abs((to_hsv(s["danger"])[0] - to_hsv(s["outline"])[0] + 180.0) % 360.0 - 180.0)
    if dh < 35.0 and to_hsv(s["outline"])[1] > 0.25:
        s["danger"] = turn_hue(s["danger"], 60.0)
    s["danger"] = _lighten_until(s["danger"], [(s["background"], 2.5)])
    return s


# ---- the song's numbers --------------------------------------------------------------------------------------

def song_facts(result: dict) -> dict:
    """The few numbers of a sonora result the designers use, all 0-1 (missing ones 0.5 or 0)."""
    scores = result.get("scores") or {}

    def score(key: str) -> float:
        try:
            return float(scores[key]["value"]) / 100.0
        except (KeyError, TypeError, ValueError):
            return 0.5
    probs = ((result.get("model_outputs") or {}).get("classifier_probabilities")) or {}
    moods = {m.get("id"): float(m.get("score", 0.0)) / 100.0 for m in result.get("moods") or [] if m.get("id")}
    fp = result.get("fingerprint") or {}
    return {"energy": score("energy"), "valence": score("valence"), "danceability": score("danceability"),
            "acousticness": score("acousticness"), "intensity": score("emotional_intensity"),
            "aggressive": float(probs.get("mood_aggressive", 0.0)), "happy": float(probs.get("mood_happy", 0.0)),
            "sad": float(probs.get("mood_sad", 0.0)), "relaxed": float(probs.get("mood_relaxed", 0.0)),
            "party": float(probs.get("mood_party", 0.0)), "electronic": float(probs.get("mood_electronic", 0.5)),
            "moods": moods, "key": str(fp.get("key") or ""), "minor": str(fp.get("mode") or "") == "minor",
            "bpm": float(fp.get("bpm") or 120.0)}


def song_summary(result: dict) -> str:
    """The song as the language model sees it: measurements and mood labels only. No audio, and no title, artist
    or file name (they add nothing to a colour choice and may be personal)."""
    f = song_facts(result)
    scores = result.get("scores") or {}
    dims = ", ".join(f"{k} {v.get('value')}/100 ({v.get('category')})" for k, v in scores.items() if isinstance(v, dict))
    moods = ", ".join(f"{m.get('name')} {m.get('score')}" for m in (result.get("moods") or [])[:10])
    styles = ", ".join(f"{s.get('genre')} / {s.get('style')}" for s in (result.get("styles") or [])[:4])
    tl = result.get("timeline") or {}
    curve = (tl.get("curves") or {}).get("energy") or []
    step = max(1, len(curve) // 12)
    energy = ", ".join(f"{float(v):.0f}" for v in curve[::step])
    sections = "; ".join(f"{float(s.get('start', 0)):.0f}-{float(s.get('end', 0)):.0f} s {s.get('label') or ''}".strip()
                         for s in (result.get("sections") or [])[:12])
    duration = (result.get("track") or {}).get("duration")
    return "\n".join(line for line in [
        "THE TRACK (measured by an audio analysis; you cannot hear it):",
        f"- length: {duration} s; tempo: {f['bpm']:.0f} BPM; key: {f['key'] or 'unknown'}",
        f"- dimensions: {dims}" if dims else "",
        f"- strongest moods (0-100): {moods}" if moods else "",
        f"- closest genres: {styles}" if styles else "",
        f"- energy over time (0-100): {energy}" if energy else "",
        f"- sections: {sections}" if sections else "",
    ] if line)


def messages(result: dict, cfg: dict | None = None) -> list[dict]:
    """The chat messages for the model: the song's summary and the task."""
    return [{"role": "system", "content": song_summary(result) + "\n\n" + prompt(cfg)},
            {"role": "user", "content": "Design the look for this track. Answer with the JSON object only."}]


PITCHES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#"}


def _pitch_class(key: str) -> int:
    name = (key.split() or ["C"])[0]
    name = FLATS.get(name, name)
    return PITCHES.index(name) if name in PITCHES else 0


def kit_scores(f: dict) -> dict[str, float]:
    """How well each kit suits the song (rules; higher is better). Each line is a plain reading of the kit's
    description in the config against the song's moods."""
    m = f["moods"].get
    dark = max(m("dark", 0.0), m("mysterious", 0.0), m("haunting", 0.0))
    dreamy = max(m("dreamy", 0.0), m("ethereal", 0.0), m("atmospheric", 0.0))
    return {
        "neon": 0.5 * f["electronic"] + 0.3 * f["party"] + 0.3 * f["danceability"] + 0.2 * f["energy"],
        "void": 0.6 * dark + 0.3 * (1.0 - f["valence"]) + 0.2 * (1.0 - f["energy"]) + 0.1 * m("tense", 0.0),
        "city": 0.4 * m("driving", 0.0) + 0.3 * f["danceability"] + 0.2 * (1.0 - f["acousticness"]) + 0.2 * m("powerful", 0.0),
        "sky": 0.5 * f["happy"] + 0.4 * f["valence"] + 0.2 * m("uplifting", 0.0) + 0.2 * f["relaxed"],
        "forge": 0.7 * f["aggressive"] + 0.3 * f["energy"] + 0.3 * m("intense", 0.0) + 0.2 * m("aggressive", 0.0),
        "machine": 0.4 * m("hypnotic", 0.0) + 0.3 * f["electronic"] + 0.3 * f["aggressive"] + 0.2 * m("driving", 0.0),
        "space": 0.6 * dreamy + 0.3 * m("enigmatic", 0.0) + 0.2 * m("cinematic", 0.0) + 0.2 * f["electronic"],
        "forest": 0.6 * f["acousticness"] + 0.3 * f["relaxed"] + 0.2 * m("peaceful", 0.0) + 0.2 * m("nostalgic", 0.0),
    }


def _scene(kit: dict, hue: float, energy: str, f: dict) -> dict:
    """One scene from the background's hue, in the kit's scheme. Louder parts are brighter and more saturated.
    The blocks (or, with dark blocks, the light on the horizon) are turned away from the background's hue by the
    kit's block_turn, and the accent is the complement of that: a scene has two colours and a spark of a third."""
    k = ENERGIES.index(energy) / 2.0                       # 0, 0.5, 1
    (bg_s, bg_v), (bl_s, bl_v) = kit["bg"], kit["block"]
    turn = float(kit["block_turn"])
    lift = 0.8 + 0.2 * k
    second = hue + turn
    if kit["scheme"] == "bright":                          # vivid blocks on a dark background
        background = hsv(hue, bg_s, bg_v * (0.75 + 0.5 * k))
        fill = hsv(second, bl_s * lift, bl_v * (0.85 + 0.15 * k))
        ground = hsv(hue + turn * 0.4, min(1.0, bg_s + 0.05), 0.24 + 0.1 * k)
        outline = hsv(second, 0.12, 1.0)
        glow = hsv(second + turn * 0.25, 0.8, 1.0)
        loud = second
    else:                                                  # dark blocks on a vivid background
        background = hsv(hue, bg_s * lift, bg_v * (0.8 + 0.2 * k))
        fill = hsv(hue + 12.0, bl_s, bl_v)
        ground = hsv(hue + turn * 0.5, min(1.0, bg_s + 0.1), bg_v * 0.45)
        outline = hsv(second, 0.1, 1.0)
        glow = hsv(second, 0.5, 1.0)
        loud = hue
    red = min(loud % 360.0, 360.0 - loud % 360.0) < 50.0   # the scene's loudest colour is already red
    return {"energy": energy, "background": background, "ground": ground, "fill": fill, "outline": outline,
            "glow": glow, "accent": hsv(second + 180.0, 0.6, 1.0),
            "danger": hsv(55.0 if red else 0.0, 0.85, 1.0), "motifs": list(kit["motifs"])}


def from_rules(result: dict, cfg: dict | None = None, kit: str | None = None) -> dict:
    """A design from the song's numbers alone."""
    cfg = cfg or load_config()
    f = song_facts(result)
    scores = kit_scores(f)
    if kit not in cfg["kits"]:
        kit = max(sorted(scores), key=lambda name: scores[name])
    k = cfg["kits"][kit]
    # which of the kit's home hues: the song's key picks it, so two songs in one kit still differ
    hue = k["hues"][_pitch_class(f["key"]) % len(k["hues"])] + (-10.0 if f["minor"] else 10.0)
    scenes = [_scene(k, hue + turn, e, f) for e, turn in zip(ENERGIES, k["turn"])]
    top = sorted(f["moods"], key=lambda name: -f["moods"][name])[:3]
    design = {"source": "rules", "title": f"{kit.capitalize()} in {f['key'] or 'colour'}",
              "concept": (f"Rule-based design: the '{kit}' look was chosen from the song's numbers"
                          + (f" (strongest moods: {', '.join(top)})" if top else "")
                          + f"; its base hue comes from the key ({f['key'] or 'unknown'}), and louder parts are "
                            "brighter, more saturated and turned further round the colour wheel."),
              "kit": kit, "glow": round(0.45 + 0.5 * f["energy"], 2), "pulse": round(0.3 + 0.6 * f["danceability"], 2),
              "density": round(0.35 + 0.4 * f["intensity"], 2), "scenes": scenes}
    return clean(design, cfg)


# ---- a model's brief -----------------------------------------------------------------------------------------

def prompt(cfg: dict | None = None) -> str:
    """The task given to the language model, after the song's moods and measurements."""
    cfg = cfg or load_config()
    kits = "\n".join(f"- {name}: {k['about']}. Usual background shapes: {', '.join(k['motifs'])}. Usually "
                     f"{'A (bright blocks)' if k['scheme'] == 'bright' else 'B (dark blocks)'}."
                     for name, k in cfg["kits"].items())
    motifs = "\n".join(f"- {name}: {m['about']}" for name, m in cfg["motifs"].items())
    return f"""You are the art director for a Geometry Dash level that will be built for the track described above.
The gameplay (blocks, spikes, portals) already exists and cannot change. You decide how it LOOKS, so that the look
follows the music: its moods, its energy, its key, its genre. A program places every object from your choices.

How the level is drawn: every solid block has a FILL colour (drawn as a gradient, lighter at the top), a bright
OUTLINE on its edge and a GLOW around it. Behind everything is the BACKGROUND, with a soft band of the glow colour
along the horizon and large background shapes in tones close to the background. The GROUND is the strip the
player runs on. Small ACCENT shapes float in the air. Hazards carry a DANGER colour that must not be used for
anything safe. The colours change when the music moves between quiet, medium and loud parts: give one scene each.

THE LEVEL MUST BE COLOURFUL. A level of dark blocks on a dark background looks empty and was rejected. Every
scene must be one of these two, and you may mix them between scenes:
  A. BRIGHT BLOCKS: a dark background (deep, but with a clear hue) and a vivid, saturated, light fill.
  B. DARK BLOCKS: a vivid, saturated background of medium brightness (never pale or white) and a very dark fill.
Fill and background must be far apart in brightness. Use saturated colours with a clear hue; avoid grey.

Kits (overall look and shapes; pick the one that fits the track best):
{kits}

Background shapes you may list per scene (1 to 3 names; quiet parts usually fewer):
{motifs}

Rules for colours:
- ground: a deep, saturated colour that belongs to the scene (not black, not grey).
- outline: near white, tinted with the scene's hue.
- glow and accent: saturated and light; the accent should contrast with the glow (far away on the colour wheel).
- danger: a warning colour (red, orange, hot pink or yellow) that differs from the outline and the fill.
- the three scenes should belong together (neighbouring hues, or one deliberate contrast) but be clearly
  different from each other: quiet = calmer and deeper, loud = brightest and most saturated. Turn the hue from
  scene to scene, so that the level visibly changes colour when the music changes.

Answer with ONE JSON object and nothing else, in exactly this form:
{{"title": "2-4 words", "concept": "one or two sentences: why this look fits this track",
 "kit": "one kit name",
 "glow": 0.0-1.0, "pulse": 0.0-1.0, "density": 0.0-1.0,
 "scenes": [
  {{"energy": "low", "background": "#rrggbb", "ground": "#rrggbb", "fill": "#rrggbb", "outline": "#rrggbb",
    "glow": "#rrggbb", "accent": "#rrggbb", "danger": "#rrggbb", "motifs": ["name", "name"]}},
  {{"energy": "mid", ...}},
  {{"energy": "high", ...}}]}}
glow = how strong the glow around blocks and along the horizon is; pulse = how strongly colours flash on the beat
(high for music with a strong beat); density = how many background shapes there are."""


def parse_json(text: str) -> dict:
    """The JSON object inside a model's answer (code fences and words around it are tolerated)."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in the answer")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("the answer is not a JSON object")
    return data


def _unit(value, default: float) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


def clean(design: dict, cfg: dict | None = None) -> dict:
    """A design with everything checked: a known kit, 1-3 scenes (one per energy, missing ones derived), known
    motifs, numbers in range, colours repaired for contrast. ValueError when there is nothing usable."""
    cfg = cfg or load_config()
    kit = str(design.get("kit", "")).strip().lower()
    if kit not in cfg["kits"]:
        raise ValueError(f"unknown kit {design.get('kit')!r}")
    scenes: dict[str, dict] = {}
    for raw in design.get("scenes") or []:
        if not isinstance(raw, dict):
            continue
        energy = str(raw.get("energy", "")).strip().lower()
        if energy not in ENERGIES or energy in scenes:
            continue
        try:
            scene = {key: hex_rgb(raw[key]) for key in COLOUR_KEYS}
        except (KeyError, ValueError):
            continue                                   # a scene with a missing or unreadable colour is dropped
        names = raw.get("motifs")
        names = [str(n).strip().lower() for n in names] if isinstance(names, list) else list(cfg["kits"][kit]["motifs"])
        scene["motifs"] = [n for n in dict.fromkeys(names) if n in cfg["motifs"]][:3]
        scene["energy"] = energy
        scenes[energy] = repair_scene(scene, cfg["limits"])
    if not scenes:
        raise ValueError("no usable scene in the design")
    for i, energy in enumerate(ENERGIES):              # a missing scene: the nearest one, dimmed or brightened
        if energy not in scenes:
            near = min(scenes, key=lambda e: abs(ENERGIES.index(e) - i))
            step = i - ENERGIES.index(near)
            base = scenes[near]
            derived = {key: mix(base[key], (255, 255, 255) if step > 0 else (0, 0, 0), 0.12 * abs(step))
                       for key in COLOUR_KEYS}
            derived.update(energy=energy, motifs=list(base["motifs"]))
            scenes[energy] = repair_scene(derived, cfg["limits"])
    return {"source": design.get("source", "model"),
            "title": re.sub(r"\s+", " ", str(design.get("title", "")))[:60] or kit.capitalize(),
            "concept": re.sub(r"\s+", " ", str(design.get("concept", "")))[:400],
            "kit": kit, "glow": _unit(design.get("glow"), 0.7), "pulse": _unit(design.get("pulse"), 0.6),
            "density": _unit(design.get("density"), 0.5), "scenes": [scenes[e] for e in ENERGIES]}


def from_brief(text: str, cfg: dict | None = None) -> dict:
    """A model's answer -> a checked design (source 'model'). ValueError if it cannot be used."""
    data = parse_json(text)
    data["source"] = "model"
    return clean(data, cfg)


def choose(song: dict, cfg: dict, brief: str | None = None, style: str | None = None,
           amount: str | None = None, pulses: bool = True) -> tuple[dict, str | None]:
    """The design for a song: from a model's brief if there is one and it can be used, else from the rules.

    ``style`` is the user's own choice of kit (None = let the designer choose): it replaces the kit of a brief,
    whose colours stay. Returns (design, why the brief was refused or None)."""
    design, refused = None, None
    if brief is not None:
        try:
            design = from_brief(brief, cfg)
            if style:
                design["kit"] = style
        except ValueError as e:                            # includes unreadable JSON
            refused = str(e)[:200]
    if design is None:
        design = from_rules(song, cfg, kit=style)
    return adjust(design, amount, pulses), refused


def adjust(design: dict, amount: str | None = None, pulses: bool = True) -> dict:
    """The user's own settings on top of a design: amount 'light' | 'balanced' | 'rich', and pulses on or off."""
    d = dict(design)
    k = {"light": 0.55, "balanced": 1.0, "rich": 1.5}.get(amount or "balanced", 1.0)
    d["density"] = max(0.0, min(1.0, d["density"] * k))
    d["glow"] = max(0.0, min(1.0, d["glow"] * (0.8 + 0.2 * k)))
    if not pulses:
        d["pulse"] = 0.0
    return d


def scene_plan(design: dict, sections: list, duration: float) -> list[tuple[float, float, int, float]]:
    """(start s, end s, scene index, hue turn in degrees) for the whole song, in order.

    A section's scene comes from how its intensity ranks among the song's sections (lowest third 'low', highest
    third 'high'); a song without sections is one 'mid' scene. When two neighbours get the same scene, the
    second is turned 18 degrees in hue, so that something changes at every section boundary."""
    if not sections:
        return [(0.0, duration, 1, 0.0)]
    values = sorted(s.intensity for s in sections)
    lo, hi = values[len(values) // 3], values[(2 * len(values)) // 3]
    out: list[tuple[float, float, int, float]] = []
    for s in sections:
        idx = 1 if len(set(values)) == 1 else (0 if s.intensity <= lo and s.intensity < hi else 2 if s.intensity >= hi else 1)
        turn = 0.0
        if out and out[-1][2] == idx:
            turn = 0.0 if out[-1][3] else 18.0
        out.append((float(s.start), float(s.end), idx, turn))
    out[0] = (0.0, out[0][1], out[0][2], out[0][3])
    out[-1] = (out[-1][0], max(duration, out[-1][1]), out[-1][2], out[-1][3])
    return out


def to_json(design: dict) -> dict:
    """The design with colours as '#rrggbb' (for reports and the web page)."""
    return dict(design, scenes=[{k: (rgb_hex(v) if k in COLOUR_KEYS else v) for k, v in s.items()}
                                for s in design["scenes"]])
