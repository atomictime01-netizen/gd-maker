"""Path-windowed 2D grid (L1-grid, LEARNED_DESIGN_PLAN §9): thin blocks survive, far scenery is dropped, pins keep
their object, turn and usual offset."""
from gdmaker.learned import pathgrid as pg


def _sec():
    return {"length": 600.0, "spawn_y": 105.0,
            "rects": [[90.0, 27.0, 210.0, 30.0],        # a thin outline slab, 3 units, on top of row 0
                      [300.0, 0.0, 330.0, 60.0],        # a two-block pillar
                      [300.0, 600.0, 390.0, 630.0]],    # scenery 20 blocks up
            "objects": [[8, 255.0, 15.0, 0, 0, 0, []],
                        [8, 405.0, 45.0, 180, 0, 0, []],
                        [35, 465.0, 2.0, 0, 0, 0, []],
                        [8, 525.0, 615.0, 0, 0, 0, []]]}  # far above the path


def _band():
    return pg.PathBand([(x, 0.0) for x in range(-60, 700, 4)])      # running on the ground


OFFSETS = {8: (0.0, 0.0), 35: (0.0, 2.0)}


def test_thin_slab_survives_and_scenery_is_dropped():
    for name in pg.VARIANTS:
        g = pg.encode(_sec(), _band(), name, OFFSETS)
        lay = pg.decode(g, 105.0, 600.0)
        tops = [r[3] for r in lay["rects"] if r[0] < 200 and r[2] > 100]
        assert tops and max(tops) == 30.0, (name, lay["rects"])            # the slab's top stays at 30
        assert not any(r[1] >= 500 for r in lay["rects"]), name            # the scenery is outside the window
        assert any(r[0] <= 300 and r[2] >= 330 and r[3] == 60.0 for r in lay["rects"]), name


def test_pins_keep_object_turn_and_offset():
    g = pg.encode(_sec(), _band(), "c15", OFFSETS)
    lay = pg.decode(g, 105.0, 600.0)
    objs = sorted((o[0], o[1], o[2], o[3]) for o in lay["objects"])
    assert objs == [(8, 255.0, 15.0, 0), (8, 405.0, 45.0, 180), (35, 465.0, 2.0, 0)]
    assert g["dropped"].get("pins") == 1


def test_compare_counts_what_is_kept():
    sec = _sec()
    g = pg.encode(sec, _band(), "s15", OFFSETS)
    c = pg.compare(sec, pg.decode(g, 105.0, 600.0), _band())
    assert c["solid_kept"] >= 0.9 * c["solid_area"]
    assert c["hazards"] == 2 and c["hazards_redrawn"] == 2


# ---------------------------------------------------------------- canonical pins (TASK-002)
def _hitbox(oid):
    from gdmaker.ir import taxonomy
    info = taxonomy.object_table()[oid]
    return ("circle", info.radius) if info.radius else ("box", info.hitbox)


def _secs():
    # two spike skins with one hitbox (8 and 39 are different, 8 is the common spike), orbs, pads and a portal
    objs = [[8, 255.0, 15.0, 0, 0, 0, []], [8, 285.0, 15.0, 180, 0, 1, []], [36, 405.0, 45.0, 0, 0, 0, []],
            [84, 435.0, 45.0, 0, 0, 0, []], [35, 465.0, 2.0, 0, 0, 0, []], [12, 15.0, 45.0, 0, 0, 0, []]]
    return [{"objects": objs}] * 3


def test_canonical_keys_group_by_hitbox_and_keep_interactive_objects_exact():
    from gdmaker.ir import taxonomy
    table = taxonomy.object_table()
    hazards = [oid for oid, info in table.items() if info.category == "hazard"]
    groups = {}
    for oid in hazards:
        groups.setdefault(pg.canonical_key(oid), set()).add(_hitbox(oid))
    assert all(len(h) == 1 for h in groups.values())          # one canonical type = one hitbox
    assert len(groups) < len(hazards)                         # skins with the same hitbox are merged
    for oid in (36, 84, 141, 1022, 1333, 35, 140, 67, 12, 13, 10, 11, 200):
        t, v = pg.canonical_key(oid)
        assert v == oid, (oid, t, v)                          # orbs, pads and portals stay exact (variant = ID)


def test_vocab_round_trip_and_heads():
    v = pg.Vocab.build(_secs(), 7.5)
    back = pg.Vocab(v.to_json())
    assert back.types == v.types and back.draw == v.draw
    heads = v.heads()
    assert heads["type"] == len(v.types) <= pg.MAX_TYPES
    assert heads["variant"] >= 1 and heads["rot_q"] == 4 and heads["size_class"] == len(pg.SIZES) + 1
    assert v.coverage == 1.0
    # encode with the vocabulary, decode: same objects, same turns and flips, same hitboxes
    sec = {"length": 600.0, "rects": [], "objects": _secs()[0]["objects"]}
    g = pg.encode(sec, _band(), "s7", {}, v)
    assert g["oov"] == 0
    lay = pg.decode(g, 105.0, 600.0)
    got = sorted((o[0], o[1], o[2], o[3], o[4], o[5]) for o in lay["objects"])
    want = sorted((o[0], o[1], o[2], o[3], int(bool(o[4])), int(bool(o[5]))) for o in sec["objects"])
    assert [(_hitbox(a[0]),) + a[1:] for a in got] == [(_hitbox(b[0]),) + b[1:] for b in want]


def test_out_of_vocabulary_pins_are_kept_and_counted():
    v = pg.Vocab.build([{"objects": [[8, 15.0, 15.0, 0, 0, 0, []]]}], 7.5)
    sec = {"length": 600.0, "rects": [], "objects": [[8, 255.0, 15.0, 0, 0, 0, []], [36, 405.0, 45.0, 0, 0, 0, []]]}
    g = pg.encode(sec, _band(), "s7", {}, v)
    assert g["oov"] == 1
    assert sorted(o[0] for o in pg.decode(g, 105.0, 600.0)["objects"]) == [8, 36]


def test_ship_grid_keeps_the_corridor_around_a_flying_path():
    # a ship flying 4 blocks up between a floor and a ceiling 8 blocks up; scenery 20 blocks up is dropped
    band = pg.PathBand([(x, 105.0) for x in range(-60, 700, 4)])
    sec = {"length": 600.0, "rects": [[0.0, 0.0, 600.0, 30.0], [0.0, 240.0, 600.0, 270.0], [0.0, 600.0, 90.0, 630.0]],
           "objects": [[8, 300.0, 225.0, 180, 0, 0, []], [13, 15.0, 120.0, 0, 0, 0, []]]}
    v = pg.Vocab.build([sec], 7.5)
    g = pg.encode(sec, band, "s7", {}, v)
    lay = pg.decode(g, 225.0, 600.0)
    assert any(r[1] <= 240.0 and r[3] >= 270.0 for r in lay["rects"])     # the ceiling is kept
    assert any(r[1] <= 0.0 and r[3] >= 30.0 for r in lay["rects"])        # and the floor
    assert not any(r[1] >= 500 for r in lay["rects"])                      # far scenery is not
    assert sorted(o[0] for o in lay["objects"]) == [8, 13]
    c = pg.compare(sec, lay, band)
    assert c["solid_kept"] >= 0.95 * c["solid_area"] and c["hazards_redrawn"] == c["hazards"]
