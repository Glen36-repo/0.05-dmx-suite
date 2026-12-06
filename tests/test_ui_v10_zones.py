# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""v10 item 12: the exclusion zone editor (zoneedit.js) on the Heads pads and for room zones - tools, handles,
typed values, shape switch, keys, auto-save with Undo / Redo, the zone list (Black, scope, Copy to), the live
dot, gig lock, touch."""

import pytest
import yaml
from test_ui import browser, go, open_cal, ui  # noqa: F401 - pytest fixtures

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")

AREA = "[data-pad=mh_a] .area"
SIDE = "[data-zone-side=mh_a]"


def rig(root, name="full"):
    return yaml.safe_load((root / "rigs" / f"{name}.yaml").read_text(encoding="utf-8"))


def zones(root, head="mh_a"):
    return (rig(root).get("head_zones") or {}).get(head) or []


def poll(page, fn, tries=60):
    for _ in range(tries):
        v = fn()
        if v:
            return v
        page.wait_for_timeout(50)
    return fn()


def box(page, sel):
    b = page.locator(sel).first.bounding_box()
    return b["x"], b["y"], b["width"], b["height"]


def at(page, pan, tilt, sel=AREA):
    """Screen point of pan / tilt % on a pad (tilt up the pad)."""
    x, y, w, h = box(page, sel)
    return x + w * pan / 100, y + h * (1 - tilt / 100)


def drag(page, a, b, steps=6):
    page.mouse.move(*a)
    page.mouse.down()
    page.mouse.move(*b, steps=steps)
    page.mouse.up()


def zones_mode(page):
    go(page, "heads")
    page.wait_for_selector(AREA)
    page.click("#zones-mode")
    page.wait_for_selector("#zone-tools:not(.hidden) [data-zone-tool=select].on")


def saved(page):
    page.wait_for_selector("#zone-tools [data-zone-status=saved]")


def draw_rect(page, root, p0=(40, 40), p1=(60, 70)):
    page.click("#zone-tools [data-zone-tool=rect]")
    drag(page, at(page, *p0), at(page, *p1))
    assert poll(page, lambda: zones(root)), "the new zone saved itself"
    saved(page)
    return zones(root)[0]


def hbox(page, sel):
    """A handle's box (the overlay is redrawn as saves come back: try again if it was just replaced)."""
    for _ in range(40):
        b = page.locator(sel).bounding_box() if page.locator(sel).count() else None
        if b:
            return b
        page.wait_for_timeout(25)
    raise AssertionError(f"no {sel}")


def handle(page, hid, head="mh_a"):
    b = hbox(page, f"[data-pad={head}] svg.zones [data-handle={hid}]")
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def close(a, b, tol=1.5):
    return all(abs(x - y) <= tol for x, y in zip(a, b, strict=True))


# ---------------------------------------------------------------- tools, auto-save, missed clicks


def test_missed_click_makes_no_zone_and_add_rectangle_draws_and_saves(ui):
    page, app, root, _ = ui
    zones_mode(page)
    page.mouse.click(*at(page, 50, 50))  # Select tool, empty pad: nothing
    page.mouse.click(*at(page, 20, 80))
    page.wait_for_timeout(300)
    assert zones(root) == [] and page.locator("[data-pad=mh_a] svg.zones .zone").count() == 0
    z = draw_rect(page, root)
    assert z["name"] == "Zone 1" and z["shape"] == "rect"
    assert close(z["pan"], [40, 60]) and close(z["tilt"], [40, 70])
    assert page.locator("#zone-save").count() == 0  # no Save button: it saved itself
    assert app.engine.rig.head_zones["mh_a"][0].name == "Zone 1"  # live at once (rule 8)
    assert page.is_visible("#zone-tools [data-zone-tool=select].on")  # back to Select after drawing
    # a press beside the zone (a near-miss of a handle) never starts another one
    page.mouse.click(*at(page, 75, 20))
    page.wait_for_timeout(300)
    assert len(zones(root)) == 1


def test_add_circle_tap_makes_a_standard_size_circle(ui):
    page, _app, root, _ = ui
    zones_mode(page)
    page.click("#zone-tools [data-zone-tool=circle]")
    page.mouse.click(*at(page, 30, 60))
    assert poll(page, lambda: zones(root))
    z = zones(root)[0]
    assert z["shape"] == "ellipse" and close(z["centre"], [30, 60]) and close(z["radius"], [5, 5])


def test_survives_reload_without_save(ui):
    page, _app, root, _ = ui
    zones_mode(page)
    draw_rect(page, root)
    page.evaluate("location.reload()")
    page.wait_for_selector("body.ready", timeout=10000)
    go(page, "heads")
    page.wait_for_selector("[data-pad=mh_a] svg.zones .zone[data-zone='Zone 1']", state="attached")


# ---------------------------------------------------------------- handles


def test_move_and_resize_with_handles(ui):
    page, _app, root, _ = ui
    zones_mode(page)
    draw_rect(page, root)
    # every handle is at least 24 px on screen
    for hid in ("nw", "n", "ne", "e", "se", "s", "sw", "w"):
        b = hbox(page, f"[data-pad=mh_a] svg.zones [data-handle={hid}]")
        assert b["width"] >= 24 and b["height"] >= 24
    # the right edge handle: only pan "to" changes
    hx, hy = handle(page, "e")
    _, _, w, h = box(page, AREA)
    drag(page, (hx, hy), (hx + 0.1 * w, hy + 30))
    assert poll(page, lambda: close(zones(root)[0]["pan"], [40, 70]))
    assert close(zones(root)[0]["tilt"], [40, 70])
    # the top-left corner: pan from and tilt to
    hx, hy = handle(page, "nw")
    drag(page, (hx, hy), (hx - 0.1 * w, hy - 0.1 * h))
    assert poll(page, lambda: close(zones(root)[0]["pan"], [30, 70]) and close(zones(root)[0]["tilt"], [40, 80]))
    # drag the body: moves, keeps its size
    drag(page, at(page, 50, 55), at(page, 55, 45))
    assert poll(page, lambda: close(zones(root)[0]["pan"], [35, 75]) and close(zones(root)[0]["tilt"], [30, 70]))
    # hovering a handle shows what a drag does
    page.mouse.move(*handle(page, "e"))
    assert page.eval_on_selector(AREA, "e => e.style.cursor") == "ew-resize"
    assert page.locator("[data-pad=mh_a] svg.zones [data-handle=e].hot").count() == 1


def test_handles_stay_big_on_a_tiny_zone(ui):
    page, app, root, _ = ui
    app.store.put_head_zone("full", "mh_a", {"name": "Dot", "shape": "rect", "pan": [50, 51], "tilt": [50, 51]})
    app.reload()
    zones_mode(page)
    page.click(f"{SIDE} [data-zone-row=Dot]", position={"x": 2, "y": 2})
    page.wait_for_selector("[data-pad=mh_a] svg.zones [data-handle=se]", state="attached")
    b = hbox(page, "[data-pad=mh_a] svg.zones [data-handle=se]")
    assert b["width"] >= 24 and b["height"] >= 24
    hx, hy = handle(page, "se")
    _, _, w, h = box(page, AREA)
    drag(page, (hx, hy), (hx + 0.1 * w, hy + 0.1 * h))
    z = poll(page, lambda: zones(root)[0] if zones(root)[0]["pan"][1] > 55 else None)
    assert z and z["pan"][0] == 50 and z["tilt"][1] == 51 and z["tilt"][0] < 45


def test_circle_moves_by_its_middle_and_one_radius_handle(ui):
    page, app, root, _ = ui
    app.store.put_head_zone("full", "mh_a", {"name": "Mirror", "shape": "ellipse", "centre": [50, 50], "radius": [10, 10]})
    app.reload()
    zones_mode(page)
    page.mouse.click(*at(page, 50, 50))  # select it
    page.wait_for_selector("[data-pad=mh_a] svg.zones [data-handle=radius]", state="attached")
    assert page.locator("[data-pad=mh_a] svg.zones [data-handle]").count() == 2  # the middle and one radius handle
    drag(page, handle(page, "middle"), at(page, 60, 40))
    assert poll(page, lambda: close(zones(root)[0]["centre"], [60, 40]))
    hx, hy = handle(page, "radius")
    mx, my = handle(page, "middle")
    drag(page, (hx, hy), (mx + (hx - mx) * 2, my + (hy - my) * 2))  # twice as far out: twice the radius
    assert poll(page, lambda: close(zones(root)[0]["radius"], [20, 20], 2))
    assert close(zones(root)[0]["centre"], [60, 40])


# ---------------------------------------------------------------- typed values, shape switch


def test_typed_values_live_both_ways_and_degrees(ui):
    page, _app, root, _ = ui
    zones_mode(page)
    draw_rect(page, root)
    f = f"{SIDE} [data-zone-values] input[data-field=x0]"
    assert float(page.input_value(f)) == pytest.approx(40, abs=1)
    page.fill(f, "20")
    page.wait_for_function("document.querySelector(\"[data-pad=mh_a] svg.zones .zone.sel\").getAttribute('x')"
                           " < 0.25 * document.querySelector('[data-pad=mh_a] .area').clientWidth")  # drawing follows
    assert poll(page, lambda: zones(root)[0]["pan"][0] == 20)
    deg = page.locator(f"{SIDE} input[data-field=x0_deg]")
    assert deg.count() == 1  # the MHL36's pan range is known: degrees too
    deg.fill("0")
    assert poll(page, lambda: zones(root)[0]["pan"][0] == 0)
    # dragging updates the fields
    hx, hy = handle(page, "n")
    _, _, _w, h = box(page, AREA)
    drag(page, (hx, hy), (hx, hy - 0.1 * h))
    assert poll(page, lambda: abs(zones(root)[0]["tilt"][1] - 80) < 1.5)
    assert abs(float(page.input_value(f"{SIDE} input[data-field=y1]")) - 80) < 1.5


def test_shape_switch_keeps_the_bounds(ui):
    page, _app, root, _ = ui
    zones_mode(page)
    draw_rect(page, root)
    page.select_option(f"{SIDE} [data-zone-shape]", "circle")
    z = poll(page, lambda: zones(root)[0] if zones(root)[0]["shape"] == "ellipse" else None)
    assert close(z["centre"], [50, 55]) and close(z["radius"], [10, 15])
    page.select_option(f"{SIDE} [data-zone-shape]", "rect")
    z = poll(page, lambda: zones(root)[0] if zones(root)[0]["shape"] == "rect" else None)
    assert close(z["pan"], [40, 60]) and close(z["tilt"], [40, 70])


# ---------------------------------------------------------------- keys, undo / redo


def test_keys_move_resize_delete_and_undo(ui):
    page, _app, root, _ = ui
    zones_mode(page)
    draw_rect(page, root)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowUp")
    assert poll(page, lambda: close(zones(root)[0]["pan"], [41, 61], 0.6) and close(zones(root)[0]["tilt"], [41, 71], 0.6))
    page.keyboard.press("Shift+ArrowRight")
    page.keyboard.press("Shift+ArrowDown")
    assert poll(page, lambda: close(zones(root)[0]["pan"], [41, 62], 0.6) and close(zones(root)[0]["tilt"], [41, 70], 0.6))
    page.keyboard.press("Delete")
    assert poll(page, lambda: zones(root) == [])
    page.click("[data-zone-undo-toast]")  # Undo in the toast puts it back
    assert poll(page, lambda: len(zones(root)) == 1)
    page.click("#zone-tools [data-zone-undo]")  # and the toolbar undo steps on back (before Shift+Down)
    assert poll(page, lambda: close(zones(root)[0]["tilt"], [41, 71], 0.6))
    page.click("#zone-tools [data-zone-redo]")
    assert poll(page, lambda: close(zones(root)[0]["tilt"], [41, 70], 0.6))


def test_undo_a_drag_then_redo(ui):
    page, _app, root, _ = ui
    zones_mode(page)
    draw_rect(page, root)
    drag(page, at(page, 50, 55), at(page, 70, 55))
    assert poll(page, lambda: close(zones(root)[0]["pan"], [60, 80]))
    page.keyboard.press("Control+z")
    assert poll(page, lambda: close(zones(root)[0]["pan"], [40, 60]))
    page.keyboard.press("Control+z")  # back past the drawing: no zone
    assert poll(page, lambda: zones(root) == [])
    page.keyboard.press("Control+y")
    page.keyboard.press("Control+y")
    assert poll(page, lambda: zones(root) and close(zones(root)[0]["pan"], [60, 80]))
    saved(page)


# ---------------------------------------------------------------- the zone list: name, Black, scope, Copy to


def test_zone_list_name_black_scope_and_copy_to(ui):
    page, app, root, _ = ui
    zones_mode(page)
    draw_rect(page, root)
    row = f"{SIDE} [data-zone-row='Zone 1']"
    page.fill(f"{row} [data-zone-name]", "Mirror")
    page.press(f"{row} [data-zone-name]", "Enter")
    assert poll(page, lambda: zones(root)[0]["name"] == "Mirror")
    row = f"{SIDE} [data-zone-row=Mirror]"
    page.check(f"{row} [data-zone-black]")
    assert poll(page, lambda: zones(root)[0].get("black") is True)
    page.select_option(f"{row} [data-zone-scope]", "type")  # mh_b is an MHL36 too
    assert poll(page, lambda: zones(root, "mh_b") and zones(root, "mh_b")[0]["scope"] == "type")
    assert zones(root)[0]["scope"] == "type"
    page.select_option(f"{row} [data-zone-scope]", "head")  # back to this head: the copy goes
    assert poll(page, lambda: zones(root, "mh_b") == [] and "scope" not in zones(root)[0])
    # Copy to... another head
    page.click(f"{row} [data-zone-copy] summary")
    page.check(f"{row} [data-copy-target=mh_b]")
    page.click(f"{row} [data-zone-copy-go]")
    assert poll(page, lambda: zones(root, "mh_b") and zones(root, "mh_b")[0]["name"] == "Mirror")
    page.wait_for_selector("[data-zone-side=mh_b] [data-zone-row=Mirror]")
    assert poll(page, lambda: app.engine.rig.head_zones.get("mh_b") and app.engine.rig.head_zones["mh_b"][0].black)
    # delete from the list
    page.click(f"{row} [data-zone-delete]")
    assert poll(page, lambda: zones(root) == [] and zones(root, "mh_b"))


def test_duplicate_name_refused(ui):
    page, _app, root, _ = ui
    zones_mode(page)
    draw_rect(page, root)
    draw_rect(page, root, (10, 10), (20, 20))
    assert poll(page, lambda: len(zones(root)) == 2)
    row = f"{SIDE} [data-zone-row='Zone 2']"
    page.fill(f"{row} [data-zone-name]", "Zone 1")
    page.press(f"{row} [data-zone-name]", "Enter")
    page.wait_for_selector("#toast.err")
    assert [z["name"] for z in zones(root)] == ["Zone 1", "Zone 2"]


# ---------------------------------------------------------------- live check, gig lock


def test_live_dot_goes_dark_in_a_black_zone(ui):
    page, app, root, _ = ui
    app.store.put_head_zone("full", "mh_a", {"name": "Eyes", "shape": "rect", "pan": [60, 90], "tilt": [60, 90], "black": True})
    app.reload()
    zones_mode(page)
    from dmx_suite.look import FixtureLook, Look

    app.engine.set_look(Look(fixtures={"mh_a": FixtureLook(colour={"red": 1.0}, pan=0.3, tilt=0.3)}))
    app.engine.master = True  # MASTER on (rule 1), so the head is lit outside the zone
    app.engine.override_position("mh_a", 0.3, 0.3)
    page.wait_for_function("!document.querySelector('[data-pad=mh_a] .pt').classList.contains('dark')")
    assert page.is_visible("[data-pad=mh_a] .pt")
    app.engine.override_position("mh_a", 0.75, 0.75)  # into the black zone
    page.wait_for_function("document.querySelector('[data-pad=mh_a] .pt').classList.contains('dark')")
    assert page.is_visible("[data-pad=mh_a] .pt")  # still seen while editing


def test_gig_lock_makes_the_editor_read_only(ui):
    page, app, root, _ = ui
    app.store.put_head_zone("full", "mh_a", {"name": "Wall", "shape": "rect", "pan": [40, 60], "tilt": [40, 60]})
    app.reload()
    zones_mode(page)
    app.set_gig_lock(True)
    page.wait_for_selector("#zone-tools [data-zone-status=locked]")
    assert page.is_disabled("#zone-tools [data-zone-tool=rect]") and page.is_disabled("#zone-tools [data-zone-tool=circle]")
    page.mouse.click(*at(page, 50, 50))
    drag(page, at(page, 50, 50), at(page, 70, 70))
    page.keyboard.press("Delete")
    page.wait_for_timeout(400)
    assert zones(root)[0]["pan"] == [40, 60]
    assert page.is_disabled(f"{SIDE} [data-zone-row=Wall] [data-zone-name]")
    app.set_gig_lock(False)


def test_touch_draws_and_moves(browser):
    """Pointer events: a tablet draws and drags the same way."""
    import shutil
    import tempfile
    from pathlib import Path

    from test_ui import SHOWS, TOKEN

    from dmx_suite import settings
    from dmx_suite.app import App
    from dmx_suite.output.base import LogDriver
    from dmx_suite.showfiles import load_show
    from dmx_suite.web.server import WebServer

    root = Path(tempfile.mkdtemp()) / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    app = App(load_show(root), [LogDriver()])
    app.engine.start()
    settings.save({"wizard": "skipped"})
    web = WebServer(app, "127.0.0.1", 0, token=TOKEN)
    web.start()
    page = browser.new_page(viewport={"width": 820, "height": 1100}, has_touch=True)
    try:
        page.goto(f"http://127.0.0.1:{web.port}/?t={TOKEN}")
        page.wait_for_selector("body.ready", timeout=10000)
        zones_mode(page)
        page.click("#zone-tools [data-zone-tool=circle]")
        page.tap(AREA, position=None)  # a tap with the Add tool: a standard circle where tapped
        assert poll(page, lambda: zones(root))
        assert zones(root)[0]["shape"] == "ellipse"
        # a touch drag of the middle handle (dispatched pointer events, as a finger makes)
        mx, my = handle(page, "middle")
        page.evaluate("""([x0, y0, x1, y1]) => {
            const a = document.querySelector('[data-pad=mh_a] .area');
            const ev = (type, x, y) => a.dispatchEvent(new PointerEvent(type, {clientX: x, clientY: y, pointerId: 7,
                pointerType: 'touch', bubbles: true, isPrimary: true, button: 0}));
            ev('pointerdown', x0, y0);
            for (let i = 1; i <= 5; i++) ev('pointermove', x0 + (x1 - x0) * i / 5, y0 + (y1 - y0) * i / 5);
            ev('pointerup', x1, y1);
        }""", [mx, my, mx - 80, my])
        before = zones(root)[0]["centre"][0]
        assert poll(page, lambda: zones(root)[0]["centre"][0] < before - 5)
    finally:
        page.close()
        web.stop()
        app.engine.stop()


# ---------------------------------------------------------------- room zones (metres, stage drawing)

ROOM = "[data-room-zones]"


def calibrated(page, app):
    import math

    from dmx_suite import stagegeo as g

    data = app.store.read("rig", app.names[0])
    data["calibration"] = {"stage": {"width": 6, "depth": 4},
                           "heads": {"mh_a": g.HeadPose((-1.5, 3.0, 3.0), (math.pi, 0.0, 0.3)).to_dict()}}
    app.store.put("rig", app.names[0], data, "test")
    app.reload()
    page.evaluate("location.reload()")
    page.wait_for_selector("body.ready", timeout=10000)


def room_at(page, x, y):
    """Screen point of stage metres (x across, y upstage) on the Room zones drawing (6 x 4 m stage)."""
    bx, by, w, h = box(page, ROOM)
    W, H = 6 + 1.2, 4 + 1.2 + 1.5
    return bx + (x + 3 + 0.6) / W * w, by + (4 + 0.6 - y + 0.5) / H * h


def room_zones(app, root):
    """v26 B3: zones are show-wide (points.yaml), each with a type."""
    p = root / "points.yaml"
    zs = ((yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("zones") or []) if p.exists() else []
    return [{k: v for k, v in z.items() if k != "type"} | ({"black": True} if z.get("type") == "black" else {}) for z in zs]


def open_room(page):
    go(page, "heads")
    open_cal(page)
    page.click("[data-step='zones']")
    page.wait_for_selector(f"{ROOM} svg.zones", state="attached")
    page.wait_for_selector("#room-zone-tools [data-zone-tool=select].on")


def test_room_zones_draw_type_shape_undo_and_reload(ui):
    page, app, root, _ = ui
    calibrated(page, app)
    open_room(page)
    page.mouse.click(*room_at(page, 0, 2))  # Select: a missed click makes nothing
    page.wait_for_timeout(300)
    assert room_zones(app, root) == []
    page.click("#room-zone-tools [data-zone-tool=rect]")
    drag(page, room_at(page, -1, 1), room_at(page, 1, 2))
    assert poll(page, lambda: room_zones(app, root))
    z = room_zones(app, root)[0]
    assert close(z["x"], [-1, 1], 0.15) and close(z["y"], [1, 2], 0.15) and z["z"] == [0, 2]
    assert poll(page, lambda: app.engine.rig.room_zones and app.engine.rig.room_zones[0].name == "Zone 1")  # live (rule 8)
    side = "[data-zone-side=room]"
    # typed values in metres, height too
    page.fill(f"{side} input[data-field=x0]", "-2")
    page.fill(f"{side} input[data-field=z1]", "2.5")
    assert poll(page, lambda: room_zones(app, root)[0]["x"][0] == -2 and room_zones(app, root)[0]["z"] == [0, 2.5])
    # drag the right edge
    b = hbox(page, f"{ROOM} svg.zones [data-handle=e]")
    assert b["width"] >= 24
    hx, hy = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    dx = room_at(page, 2, 0)[0] - room_at(page, 1, 0)[0]  # a metre to the right (the handle may sit just outside)
    drag(page, (hx, hy), (hx + dx, hy))
    assert poll(page, lambda: abs(room_zones(app, root)[0]["x"][1] - 2) < 0.15)
    # shape switch: a round zone (an upright cylinder) round the same middle
    page.select_option(f"{side} [data-zone-shape]", "circle")
    z = poll(page, lambda: room_zones(app, root)[0] if room_zones(app, root)[0].get("shape") == "circle" else None)
    assert z and close(z["centre"], [0, 1.5], 0.15) and z["radius"] >= 1.9
    page.click("#room-zone-tools [data-zone-undo]")
    assert poll(page, lambda: "shape" not in room_zones(app, root)[0])
    page.click("#room-zone-tools [data-zone-redo]")
    assert poll(page, lambda: room_zones(app, root)[0].get("shape") == "circle")
    page.wait_for_selector("#room-zone-tools [data-zone-status=saved]")
    page.evaluate("location.reload()")
    page.wait_for_selector("body.ready", timeout=10000)
    open_room(page)
    page.wait_for_selector(f"{ROOM} svg.zones ellipse[data-zone='Zone 1']", state="attached")
    page.click("#cal-close")


def test_room_zone_circle_tool_and_delete_key(ui):
    page, app, root, _ = ui
    calibrated(page, app)
    open_room(page)
    page.click("#room-zone-tools [data-zone-tool=circle]")
    page.mouse.click(*room_at(page, 1, 2))
    assert poll(page, lambda: room_zones(app, root))
    z = room_zones(app, root)[0]
    assert z["shape"] == "circle" and close(z["centre"], [1, 2], 0.15) and z["radius"] == 0.5
    assert poll(page, lambda: app.engine.rig.room_zones and app.engine.rig.room_zones[0].shape == "circle")
    page.keyboard.press("ArrowRight")
    assert poll(page, lambda: abs(room_zones(app, root)[0]["centre"][0] - 1.1) < 0.06)
    page.keyboard.press("Delete")
    assert poll(page, lambda: room_zones(app, root) == [])
    page.click("#cal-close")
