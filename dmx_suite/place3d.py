"""True 3D placement for the 3D view (v13 Part A): where every light really is in the room, separate from the 2D
layout (which spatial effects keep using, so it never changes).

Rig file (stage frame of v9, metres: origin front-centre at floor level, x stage left -> right as the audience
sees it, y downstage -> upstage, z up):

    place3d:
      bar_1: {at: [-3.75, 1.5, 0.0], pose: standing, face: 0, confirmed: true}
      wash_l: {at: [-2.5, 0.6, 0.0], pose: floor, face: 0, tilt: 20}
      mh_a: {at: [-2.5, 3.0, 1.8], pose: upright}     # ignored once the head is calibrated
    props:
      - {name: Drum riser, kind: box, at: [0, 2.6, 0], size: [2.0, 2.0, 0.3]}
    room: {ceiling: 3.0, walls: back}                 # back | back+sides | none; width / depth (else calibration)

- `at`: x, y, z; z = the bottom of the light (the hang point for `hung`, the lens height for `stand`).
- `pose`: floor | stand | standing (a pixel bar on end) | flat (bar lying, along face + 90) | hung | upright | kick.
- `face`: degrees, 0 = toward the audience, + = turned to stage right; `tilt`: lens tilted up from level.
- `flip` (v14, pixel lights): the bar is the other way up / round in the room - pixel 1 at the top of a `standing`
  bar, at the other end of a `flat` / `hung` one. The 3D picture only: the 2D layout, effects and output are unchanged
  (that's the layout `reverse` flag, which the 3D view no longer reads; the 13 -> 14 upgrade copied it into `flip`).
- `confirmed`: set by Confirm in the 3D window's Setup. A light with no entry is seeded from the 2D layout (x through
  the v8 centrelines) and kind defaults (y, z, pose), flagged not confirmed.
- A calibrated moving head uses its calibration pose; its `place3d` is ignored (shown read-only). An uncalibrated
  head is badged approximate (its beam direction is a guess until calibrated).

Fixture types may carry `size_m: [w, d, h]`, `beam_deg`, `lens: spot | wash | pixel`, `move_speed: {pan_s, tilt_s}`;
kind defaults fill in what's missing and are flagged as defaults.
The 3D view is a viewer: nothing here changes a frame (rules 1-8 untouched).
"""

from __future__ import annotations

import math
from typing import Any

from .fixtures import ConfigError, Kind

POSES = ("floor", "stand", "standing", "flat", "hung", "upright", "kick")
LENSES = ("spot", "wash", "pixel")
WALLS = ("back", "back+sides", "none")
PROP_KINDS = ("box", "cylinder", "person", "kit", "amp", "mic")
PROP_SIZES = {"box": [1.0, 1.0, 0.5], "cylinder": [0.6, 0.6, 1.0], "person": [0.5, 0.3, 1.75], "kit": [2.0, 1.8, 1.2],
              "amp": [0.7, 0.4, 0.8], "mic": [0.3, 0.3, 1.6]}
MAX_M = 50.0
ROOM_DEFAULT: dict[str, Any] = {"ceiling": 3.0, "walls": "back"}  # v13 open item 7: back wall only, 3.0 m, until set per venue
CELLS_PER_M = 4  # the layout grid (versions / stagegeo.js)


def _num(v: Any, what: str, lo: float = -MAX_M, hi: float = MAX_M) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ConfigError(f"{what}: a number {lo:g} to {hi:g}")
    return float(v)


def _vec(v: Any, what: str, lo: float = -MAX_M, hi: float = MAX_M) -> list[float]:
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise ConfigError(f"{what}: [x, y, z] in metres")
    return [_num(x, what, lo, hi) for x in v]


def parse_place3d(d: Any, fixture_ids: set[str]) -> dict[str, dict[str, Any]]:
    """The rig's `place3d:` block, checked (fixture ids must be in the patch)."""
    if d is None:
        return {}
    if not isinstance(d, dict):
        raise ConfigError("place3d: {fixture: {at: [x, y, z], pose, face, tilt}}")
    out: dict[str, dict[str, Any]] = {}
    for fid, v in d.items():
        fid = str(fid)
        if fid not in fixture_ids:
            raise ConfigError(f"place3d: unknown fixture {fid!r}")
        if not isinstance(v, dict) or "at" not in v or set(v) - {"at", "pose", "face", "tilt", "confirmed", "flip"}:
            raise ConfigError(f"place3d {fid}: {{at: [x, y, z], pose, face, tilt, confirmed, flip}}")
        if not isinstance(v.get("flip", False), bool):
            raise ConfigError(f"place3d {fid} flip: true or false")
        pose = v.get("pose", "floor")
        if pose not in POSES:
            raise ConfigError(f"place3d {fid} pose: one of {', '.join(POSES)}")
        conf = v.get("confirmed", True)
        if not isinstance(conf, bool):
            raise ConfigError(f"place3d {fid} confirmed: true or false")
        out[fid] = {"at": _vec(v["at"], f"place3d {fid} at"), "pose": pose,
                    "face": _num(v.get("face", 0), f"place3d {fid} face", -360, 360),
                    "tilt": _num(v.get("tilt", 0), f"place3d {fid} tilt", -90, 90), "confirmed": conf,
                    "flip": bool(v.get("flip", False))}
    return out


def parse_props(d: Any) -> list[dict[str, Any]]:
    if d is None:
        return []
    if not isinstance(d, list):
        raise ConfigError("props: a list of {name, kind, at, size, face}")
    out, names = [], set()
    for i, p in enumerate(d):
        if not isinstance(p, dict) or not p.get("name") or set(p) - {"name", "kind", "at", "size", "face"}:
            raise ConfigError(f"props {i + 1}: {{name, kind, at: [x, y, z], size: [w, d, h], face}}")
        name = str(p["name"]).strip()
        if name in names:
            raise ConfigError(f"props: {name!r} twice")
        names.add(name)
        kind = p.get("kind", "box")
        if kind not in PROP_KINDS:
            raise ConfigError(f"props {name} kind: one of {', '.join(PROP_KINDS)}")
        out.append({"name": name, "kind": kind, "at": _vec(p.get("at", [0, 0, 0]), f"props {name} at"),
                    "size": _vec(p.get("size", PROP_SIZES[kind]), f"props {name} size", 0.01, 30),
                    "face": _num(p.get("face", 0), f"props {name} face", -360, 360)})
    return out


def parse_room(d: Any) -> dict[str, Any]:
    if d is None:
        return dict(ROOM_DEFAULT)
    if not isinstance(d, dict) or set(d) - {"ceiling", "walls", "width", "depth", "kick_logo"}:
        raise ConfigError("room: {ceiling, walls: back | back+sides | none, width, depth, kick_logo}")
    out = dict(ROOM_DEFAULT)
    if "ceiling" in d:
        out["ceiling"] = _num(d["ceiling"], "room ceiling", 1.5, 30)
    if "walls" in d:
        if d["walls"] not in WALLS:
            raise ConfigError(f"room walls: {' | '.join(WALLS)}")
        out["walls"] = d["walls"]
    for k in ("width", "depth"):
        if d.get(k) is not None:
            out[k] = _num(d[k], f"room {k}", 1, 200)
    if d.get("kick_logo"):
        name = str(d["kick_logo"])
        if "/" in name or "\\" in name or name.startswith(".") or not name.lower().endswith((".png", ".jpg", ".jpeg", ".svg")):
            raise ConfigError("room kick_logo: an image file name in the show folder (png, jpg or svg)")
        out["kick_logo"] = name
    return out


# ---------------------------------------------------------------- fixture type figures

KIND_DEFAULTS: dict[str, dict[str, Any]] = {
    "head": {"size_m": [0.3, 0.25, 0.45], "beam_deg": 15.0, "lens": "spot", "move_speed": {"pan_s": 2.5, "tilt_s": 1.5}},
    "bar": {"size_m": [1.0, 0.08, 0.1], "beam_deg": 60.0, "lens": "pixel"},
    "wash": {"size_m": [0.25, 0.25, 0.25], "beam_deg": 40.0, "lens": "wash"},
    "par": {"size_m": [0.2, 0.2, 0.22], "beam_deg": 25.0, "lens": "wash"},
    "kick": {"size_m": [0.56, 0.4, 0.56], "beam_deg": 90.0, "lens": "wash"},
    "haze": {"size_m": [0.4, 0.25, 0.25], "beam_deg": 0.0, "lens": "wash"},
}
TYPE_KEYS = ("size_m", "beam_deg", "lens", "move_speed")


def check_type_figures(key: str, d: dict[str, Any]) -> dict[str, Any]:
    """A fixture type's optional v13 keys, checked."""
    out: dict[str, Any] = {}
    if "size_m" in d:
        out["size_m"] = _vec(d["size_m"], f"{key} size_m", 0.01, 10)
    if "beam_deg" in d:
        out["beam_deg"] = _num(d["beam_deg"], f"{key} beam_deg", 0, 180)
    if "lens" in d:
        if d["lens"] not in LENSES:
            raise ConfigError(f"{key} lens: one of {', '.join(LENSES)}")
        out["lens"] = d["lens"]
    if "move_speed" in d:
        m = d["move_speed"]
        if not isinstance(m, dict) or set(m) - {"pan_s", "tilt_s"}:
            raise ConfigError(f"{key} move_speed: {{pan_s, tilt_s}} seconds for full travel at fastest")
        out["move_speed"] = {k: _num(m[k], f"{key} move_speed {k}", 0.05, 60) for k in ("pan_s", "tilt_s") if k in m}
    return out


def _style(t: Any) -> str:
    """head / bar / wash / par / kick / haze: a wash-kind type with PAR in its name or key draws as a par can."""
    k = t.kind.value
    if k == "wash" and ("par" in t.key.lower() or "par" in str(t.name).lower()):
        return "par"
    return k


def type_figures(t: Any) -> dict[str, Any]:
    """The type's size / beam / lens / travel with kind defaults filled in; `defaults` lists what was guessed."""
    base = KIND_DEFAULTS[_style(t)]
    own = getattr(t, "figures", None) or {}
    out: dict[str, Any] = {}
    defaults = []
    for k in TYPE_KEYS:
        if k in own:
            out[k] = own[k]
        elif k in base:
            out[k] = base[k]
            defaults.append(k)
    if t.kind == Kind.BAR and "size_m" not in own and t.pixels:
        out["size_m"] = [0.125 * t.pixels, 0.08, 0.1]  # LCB803: 8 px ~ 1.0 m (open item 6: measure)
    if "move_speed" in out and "move_speed" not in own:
        out["move_speed"] = dict(out["move_speed"])
    out["defaults"] = defaults
    out["style"] = _style(t)
    return out


# ---------------------------------------------------------------- seeding

def _seed_for(fx: Any) -> dict[str, Any]:
    """y, z and pose by kind (the brief's Full rig table: guesses to measure and correct)."""
    style = _style(fx.type)
    if fx.kind == Kind.HEAD and fx.type.colour_only:  # U'King: colour-only heads on the floor
        return {"y": 2.0, "z": 0.0, "pose": "upright"}
    return {"head": {"y": 3.0, "z": 1.8, "pose": "upright"}, "bar": {"y": 1.5, "z": 0.0, "pose": "standing"},
            "wash": {"y": 0.6, "z": 0.0, "pose": "floor"}, "par": {"y": 2.6, "z": 0.0, "pose": "floor"},
            "kick": {"y": 2.6, "z": 0.3, "pose": "kick"}}.get(style, {"y": 1.0, "z": 0.0, "pose": "floor"})


def layout_x(rig: Any) -> dict[str, float]:
    """Each light's x in metres from the 2D layout through the v8 vertical centreline (the only trustworthy axis)."""
    from .layout import full_layout

    cx = rig.layout_centre()[0]
    return {fid: round((p.x - cx) / CELLS_PER_M, 3) for fid, p in full_layout(rig).items()}


def placements(rig: Any) -> dict[str, dict[str, Any]]:
    """Every light's 3D place: saved (confirmed or not), seeded, or a calibrated head's pose. Haze machines are
    placed (a small box) but give no light."""
    saved = getattr(rig, "place3d", None) or {}
    xs = layout_x(rig)
    out: dict[str, dict[str, Any]] = {}
    for fx in rig.fixtures:
        pose = rig.pose(fx.id) if fx.type.has("pan") else None
        if fx.id in saved:
            p = dict(saved[fx.id])
            p["seeded"] = False
        else:
            s = _seed_for(fx)
            p = {"at": [xs.get(fx.id, 0.0), s["y"], s["z"]], "pose": s["pose"], "face": 0.0, "tilt": 0.0,
                 "confirmed": False, "seeded": True, "flip": False}
            if fx.kind == Kind.HAZE:
                p.update(at=[xs.get(fx.id, 0.0) + 0.5, 3.5, 0.0], pose="floor")
        if pose is not None:  # calibrated: the calibration pose wins (read-only in the view)
            d = pose.to_dict()
            want = mount_pose(pose.mount, p.get("pose"))
            if want is not None and want != p.get("pose"):  # #103: draw it as calibrated, flag the saved place
                p["pose_mismatch"] = {"place3d": p.get("pose"), "calibration": pose.mount}
                p["pose"] = want
            hc = rig.calibration.heads[fx.id]
            src = hc.source  # v14: wizard | match | quick | edited
            p.update(at=list(d["pos"]), calibrated=True, mount=pose.mount, confirmed=True,
                     approximate=hc.approximate,  # #101: copied / stand / edited, or no measured error
                     source=src,
                     calib={"pos": list(d["pos"]), "rot": list(d["rot"]), "tilt_zero": d["tilt_zero"],
                            "pan_range": d["pan_range"], "tilt_range": d["tilt_range"]})
        else:
            p["calibrated"] = False
            p["approximate"] = bool(fx.type.has("pan") and not fx.type.colour_only)
            if p["approximate"]:
                p["mount"] = rig.head_mount(fx.id) or ("hung" if p["pose"] == "hung" else "upright")
        if fx.type.has("pan") and not fx.type.colour_only:
            p["mount_set"] = (getattr(rig, "mount", None) or {}).get(fx.id)  # v14: the mount the person confirmed
        p["haze"] = fx.kind == Kind.HAZE
        out[fx.id] = p
    return out


MOUNT_POSES = {"hung": ("hung",), "upright": ("upright", "stand")}  # #103: place3d poses that agree with a mount


def mount_pose(mount: str, current: str | None = None) -> str | None:
    """#103: the place3d pose for a calibration mount (the current one if it already agrees; side mounts: None)."""
    ok = MOUNT_POSES.get(mount)
    if ok is None:
        return None
    return current if current in ok else ok[0]


AIM_TOL_DEG = 1.0  # G10: the solver's beam and the 3D view's beam must agree this closely


def aim_check(rig: Any) -> list[dict[str, Any]]:
    """G10: for every head with a pose and every placed stage point, the beam the sent DMX gives (the solver's aim,
    back through the pose) against the 3D view's beam (from the head's 3D place + lens height to the point). One
    entry per head with its worst point; `ok` False above AIM_TOL_DEG. Points a head can't reach are left out."""
    from . import stagegeo as g

    saved = getattr(rig, "place3d", None) or {}
    points = {n: p.at for n, p in (getattr(rig, "points", None) or {}).items() if getattr(p, "at", None) is not None}
    out: list[dict[str, Any]] = []
    for f in rig.fixtures:
        pose = rig.pose(f.id) if f.type.has("pan") and not f.type.colour_only else None
        if pose is None or not points:
            continue
        size = head_size(rig, f.id)
        base = saved[f.id]["at"] if f.id in saved else base_of(pose.pos, pose.rot, size)
        origin = beam_origin(base, pose.rot, size)  # where the 3D view draws the beam leaving the head
        lim = rig.limit(f.id)
        worst: tuple[float, str] | None = None
        for name, at in points.items():
            try:
                a = g.aim_point(pose, tuple(at), (lim.pan, lim.tilt))
            except g.CalibrationError:
                continue
            if not a.reachable:
                continue
            want = g.sub(tuple(at), origin)
            if g.norm(want) < 1e-6:
                continue
            deg = math.degrees(g.angle(g.beam(pose, a.pan, a.tilt), want))
            if worst is None or deg > worst[0]:
                worst = (deg, name)
        if worst is not None:
            out.append({"head": f.id, "point": worst[1], "deg": round(worst[0], 2), "ok": worst[0] <= AIM_TOL_DEG})
    return out


def head_size(rig: Any, fid: str) -> list[float] | None:
    """G10: a head's size_m (its type's, else the kind default) - the lens height comes from it."""
    f = rig.patch.fixtures.get(fid) if rig is not None else None
    return type_figures(f.type).get("size_m") if f is not None else None


def sync_place(data: dict[str, Any], fid: str, pose: Any, size_m: list[float] | None = None) -> None:
    """#103: a calibration being saved (rig data, in place) brings the head's 3D place along: pose (hung / upright from
    the pose's mount) and face (the front of the base the pose gives). G10: and its place - `at` is the base under the
    pose's beam origin, so the head aims from where the 3D view draws it (created when the head had no place3d)."""
    from . import stagegeo as g

    places = dict(data.get("place3d") or {})
    if fid not in places:
        places[fid] = {"at": base_of(pose.pos, pose.rot, size_m), "pose": mount_pose(pose.mount) or "floor",
                       "face": 0.0, "tilt": 0.0}
    p = dict(places[fid])
    p["at"] = base_of(pose.pos, pose.rot, size_m)
    want = mount_pose(pose.mount, p.get("pose"))
    if want is not None:
        p["pose"] = want
    p["face"] = g.facing_of(pose)
    places[fid] = p
    data["place3d"] = places


LENS_H = 0.75  # the beam leaves the head this far up its height (js/view3d/models.js approxPose)


def lens_offset(rot: Any, size_m: list[float] | None = None) -> tuple[float, float, float]:
    """G10: base -> beam origin: the lens height up the yoke axis (the pose's head z in the room)."""
    from . import stagegeo as g

    z = g.mat_vec(g.rotation(tuple(float(v) for v in rot)), (0.0, 0.0, 1.0))  # type: ignore[arg-type]
    h = (size_m or [0.3, 0.3, 0.45])[2] * LENS_H
    return (z[0] * h, z[1] * h, z[2] * h)


def beam_origin(at: Any, rot: Any, size_m: list[float] | None = None) -> tuple[float, float, float]:
    """G10: where a head's beam leaves it - its 3D place (the base) plus the lens height up its yoke axis. The 3D
    view's placeHead puts the tilt pivot here, so the DMX solve and the picture agree."""
    o = lens_offset(rot, size_m)
    return (round(float(at[0]) + o[0], 4), round(float(at[1]) + o[1], 4), round(float(at[2]) + o[2], 4))


def base_of(pos: Any, rot: Any, size_m: list[float] | None = None) -> list[float]:
    """G10: the reverse of beam_origin - the 3D place (base) a pose's beam origin sits on."""
    o = lens_offset(rot, size_m)
    return [round(float(pos[0]) - o[0], 4), round(float(pos[1]) - o[1], 4), round(float(pos[2]) - o[2], 4)]


def approx_pose(place: dict[str, Any], mount: str | None, size_m: list[float] | None = None,
                pan_range: float = 540.0, tilt_range: float = 270.0) -> Any:
    """v14: an uncalibrated head's pose from its 3D place + mount - the Python twin of models.js `approxPose`: the
    yoke axis up (upright), down (hung) or along x (side_l +x, side_r -x); pan 0.5 with tilt above tilt zero aims
    toward `face` (0 = the audience). Used for the head trim's Throw direction and the beam match's first guess."""
    from . import stagegeo as g

    hung = mount == "hung" or (mount not in g.MATCH_AXES and place.get("pose") == "hung")
    frame_mount = mount if mount in g.MATCH_AXES else ("hung" if hung else "upright")
    m = g.mount_frame(frame_mount, float(place.get("face") or 0.0))  # the same frame the beam match solves in
    z = (m[0][2], m[1][2], m[2][2])
    lens = (size_m or [0.3, 0.3, 0.45])[2] * LENS_H
    at = place["at"]
    pos = (float(at[0]) + z[0] * lens, float(at[1]) + z[1] * lens, float(at[2]) + z[2] * lens)
    return g.HeadPose(pos, g.rotvec(m), 0.5, pan_range, tilt_range)  # pose.mount == the mount (yoke axis)


def plan_size(rig: Any) -> tuple[float, float] | None:
    """v26 B1: the stage plan's extent in metres (the lights on the layout grid, cells / CELLS_PER_M), or None when
    the rig has no lights on it."""
    from .layout import layout_view

    st: Any = layout_view(rig)["stage"]
    w, d = float(st["w_cells"]) / CELLS_PER_M, float(st["h_cells"]) / CELLS_PER_M
    if w <= 0 or d <= 0:
        return None
    return (round(w, 3), round(d, 3))


def stage_size(rig: Any) -> dict[str, float]:
    """Stage width x depth (m), one source for the stage plan and the 3D view (v26 B1): the rig's `stage_size:`, else
    the stage plan's extent, else legacy room width / depth, else the calibration `stage`, else a guess from the
    lights (+1 m). Never derived from one another; never moves a light."""
    dims = getattr(rig, "stage_dims", None)
    if dims is None:
        dims = plan_size(rig)
    if dims is not None:
        return {"width": float(dims[0]), "depth": float(dims[1])}
    room = getattr(rig, "room", None) or ROOM_DEFAULT
    cal = getattr(rig, "calibration", None)
    w: Any = room.get("width") or (cal.stage[0] if cal is not None and cal.stage else None)
    d: Any = room.get("depth") or (cal.stage[1] if cal is not None and cal.stage else None)
    if w is None or d is None:
        pl = placements(rig)
        xs = [abs(p["at"][0]) for p in pl.values()] or [3.0]
        ys = [p["at"][1] for p in pl.values()] or [3.0]
        w = w or max(6.0, round(2 * max(xs) + 1.0, 1))
        d = d or max(4.0, round(max(ys) + 1.0, 1))
    return {"width": float(w), "depth": float(d)}


ROOM_MARGIN_M = 2.0  # v26 B1: a room with no width set is the stage plus 1 m each side


def room_view(rig: Any, stage: dict[str, float] | None = None) -> dict[str, Any]:
    """v26 B1: the room as the 3D view uses it: its own `width` (at least the stage width; missing = stage + 2 m),
    ceiling, walls. `width_set` says whether the room width was set."""
    stage = stage or stage_size(rig)
    room = dict(getattr(rig, "room", None) or ROOM_DEFAULT)
    w = room.get("width")
    room["width_set"] = w is not None
    room["width"] = max(float(w), stage["width"]) if w is not None else stage["width"] + ROOM_MARGIN_M
    return room


def counts(pl: dict[str, dict[str, Any]]) -> dict[str, int]:
    return {"lights": sum(1 for p in pl.values() if not p.get("haze")),
            "not_confirmed": sum(1 for p in pl.values() if not p.get("confirmed") and not p.get("haze")),
            "approximate": sum(1 for p in pl.values() if p.get("approximate"))}
