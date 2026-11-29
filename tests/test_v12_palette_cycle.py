# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12 item 3: palette cycling in every Colour FX - rolling slots, Lock primary, Random %, change points, the
settings per FX and per rig, and the colours really reaching the lights."""

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite import palcycle
from dmx_suite.fixtures import ConfigError
from dmx_suite.fxbanks import ITEMS, Pick
from dmx_suite.palcycle import Cycler, slots_of

A, B, C, D = ({"red": 1.0}, {"green": 1.0}, {"blue": 1.0}, {"red": 1.0, "green": 1.0})
PAL = [A, B, C, D]
COLOUR_ITEMS = [i for i in ITEMS if i.bank == "colour"]
TWO_SLOT = [i for i in COLOUR_ITEMS if set(slots_of(i.layer).values()) >= {"c1", "c2"}]
ONE_SLOT = [i for i in COLOUR_ITEMS if "c1" in slots_of(i.layer).values() and "c2" not in slots_of(i.layer).values()
            and "list" not in slots_of(i.layer).values()]


def key(c):
    return tuple(sorted((k, round(v, 3)) for k, v in c.items() if v))


def cyc(slots, effect="wave", **s):
    return Cycler({"palette": PAL, "slots": slots, **s}, effect, "test")


def test_every_two_slot_fx_shows_all_four_colours_in_four_change_points():
    assert TWO_SLOT, "no 2-slot Colour FX found"
    for item in TWO_SLOT:
        cy = Cycler({"palette": PAL, "slots": slots_of(item.layer)}, item.layer["effect"], item.id)
        seen = set()
        for k in range(4):
            cols = cy.colours(k)
            seen |= {key(v) for v in cols.values() if isinstance(v, dict)}
        assert seen == {key(c) for c in PAL}, item.id


def test_rolling_order():
    cy = cyc({"colour": "c1", "background": "c2"})
    got = [(key(cy.colours(k)["colour"]), key(cy.colours(k)["background"])) for k in range(5)]
    want = [(key(PAL[i % 4]), key(PAL[(i + 1) % 4])) for i in range(5)]  # A+B, B+C, C+D, D+A, A+B
    assert got == want


def test_one_slot_steps_through_the_palette():
    for item in ONE_SLOT:
        cy = Cycler({"palette": PAL, "slots": slots_of(item.layer)}, item.layer["effect"], item.id)
        assert {key(cy.colours(k)["colour"]) for k in range(4)} == {key(c) for c in PAL}, item.id


def test_lock_primary_keeps_colour_1_and_cycles_the_rest():
    cy = cyc({"colour": "c1", "background": "c2"}, lock_primary=True)
    for k in range(9):
        assert cy.colours(k)["colour"] == A
    assert {key(cy.colours(k)["background"]) for k in range(3)} == {key(B), key(C), key(D)}
    black = Cycler({"palette": [{}, B, C], "slots": {"colour": "c1", "background": "c2"}, "lock_primary": True}, "wave", "t")
    assert not black.lock  # a black primary is a deliberate black slot: lock ignored


def test_random_100_soak():
    cy = cyc({"colour": "c1", "background": "c2"}, random_pct=100)
    prev = None
    sets = set()
    for k in range(1000):
        s = cy.indices(k)
        assert s[0] != s[1]  # never the same colour in two slots
        assert s != prev  # never the exact previous set
        prev = s
        sets.add(s)
    assert len(sets) == 12  # every ordered pair of 4 colours turns up
    lock = cyc({"colour": "c1", "background": "c2"}, random_pct=100, lock_primary=True)
    assert all(lock.indices(k)[0] == 0 for k in range(200))  # random respects Lock primary


def test_random_shuffles_whole_palette_effects():
    cy = cyc({"colours": "list"}, effect="colour_chase", random_pct=100)
    orders = [tuple(cy._order(k)) for k in range(50)]
    assert orders[0] == (0, 1, 2, 3) and len(set(orders)) > 5
    assert all(a != b for a, b in zip(orders, orders[1:]))
    still = cyc({"colours": "list"}, effect="colour_chase")
    assert all(still._order(k) == [0, 1, 2, 3] for k in range(10))  # Cycle alone leaves an N-colour FX as it is


def test_pairs_roll_so_odd_palettes_dont_drift():
    cy = Cycler({"palette": PAL[:3], "slots": {"colours": "list"}}, "collide", "t")
    assert [cy._order(k) for k in range(3)] == [[0, 1, 2], [1, 2, 0], [2, 0, 1]]


def test_change_points_and_crossfade():
    cy = cyc({"colour": "c1"}, effect="pulse")
    assert cy.change_s(3.0) == 3.0  # once per effect cycle
    assert cyc({"colour": "c1"}, effect="split").change_s(3.0) == 6.0  # a swap there and back
    assert cyc({"colour": "c1"}, effect="sparkle").change_s(None) == palcycle.NO_CYCLE_S  # 4 bars
    assert cyc({"colour": "c1"}, every="beats", every_n=2).change_s(3.0) == 1.0
    assert cyc({"colour": "c1"}, every="bars", every_n=1).change_s(3.0) == 2.0
    p = {"colour": A, "period_s": 4.0}
    assert cy.params(p, 0.5, 4.0)["colour"] == A
    mid = cy.params(p, 4.0 + 0.5, 4.0)["colour"]  # 0.5 s into a 1 s crossfade from A to B
    assert mid == pytest.approx({"red": 0.5, "green": 0.5})
    assert cy.params(p, 6.0, 4.0)["colour"] == B
    hard = cyc({"colour": "c1"}, effect="police")
    assert hard.params(p, palcycle.NO_CYCLE_S + 0.01, 4.0)["colour"] == B  # hard-cut effects switch (4 bars)


def test_cycle_off_leaves_params():
    cy = cyc({"colour": "c1"}, cycle=False)
    p = {"colour": A}
    assert cy.params(p, 99.0, 4.0) is p


def test_settings_checked():
    assert palcycle.check({"lock_primary": True, "random_pct": 30}, "x") == {"lock_primary": True, "random_pct": 30}
    for bad, msg in (({"random_pct": 150}, "0-100"), ({"every": "weeks"}, "cycle"), ({"cycle": "yes"}, "true or false"),
                     ({"colour": 1}, "settings are")):
        with pytest.raises(ConfigError, match=msg):
            palcycle.check(bad, "x")


def _colours_seen(app, colour, palette, times):
    """Distinct colours on the colour lights at these effect times."""
    sc, data = app.compose(Pick(colour=colour, palette=palette))
    from dmx_suite.scenes import ScenePlayer

    pl = ScenePlayer(sc, app.engine.rig, 0.0)
    seen = set()
    for t in times:
        look = pl(t)
        for fl in look.fixtures.values():
            for c in [fl.colour, *(fl.pixels or [])]:
                if c and any(v > 0.05 for v in c.values()):
                    seen.add(key({k: round(v, 1) for k, v in c.items()}))
    return seen, data


def test_compose_carries_the_cycle_and_the_rig_shows_every_colour(app):
    # Wave on Neon (4 colours) used to show only Neon's first two
    seen, data = _colours_seen(app, "wave", "neon", [k * 4.0 + 3.0 for k in range(8)])
    lay = next(x for x in data["layers"] if x.get("effect") == "wave")
    assert lay["palette_cycle"]["slots"] == {"colour": "c1", "background": "c2", "colours": "list"}
    neon = app.files.palettes.sets["neon"]["resolved"]
    assert {key({k: round(v, 1) for k, v in c.items()}) for c in neon} <= seen


def test_per_fx_and_rig_settings(app):
    app.save_fx("wave", {"palette_cycle": {"lock_primary": True}})
    _, data = app.compose(Pick(colour="wave", palette="neon"))
    lay = next(x for x in data["layers"] if x.get("effect") == "wave")
    assert lay["palette_cycle"]["lock_primary"] is True and lay["palette_cycle"]["cycle"] is True
    with pytest.raises(Exception, match="only Colour FX"):
        app.save_fx("fan", {"palette_cycle": {"cycle": False}})
    from dmx_suite.autopilot import merge_settings, parse_config

    cfg = parse_config(merge_settings({}, {"palette_cycle": {"random_pct": 40}}))
    assert cfg["palette_cycle"] == {"random_pct": 40}
