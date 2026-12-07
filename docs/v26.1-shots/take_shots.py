"""v26.1: take the 13 screenshots the brief names, at 1440 x 900, on the state the brief describes.

Full rig, the live show migrated (points.yaml, Audience zone), stage 8 x 3 m, both MHL36s mounted upright at
x = -2.5 / +2.5, y 3, height 1.8, facing 0, starter points added.

    python docs/v26.1-shots/take_shots.py docs/v26.1-shots            # before (on main)
    python docs/v26.1-shots/take_shots.py docs/v26.1-shots/after      # after (on the v26.1 branch)

Shots that need a control the branch no longer has (the floating Points & zones panel, the wizard's points /
zones steps) take the place that replaced it, so each row of the before / after table shows the same job.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from dmx_suite import settings  # noqa: E402
from dmx_suite.app import App  # noqa: E402
from dmx_suite.output import LogDriver  # noqa: E402
from dmx_suite.showfiles import load_show  # noqa: E402
from dmx_suite.web.server import WebServer  # noqa: E402

TOKEN = "shots-token-0123456789abcdef0123"
W, H = 1440, 900


def build(tmp: Path) -> tuple[App, WebServer]:
    import os

    os.environ["DMX_SUITE_DATA"] = str(tmp / "appdata")
    root = tmp / "shows"
    shutil.copytree(ROOT / "shows", root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    app = App(load_show(root), [LogDriver()])
    app.engine.start()
    settings.save({"wizard": "skipped"})
    app.store.migrate_points(app.names[0])
    app.reload()
    app.set_room({"stage_width": 8.0, "stage_depth": 3.0})
    app.set_place3d({"mh_a": {"mount": "upright", "pose": "upright", "at": [-2.5, 3.0, 1.8], "face": 0},
                     "mh_b": {"mount": "upright", "pose": "upright", "at": [2.5, 3.0, 1.8], "face": 0}})
    from dmx_suite import showpoints

    showpoints.add_starter(app)
    app.ctl.select_look()
    web = WebServer(app, "127.0.0.1", 0, token=TOKEN)
    web.start()
    return app, web


def has(page, sel: str) -> bool:
    return page.locator(sel).count() > 0


def settle(page, ms: int = 700) -> None:
    page.wait_for_timeout(ms)


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    app, web = build(tmp)
    base = f"http://127.0.0.1:{web.port}"
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        ctx = b.new_context(viewport={"width": W, "height": H})
        pg = ctx.new_page()

        def shot(name: str) -> None:
            settle(pg)
            pg.screenshot(path=str(out / f"{name}.png"))
            print("took", name)

        def open3d(q: str = "") -> None:
            pg.goto(f"{base}/3d?t={TOKEN}{q}")
            pg.wait_for_selector("body.ready", timeout=20000)
            pg.wait_for_function("window.__v3d && window.__v3d.frames > 2", timeout=20000)
            pg.keyboard.press("1")  # the Audience camera

        def setup_tab(tab: str) -> None:
            if not pg.is_visible("#v3d-side"):
                pg.click("#v3d-setup")
            pg.click(f"#v3d-tab-{tab}")

        # 01: 3D Setup > Stage tab, Audience camera
        open3d()
        setup_tab("stage")
        shot("01-3d-stage-tab")
        # 02: a moving head selected while on the Stage tab
        pg.evaluate("window.__v3d.select(['mh_a'])")
        settle(pg)
        if has(pg, "#v3d-tab-stage") and pg.get_attribute("#v3d-tab-stage", "aria-selected") != "true":
            pass  # v26.1: the Moving heads tab took over (that is the fix)
        shot("02-3d-stage-head-selected")
        # 03: Moving heads tab
        pg.evaluate("window.__v3d.select([])")
        setup_tab("heads")
        shot("03-3d-moving-heads")
        # 04: Full wizard
        pg.click("[data-hc-wizard=mh_a]")
        settle(pg)
        shot("04-3d-full-wizard")
        if has(pg, "#v3d-hs-cancel"):
            pg.click("#v3d-hs-cancel")
        # 05: Points & zones tab
        open3d()
        setup_tab("pz")
        shot("05-3d-points-tab")
        # 06: a point selected (Kit (Callen))
        pg.click("[data-pz-pick=kit]")
        shot("06-3d-point-selected")
        # 07: scrolled to the zones
        pg.evaluate("document.getElementById('v3d-side').scrollTop = 1e6")
        shot("07-3d-zones")
        # 08: the toolbar's Points & zones button
        open3d()
        pg.click("#v3d-pz")
        shot("08-3d-pz-button")
        # 09: Heads page pads
        pg.goto(f"{base}/?t={TOKEN}")
        pg.wait_for_selector("body.ready")
        pg.click("#menu [data-page=heads]")
        pg.wait_for_selector("#page-heads.on")
        shot("09-heads-pads")
        # 10-12: Calibrate heads
        pg.evaluate("document.getElementById('other-cal').open = true")
        pg.click("#cal-open")
        settle(pg)
        pg.locator("[data-step]").first.click() if has(pg, "[data-step]") else None
        shot("10-cal-stage")
        steps = pg.locator("#cal-steps button, .cal-steps button")
        names = [steps.nth(i).inner_text() for i in range(steps.count())]
        print("calibration steps:", names)
        if any("Stage points" in n for n in names):  # before: the wizard's own points / zones steps
            for i, n in enumerate(names):
                if "Stage points" in n:
                    steps.nth(i).click()
            shot("11-cal-points")
            for i, n in enumerate(names):
                if "Room zones" in n or "Solve" in n:
                    steps.nth(i).click()
                    if "Room zones" in n:
                        break
            shot("12-cal-zones-or-last")
        else:  # v26.1: five steps; points and zones moved to 3D Setup > Points & zones (/3d?setup=pz)
            for i, n in enumerate(names):
                if "Solve" in n:
                    steps.nth(i).click()
            shot("11-cal-points")
            open3d("&setup=pz")
            pg.wait_for_selector("[data-pz-zone-pick]")
            pg.locator("[data-pz-zone-pick]").first.click()
            pg.evaluate("document.getElementById('v3d-side').scrollTop = 1e6")
            shot("12-cal-zones-or-last")
            pg.goto(f"{base}/?t={TOKEN}")
            pg.wait_for_selector("body.ready")
        # 13: Layout
        pg.click("#menu [data-page=layout]")
        pg.wait_for_selector("#page-layout.on")
        shot("13-layout")
        b.close()
    web.stop()
    app.engine.stop()
    time.sleep(0.2)


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "docs/v26.1-shots"))
