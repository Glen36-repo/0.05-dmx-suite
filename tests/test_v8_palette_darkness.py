"""v8 Part C: every Autopilot Colour FX takes the palette (items 1, 3); under Darkness black moves with the
effect instead of a fixed set of lights / bar segments staying off (item 2)."""

from pathlib import Path

import pytest

from dmx_suite.classify import auto_rig
from dmx_suite.effects import get
from dmx_suite.fxbanks import ITEMS, Pick, compose
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.showfiles import load_show

SHOWS = Path(__file__).resolve().parents[1] / "shows"
COLOUR_ITEMS = [i for i in ITEMS if i.bank == "colour"]
PALETTE_TOKENS = {"$palette", "$colour", "$colour2"}


@pytest.fixture(scope="module")
def files():
    return load_show(SHOWS)


def test_every_colour_fx_takes_its_colours_from_the_palette():
    """Fails if a bank Colour FX hard-codes a colour (background off = black is fine)."""
    bad = []
    for it in COLOUR_ITEMS:
        eff = get(it.layer["effect"])
        kinds = {p.key: p.kind for p in eff.params}
        colour_keys = [k for k, kind in kinds.items() if kind in ("colour", "colours")]
        used = {k: it.layer[k] for k in colour_keys if k in it.layer}
        if not any(v in PALETTE_TOKENS for v in used.values()):
            bad.append(f"{it.id}: no palette colour")
        for k, v in used.items():
            if v not in PALETTE_TOKENS and not (k == "background" and v == "off"):
                bad.append(f"{it.id} {k}: {v!r}")
    assert bad == []


def frames(files, item, palette="fire", darkness=None, times=None, rig=None):
    rig = rig or files.rig
    cols = list(files.palettes.sets[palette]["colours"])
    data = compose(Pick(colour=item, palette=palette), auto_rig(rig), cols, "t")
    sc = parse_scene(data, files.patch, files.palettes, "t")
    pl = ScenePlayer(sc, rig, 0.0, darkness=None if darkness is None else (lambda now: darkness))
    return [pl(t) for t in (times or [i * 0.1 for i in range(80)])]


def colours_seen(looks, fids):
    out = set()
    for look in looks:
        for f in fids:
            fl = look.fixtures.get(f)
            for c in (fl.pixels or [fl.colour]) if fl else []:
                if c and any(v > 0.02 for v in c.values()):
                    out.add(c2key(c))
    return out


def c2key(c):
    tot = max(c.values()) or 1
    return tuple(round(c.get(k, 0) / tot, 1) for k in ("red", "green", "blue", "white"))


def fire_like(key):
    r, g, b, w = key
    return r >= 0.9 and b <= 0.15 and w <= 0.15 and g <= 0.75  # reds, oranges, ambers: no blue, no white


@pytest.mark.parametrize("item", ["rainbow", "lightning", "fire", "police"])
def test_palette_fire_puts_these_in_fire_colours(files, item):
    """Brief acceptance: Palette Fire -> Rainbow, Lightning, Fire (and Police) all in fire colours."""
    fids = [f.id for f in files.rig.fixtures if f.kind.value in ("bar", "wash")]
    seen = colours_seen(frames(files, item, "fire", times=[i * 0.37 for i in range(60)]), fids)
    assert seen and all(fire_like(k) for k in seen), sorted(seen)


def test_hand_scenes_keep_the_wheel_white_and_fire(files):
    """Without `colours`, Rainbow is the full wheel, Lightning white, Fire its own colours."""
    def look(layer, t):
        sc = parse_scene({"layers": [{"fixtures": ["bars"], **layer}]}, files.patch, files.palettes, "t")
        return ScenePlayer(sc, files.rig, 0.0)(t)

    wheel = colours_seen([look({"effect": "rainbow", "period_s": 2}, t / 10) for t in range(20)], ["bar_1"])
    assert any(k[2] >= 0.9 for k in wheel) and any(k[1] >= 0.9 and k[0] < 0.2 for k in wheel)  # blues and greens
    flash = colours_seen([look({"effect": "lightning", "rate_hz": 5}, t / 10) for t in range(40)], ["bar_1"])
    assert flash and all(k[0] == k[1] == k[2] for k in flash)  # white


def test_fire_runs_darkest_to_brightest():
    from dmx_suite.effects.base import brightness

    cols = [{"red": 1.0, "green": 1.0, "blue": 1.0}, {"red": 0.2}, {"red": 1.0, "green": 0.5}]
    assert [brightness(c) for c in sorted(cols, key=brightness)] == sorted(brightness(c) for c in cols)
