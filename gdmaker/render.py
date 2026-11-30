"""Debug renderer: draw a level as a PNG strip, with the simulated player path on top.

What it shows:
- objects drawn by category: solids grey, hazards red, orbs as coloured circles, pads as coloured bars,
  mode portals as tall coloured boxes with a letter, gravity/size/speed portals labelled;
- the ground (y = 0) and a grid line every 10 blocks, labelled with the column number;
- the player path from :func:`gdmaker.sim.replay`, coloured by game mode, with a dot where each press
  starts and an X where the player died.

Long levels are wrapped onto several rows so the image stays readable.
This is a developer tool, not the game's look: shapes are simplified on purpose.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR
from gdmaker.sim import Trace

MODE_COLOURS = {
    "cube": (40, 170, 90), "ship": (220, 90, 40), "ball": (200, 60, 200), "ufo": (230, 160, 0),
    "wave": (30, 140, 220), "robot": (110, 110, 110), "spider": (120, 60, 220), "swing": (200, 80, 90),
}
ORB_COLOURS = {
    36: (250, 220, 0), 141: (250, 110, 200), 1333: (230, 40, 40), 84: (40, 200, 250), 1022: (40, 210, 80),
    1330: (20, 20, 20), 1704: (40, 210, 80), 1751: (230, 60, 200), 3004: (140, 60, 230),
}
PAD_COLOURS = {35: (250, 220, 0), 140: (250, 110, 200), 1332: (230, 40, 40), 67: (40, 200, 250), 3005: (140, 60, 230)}
SPEED_COLOURS = {"0.5x": (240, 150, 40), "1x": (60, 140, 240), "2x": (40, 200, 90), "3x": (240, 90, 200),
                 "4x": (220, 40, 40)}
MODE_LETTER = {"cube": "C", "ship": "S", "ball": "B", "ufo": "U", "wave": "W", "robot": "R", "spider": "Sp",
               "swing": "Sw"}


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:   # very old Pillow
        return ImageFont.load_default()


def render_level(level: LevelIR, path: Path | str, trace: Trace | None = None, scale: float = 0.5,
                 row_width_px: int = 1800, title: str | None = None,
                 marks: list[tuple[float, str]] | None = None) -> Path:
    """Draw ``level`` (and ``trace``, if given) to a PNG at ``path``. ``scale`` = pixels per game unit.
    ``marks``: (x, text) pairs drawn as a blue vertical line with the text at its top (copy mode: where each
    copied piece starts and which level it comes from)."""
    objs = level.objects
    pts = trace.points if trace else []
    x_max = max([o.x for o in objs] + [p.x for p in pts] + [300.0]) + 90
    y_max = max([o.y for o in objs] + [p.y for p in pts] + [120.0]) + 75 + (40 if marks else 0)
    y_min = -45.0
    row_width_px = min(row_width_px, int(x_max * scale) + 10)    # short levels: no empty space on the right
    row_units = row_width_px / scale
    n_rows = max(1, int(x_max // row_units) + 1)
    row_h = int((y_max - y_min) * scale) + 30
    header_h = 26 if title else 0
    img = Image.new("RGB", (row_width_px, header_h + n_rows * row_h), (248, 248, 245))
    d = ImageDraw.Draw(img)
    small, label = _font(10), _font(13)
    if title:
        d.text((8, 6), title, fill=(30, 30, 30), font=label)

    def to_px(x: float, y: float, row: int) -> tuple[float, float]:
        top = header_h + row * row_h + 15
        return (x - row * row_units) * scale, top + (y_max - y) * scale

    def rows_for(x0: float, x1: float) -> range:
        return range(max(0, int(x0 // row_units)), min(n_rows - 1, int(x1 // row_units)) + 1)

    for r in range(n_rows):
        gx0, gy = to_px(r * row_units, 0, r)
        gx1, gbottom = to_px((r + 1) * row_units, y_min, r)
        d.rectangle([gx0, gy, gx1, gbottom], fill=(225, 222, 212))
        d.line([gx0, gy, gx1, gy], fill=(90, 90, 90), width=1)
        first_col = int(r * row_units // 30)
        for col in range(first_col - first_col % 10, int((r + 1) * row_units // 30) + 1, 10):
            x = col * 30.0
            px, ptop = to_px(x, y_max, r)
            _, pbot = to_px(x, 0, r)
            d.line([px, ptop, px, pbot], fill=(215, 215, 215), width=1)
            d.text((px + 2, pbot + 2), str(col), fill=(120, 120, 120), font=small)

    for o in objs:
        info = taxonomy.info(o.id)
        cat = info.category if info else "unknown"
        w, h = (info.width, info.height) if info else (30.0, 30.0)
        ex = o.extra_dict()
        try:                                   # scale (32) and scale x / y (128, 129): stretched blocks of copy mode
            s_all = float(ex.get("32", 1.0))
            w, h = w * s_all * float(ex.get("128", 1.0)), h * s_all * float(ex.get("129", 1.0))
        except ValueError:
            pass
        if round(o.rotation) % 180 == 90:
            w, h = h, w
        for r in rows_for(o.x - w / 2, o.x + w / 2):
            (x0, y0), (x1, y1) = to_px(o.x - w / 2, o.y + h / 2, r), to_px(o.x + w / 2, o.y - h / 2, r)
            cx, cy = to_px(o.x, o.y, r)
            if cat == "solid":
                d.rectangle([x0, y0, x1, y1], fill=(95, 95, 105), outline=(50, 50, 55))
            elif cat == "hazard":
                down = round(o.rotation) % 360 == 180
                tip, base = (y1, y0) if down else (y0, y1)
                d.polygon([(x0, base), (x1, base), (cx, tip)], fill=(215, 40, 40), outline=(120, 0, 0))
            elif cat == "orb":
                rad = 18 * scale
                d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=ORB_COLOURS.get(o.id, (200, 200, 0)),
                          outline=(40, 40, 40))
            elif cat == "pad":
                d.rectangle([x0, y1 - max(3, 6 * scale), x1, y1], fill=PAD_COLOURS.get(o.id, (250, 220, 0)),
                            outline=(40, 40, 40))
            elif cat == "portal_mode":
                mode = taxonomy.portal_mode(o.id) or "?"
                d.rounded_rectangle([x0, y0, x1, y1], radius=4, outline=MODE_COLOURS.get(mode, (0, 0, 0)), width=3)
                d.text((cx - 4, y0 - 13), MODE_LETTER.get(mode, "?"), fill=MODE_COLOURS.get(mode, (0, 0, 0)), font=label)
            elif cat == "portal_gravity":
                colour = {10: (40, 120, 250), 11: (240, 200, 0)}.get(o.id, (120, 200, 120))
                d.rectangle([x0, y0, x1, y1], outline=colour, width=3)
                d.text((cx - 4, y0 - 13), "G", fill=colour, font=label)
            elif cat == "portal_size":
                colour = (40, 200, 90) if o.id == 99 else (240, 90, 200)
                d.rectangle([x0, y0, x1, y1], outline=colour, width=3)
                d.text((cx - 4, y0 - 13), "m" if o.id == 101 else "N", fill=colour, font=label)
            elif cat == "speed":
                name = taxonomy.portal_speed(o.id) or "?"
                colour = SPEED_COLOURS.get(name, (0, 0, 0))
                d.polygon([(x0, y0), (cx, cy), (x0, y1), (x1, cy)], outline=colour, width=2)
                d.text((x0, y0 - 13), name, fill=colour, font=label)
            else:
                d.rectangle([x0, y0, x1, y1], outline=(160, 160, 160))

    if pts:
        prev = pts[0]
        for p in pts[1:]:
            r0, r1 = int(prev.x // row_units), int(p.x // row_units)
            if r0 == r1 and r0 < n_rows:
                d.line([to_px(prev.x, prev.y, r0), to_px(p.x, p.y, r0)],
                       fill=MODE_COLOURS.get(p.mode, (0, 0, 0)), width=2)
            if p.held and not prev.held and int(p.x // row_units) < n_rows:
                px, py = to_px(p.x, p.y, int(p.x // row_units))
                d.ellipse([px - 2.5, py - 2.5, px + 2.5, py + 2.5], fill=(0, 0, 0))
            prev = p
        if trace and trace.dead and trace.death_x is not None:
            last = pts[-1]
            r = min(n_rows - 1, int(last.x // row_units))
            px, py = to_px(last.x, last.y, r)
            d.line([px - 6, py - 6, px + 6, py + 6], fill=(200, 0, 0), width=3)
            d.line([px - 6, py + 6, px + 6, py - 6], fill=(200, 0, 0), width=3)

    for k, (x, text) in enumerate(marks or []):
        r = int(x // row_units)
        if not (0 <= r < n_rows):
            continue
        px, ptop = to_px(x, y_max, r)
        _, pbot = to_px(x, 0, r)
        d.line([px, ptop, px, pbot], fill=(40, 90, 200), width=1)
        d.text((px + 3, ptop + 1 + 12 * (k % 2)), text, fill=(40, 90, 200), font=small)   # two lines: no overlap

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path
