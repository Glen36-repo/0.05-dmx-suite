"""A pixel bar's own line (v10): which end is its bottom, and its pixels in order bottom -> top.

Effects that run "along each bar" (Stack, Directional sweep up / down, Fire, Sound bars) use this, so a
bar runs along its own pixels whatever way it is mounted. The line comes from the layout: the bar's
cell positions (rig.Placement x / y, `rot`, `reverse` and pixel `shape`, see layout.cell_positions),
direction = first pixel -> last pixel.

    "bottom" = the end lower on the layout (larger y; the back of the stage is at the top) when the bar
               runs more up / down than across, else its left end (smaller x).

Stable API (also used by the Sound bars FX):

    bar_lines(units, cells)  -> {fixture id: [Unit, ...]}  pixel bars only, each bottom -> top
    is_vertical(bar_cells)   -> True when a bar runs more up / down than across
    non_bar_units(units)     -> the units that are whole lights (not pixels of a bar)
    along(line)              -> {id(unit): 0-1 along its bar, 0 = bottom, 1 = top}

`units` are a layer's units (Run.units(True)); `cells` is fixture id -> its cells on the layout grid
(Run.cells, the same map ScenePlayer._cell_map() builds). A bar missing from `cells` falls back to its
units' own x / y (same scale both ways, so the direction is the same).
"""

from __future__ import annotations

from .base import Unit

Cells = dict[str, list[tuple[float, float]]]


def is_vertical(bar_cells: list[tuple[float, float]]) -> bool:
    """True when the bar (its cells in pixel order) runs more up / down than across."""
    if len(bar_cells) < 2:
        return False
    (x0, y0), (x1, y1) = bar_cells[0], bar_cells[-1]
    return abs(y1 - y0) > abs(x1 - x0)


def _bottom_up(bar_cells: list[tuple[float, float]]) -> tuple[tuple[float, float], tuple[float, float]]:
    """(the bottom end, the unit direction bottom -> top) of a bar's line."""
    (x0, y0), (x1, y1) = bar_cells[0], bar_cells[-1]
    if is_vertical(bar_cells):
        flip = y0 < y1  # the first pixel is higher up: the last one is the bottom
    else:
        flip = x0 > x1  # the first pixel is on the right: the last one is the bottom (left end)
    if flip:
        (x0, y0), (x1, y1) = (x1, y1), (x0, y0)
    dx, dy = x1 - x0, y1 - y0
    n = (dx * dx + dy * dy) ** 0.5 or 1.0
    return (x0, y0), (dx / n, dy / n)


def bar_lines(units: list[Unit], cells: Cells | None = None) -> dict[str, list[Unit]]:
    """The layer's pixel bars, each a list of its pixel units in order from its bottom to its top (along the
    bar's own line). Only units with a pixel are included; whole lights are left to non_bar_units()."""
    by_fid: dict[str, list[Unit]] = {}
    for un in units:
        if un.pixel is not None:
            by_fid.setdefault(un.fid, []).append(un)
    out: dict[str, list[Unit]] = {}
    for fid, members in by_fid.items():
        where = (cells or {}).get(fid)

        def pos(un: Unit, where: list[tuple[float, float]] | None = where) -> tuple[float, float]:
            if where and un.pixel is not None and un.pixel < len(where):
                return where[un.pixel]
            return (un.x, un.y)

        line = list(where) if where and len(where) >= 2 else [pos(u) for u in sorted(members, key=lambda u: u.pixel or 0)]
        if len(line) < 2:
            out[fid] = members
            continue
        (bx, by), (ux, uy) = _bottom_up(line)
        out[fid] = sorted(members, key=lambda u: ((pos(u)[0] - bx) * ux + (pos(u)[1] - by) * uy, u.pixel or 0))
    return out


def non_bar_units(units: list[Unit]) -> list[Unit]:
    """The units that are whole lights (no pixel): pars, washes, heads, the kick light."""
    return [un for un in units if un.pixel is None]


def along(line: list[Unit]) -> dict[int, float]:
    """Each unit's place along its bar by pixel count (evenly spaced cells), 0 = bottom, 1 = top, by id(unit)."""
    n = len(line)
    return {id(un): (i / (n - 1) if n > 1 else 0.0) for i, un in enumerate(line)}
