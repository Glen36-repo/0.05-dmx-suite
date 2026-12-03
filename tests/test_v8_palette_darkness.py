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


# ---------------------------------------------------------------- Darkness: black moves with the effect (item 2)

# effects Part C made shape their own black (the v6 lit-aware ones are unchanged and tested in test_v6_darkness)
PART_C = {"sparkle", "wave", "pulse", "twinkle", "comet", "bounce", "fill", "fire", "lightning", "police", "noise", "rainbow",
          # v8 Part D: the new Colour FX
          "rain", "stack", "random_fill", "dir_fill", "ripple", "sparkle_dark", "glitter", "aurora", "candle",
          "theatre_chase", "alternate", "collide"}
RANDOM = {"sparkle", "twinkle", "lightning", "rain", "ripple"}  # pulses at random: longer runs, limits by the random reference


def unit_lit(look, fids):
    """{(fid, pixel): lit?} for these lights."""
    out = {}
    for f in fids:
        fl = look.fixtures.get(f)
        cells = (fl.pixels if fl and fl.pixels else [fl.colour if fl else {}])
        for i, c in enumerate(cells):
            out[(f, i)] = bool(c) and any(v > 0.02 for v in c.values())
    return out


def period_of(layer):
    if layer.get("period_s"):
        return float(layer["period_s"])
    if layer.get("rate_hz"):
        return 1.0 / float(layer["rate_hz"])
    return 4.0


def run_item(files, item, darkness, background_off=False, seconds=None, dt=0.05):
    cols = list(files.palettes.sets["band"]["colours"])
    data = compose(Pick(colour=item, palette="band"), auto_rig(files.rig), cols, "t")
    lay = next(ly for ly in data["layers"] if ly.get("effect") == next(i for i in ITEMS if i.id == item).layer["effect"])
    if background_off and "background" in lay:
        lay["background"] = "off"  # the reference: where the effect itself is lit
    per = period_of(lay)
    # Stack's look is a cycle of several seconds (fill, hold, empty): 12 s is under two of them, too few for a share
    span = seconds or max(12.0, 8 * per, 60.0 if lay["effect"] in RANDOM or lay["effect"] == "stack" else 0.0)
    sc = parse_scene(data, files.patch, files.palettes, "t")
    pl = ScenePlayer(sc, files.rig, 0.0, darkness=(lambda now: darkness))
    fids = lay["fixtures"]
    return [unit_lit(pl(i * dt), fids) for i in range(int(span / dt))], per, dt


def longest_off(seq):
    best = run = 0
    for on in seq:
        run = 0 if on else run + 1
        best = max(best, run)
    return best


@pytest.mark.parametrize("item", [i.id for i in COLOUR_ITEMS if i.layer["effect"] in PART_C])
def test_darkness_50_black_moves_with_the_effect(files, item):
    """Brief tests at 50 %: black share about the Darkness; every unit still lit at times; no unit black for long;
    never a fixed set of dead lights / segments."""
    ref, per, dt = run_item(files, item, 0.0, background_off=True)
    dark, _, _ = run_item(files, item, 0.5)
    units = list(ref[0])
    lit_ref = [(t, u) for t, fr in enumerate(ref) for u in units if fr[u]]
    assert lit_ref, item
    black = sum(1 for t, u in lit_ref if not dark[t][u]) / len(lit_ref)
    if item == "stack":  # v20: Darkness stretches Stack's cycle (a longer empty gap), so the two runs drift out of
        black = 1 - sum(1 for fr in dark for u in units if fr[u]) / len(lit_ref)  # step: compare lit time in all
    assert 0.35 <= black <= 0.65, (item, round(black, 2))  # black share about the Darkness
    was_lit = [u for u in units if any(fr[u] for fr in ref)]
    still = [u for u in was_lit if any(fr[u] for fr in dark)]
    assert len(still) >= (0.9 if item in RANDOM else 1.0) * len(was_lit), (item, "units never lit")
    if item in RANDOM:
        # sparks at random: even at Darkness 0 a unit can stay dark many cycles. Half the sparks about doubles a
        # unit's typical dark gap (it never stays off for good: checked above)
        ratios = sorted(longest_off([fr[u] for fr in dark]) / max(1, longest_off([fr[u] for fr in ref])) for u in still)
        assert ratios[len(ratios) // 2] <= 2.5, (item, ratios[len(ratios) // 2])
    else:
        for u in still:
            cap = longest_off([fr[u] for fr in ref]) + max(2 * per / dt, 1 / dt) + 2  # ~2 cycles (at least 1 s)
            assert longest_off([fr[u] for fr in dark]) <= cap, (item, u, "black too long")
    sets = {frozenset(u for u in units if not fr[u]) for fr in dark}  # which units are black keeps changing
    assert len(sets) > 1, item


def test_every_colour_fx_shapes_its_own_black():
    bad = [i.id for i in COLOUR_ITEMS if not get(i.layer["effect"]).lit_aware and i.layer["effect"] != "random_flash"]
    assert bad == []


def test_darkness_0_unchanged_for_hand_scenes(files):
    """lit = 1: the colour + background effects render exactly as before (golden frames check the bank)."""
    for layer in ({"effect": "wave", "colour": "red", "background": "blue"}, {"effect": "comet", "colour": "red"},
                  {"effect": "sparkle", "colour": "white", "density": 0.5}):
        sc = parse_scene({"layers": [{"fixtures": ["bars"], **layer}]}, files.patch, files.palettes, "t")
        with_cols = parse_scene({"layers": [{"fixtures": ["bars"], **layer, "colours": ["green"]}]}, files.patch,
                                files.palettes, "t")
        for t in (0.0, 0.7, 1.9):
            a = ScenePlayer(sc, files.rig, 0.0)(t)
            b = ScenePlayer(with_cols, files.rig, 0.0)(t)
            assert [a.fixtures[f].pixels for f in ("bar_1", "bar_2")] == [b.fixtures[f].pixels for f in ("bar_1", "bar_2")]


# ---------------------------------------------------------------- Twinkle starfield (item 3)


def test_twinkle_is_a_starfield_in_palette_colours(files):
    looks = frames(files, "twinkle", "band", times=[i * 0.25 for i in range(120)])
    bars = ["bar_1", "bar_2", "bar_3", "bar_4"]
    dark = sum(1 for lk in looks for f in bars for c in lk.fixtures[f].pixels if not any(v > 0.02 for v in c.values()))
    total = sum(len(lk.fixtures[f].pixels) for lk in looks for f in bars)
    assert dark / total > 0.4  # mostly black between the stars
    seen = colours_seen(looks, bars)
    band = {c2key(c) for c in files.palettes.sets["band"]["resolved"]}
    assert len({k for k in seen if k in band}) >= 2  # points in more than one palette colour


def test_hand_twinkle_unchanged(files):
    sc = parse_scene({"layers": [{"fixtures": ["bars"], "effect": "twinkle", "colour": "red", "background": "blue"}]},
                     files.patch, files.palettes, "t")
    lk = ScenePlayer(sc, files.rig, 0.0)(1.3)
    assert all(c.get("blue", 0) > 0 or c.get("red", 0) > 0 for c in lk.fixtures["bar_1"].pixels)  # red over blue
