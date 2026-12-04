"""Stand presets (v22 Part B item 3): a moving head's setup on a stand you take to every gig - its place, mount,
facing and pose - saved once and applied to a head at the next gig (badged Approximate until re-touched).

Where they live:
- this laptop: `data_dir()/stands.yaml` (every show), like the v21 user device profiles;
- the show: `stands.yaml` holds copies of the stands its heads use, so the `.dms` carries them. A stand missing on
  this laptop is read from the show.

    version: 19
    stands:
      MHL36 left:
        type: MHL36
        mount: upright
        pos: [-2.4, 3.6, 1.62]
        face: 12.5
        pose: {rot: [...], tilt_zero: 0.51, pan_range: -540, tilt_range: 270}
        from_head: mh_a
        date: 04/12/2026
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import yaml

from .fixtures import ConfigError
from .stagecal import MOUNT_ALIASES, vec3
from .versions import read_doc, stamped

FILE = "stands.yaml"
KEYS = {"type", "mount", "at", "pos", "face", "pose", "from_head", "date"}  # at: the place3d point (base)
POSE_KEYS = {"rot", "tilt_zero", "pan_range", "tilt_range"}


def user_file() -> Path:
    from .paths import data_dir

    return data_dir() / FILE


def check_name(name: Any) -> str:
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 40:
        raise ConfigError("stand name: 1 to 40 characters")
    return name.strip()


def parse_stand(name: str, d: Any) -> dict[str, Any]:
    what = f"stand {name!r}"
    if not isinstance(d, dict) or set(d) - KEYS or not {"mount", "pos", "pose"} <= set(d):
        raise ConfigError(f"{what}: mount, pos and pose, and optionally type, face, from_head, date")
    mount = MOUNT_ALIASES.get(str(d["mount"]), str(d["mount"]))
    if mount not in ("upright", "hung", "side_l", "side_r"):
        raise ConfigError(f"{what} mount: upright, hung, side_l or side_r")
    pose = d["pose"]
    if not isinstance(pose, dict) or set(pose) - POSE_KEYS or "rot" not in pose:
        raise ConfigError(f"{what} pose: rot, tilt_zero, pan_range, tilt_range")
    rot = pose["rot"]
    if not isinstance(rot, list | tuple) or len(rot) != 3 or not all(isinstance(x, int | float) for x in rot):
        raise ConfigError(f"{what} pose rot: [x, y, z] rotation vector (radians)")
    out: dict[str, Any] = {
        "type": str(d.get("type") or ""), "mount": mount, "pos": list(vec3(d["pos"], f"{what} pos")),
        "at": list(vec3(d.get("at", d["pos"]), f"{what} at")),
        "face": float(d.get("face") or 0.0),
        "pose": {"rot": [float(x) for x in rot], "tilt_zero": float(pose.get("tilt_zero", 0.5)),
                 "pan_range": float(pose.get("pan_range", 540)), "tilt_range": float(pose.get("tilt_range", 270))},
        "from_head": str(d.get("from_head") or ""), "date": str(d.get("date") or "")}
    if any(not math.isfinite(x) for x in out["pose"]["rot"]):
        raise ConfigError(f"{what} pose rot: numbers")
    return out


def parse_stands(data: Any, where: str = FILE) -> dict[str, dict[str, Any]]:
    if not data:
        return {}
    if not isinstance(data, dict) or set(data) - {"stands"}:
        raise ConfigError(f"{where}: stands: {{name: {{mount, pos, pose, ...}}}}")
    stands = data.get("stands") or {}
    if not isinstance(stands, dict):
        raise ConfigError(f"{where}: stands: {{name: {{...}}}}")
    return {check_name(k): parse_stand(str(k), v) for k, v in stands.items()}


def read_file(p: Path) -> dict[str, dict[str, Any]]:
    return parse_stands(read_doc(p, "stands"), p.name) if p.exists() else {}


def write_user(stands: dict[str, dict[str, Any]], p: Path | None = None) -> None:
    p = p or user_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(stamped({"stands": stands}), sort_keys=False, allow_unicode=True), encoding="utf-8")


def load_stands(show_root: Path | None, user: Path | None = None) -> dict[str, dict[str, Any]]:
    """This laptop's stands, then the show's copies of any it doesn't have. Each gets `where`: laptop | show."""
    out = {k: {**v, "where": "laptop"} for k, v in read_file(user or user_file()).items()}
    if show_root is not None:
        for k, v in read_file(Path(show_root) / FILE).items():
            out.setdefault(k, {**v, "where": "show"})
    return out


def show_doc(stands: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {"stands": {k: {x: y for x, y in v.items() if x != "where"} for k, v in stands.items()}}


# ---------------------------------------------------------------------- actions on the running app (calibration route)

def _today() -> str:
    import datetime

    return datetime.date.today().strftime("%d/%m/%Y")


def _locked(app: Any) -> None:
    if app.gig_lock:
        from .store import LockedError

        raise LockedError("stands can't be changed under gig lock")


def _put_show(app: Any, stands: dict[str, dict[str, Any]], note: str) -> None:
    app.store.put("stands", "", show_doc(stands), note)


def _apply(app: Any, stands: dict[str, dict[str, Any]] | None, rig: dict[str, Any] | None, note: str) -> None:
    """The show's stands.yaml and the rig in one checked change (one backup, one undo)."""
    st = app.store
    changes = {}
    if stands is not None:
        p = st.path("stands", "")
        changes[p] = st.text_for(p, show_doc(stands))
    if rig is not None:
        p = st.path("rig", app.names[0])
        changes[p] = st.text_for(p, rig)
    if changes:
        st.apply(changes, note)


def status(app: Any) -> dict[str, Any]:
    rig = app.engine.rig
    heads = rig.calibration.heads if rig.calibration is not None else {}
    return {"stands": load_stands(app.files.root),
            "used": {fid: h.stand for fid, h in heads.items() if h.stand}}


def save_stand(app: Any, name: Any, head: Any) -> dict[str, Any]:
    """A stand from a head's current setup (it needs a pose): this laptop's stands, and a copy in the show."""
    _locked(app)
    name = check_name(name)
    fid = app.calibration._head(head).id
    rig = app.engine.rig
    pose = rig.pose(fid)
    if pose is None:
        raise ValueError(f"{fid} has no pose yet: Axis set, Beam match or calibrate it first")
    from .place3d import placements

    data = app.store.read("rig", app.names[0])
    place = {**placements(rig)[fid], **dict((data.get("place3d") or {}).get(fid) or {})}  # the base point as typed
    d = pose.to_dict()
    stand = parse_stand(name, {"type": rig.patch.fixtures[fid].type.name, "mount": pose.mount, "pos": d["pos"],
                               "at": place["at"], "face": float(place.get("face") or 0.0),
                               "pose": {k: d[k] for k in POSE_KEYS}, "from_head": fid, "date": _today()})
    user = read_file(user_file())
    user[name] = stand
    write_user(user)
    show = read_file(Path(app.files.root) / FILE)
    show[name] = stand
    cal = dict(data.get("calibration") or {})
    heads = dict(cal.get("heads") or {})
    heads[fid] = {**heads[fid], "stand": name}
    cal["heads"] = heads
    data["calibration"] = cal
    _apply(app, show, data, f"stand saved: {name} ({fid})")
    app.reload()
    return {"ok": True, "stand": name}


def apply_stand(app: Any, head: Any, name: Any) -> dict[str, Any]:
    """Put a stand on a head: its place, facing, mount and pose (source: stand, badged Approximate)."""
    _locked(app)
    name = check_name(name)
    fid = app.calibration._head(head).id
    stands = load_stands(app.files.root)
    if name not in stands:
        raise ValueError(f"no stand {name!r}")
    st = stands[name]
    t = app.engine.rig.patch.fixtures[fid].type
    warnings = []
    if st["type"] and st["type"] != t.name:
        warnings.append(f"{name} was made for {st['type']}: check the ranges ({t.name}'s are used)")
    sign = -1.0 if st["pose"]["pan_range"] < 0 else 1.0
    data = app.store.read("rig", app.names[0])
    cal = dict(data.get("calibration") or {})
    heads = dict(cal.get("heads") or {})
    heads[fid] = {"pos": st["pos"], "rot": st["pose"]["rot"], "tilt_zero": st["pose"]["tilt_zero"],
                  "pan_range": sign * abs(t.pan_range), "tilt_range": t.tilt_range, "mount": st["mount"],
                  "source": "stand", "stand": name, "date": _today()}
    cal["heads"] = heads
    data["calibration"] = cal
    data["mount"] = {**dict(data.get("mount") or {}), fid: st["mount"]}
    places = dict(data.get("place3d") or {})
    places[fid] = {**dict(places.get(fid) or {"pose": "hung" if st["mount"] == "hung" else "floor"}),
                   "at": st["at"], "face": st["face"]}
    data["place3d"] = places
    show = read_file(Path(app.files.root) / FILE)
    show[name] = {k: v for k, v in st.items() if k != "where"}
    _apply(app, show, data, f"stand applied: {name} -> {fid}")
    app.reload()
    app.calibration.axis.drop(fid)
    return {"ok": True, "head": fid, "stand": name, "warnings": warnings}


def rename_stand(app: Any, old: Any, new: Any) -> dict[str, Any]:
    _locked(app)
    old, new = check_name(old), check_name(new)
    stands = load_stands(app.files.root)
    if old not in stands:
        raise ValueError(f"no stand {old!r}")
    if new in stands:
        raise ValueError(f"a stand {new!r} already exists")
    user = read_file(user_file())
    if old in user:
        user = {new if k == old else k: v for k, v in user.items()}
        write_user(user)
    show = read_file(Path(app.files.root) / FILE)
    data = app.store.read("rig", app.names[0])
    heads = dict((data.get("calibration") or {}).get("heads") or {})
    linked = [f for f, h in heads.items() if isinstance(h, dict) and h.get("stand") == old]
    if linked:
        cal = dict(data["calibration"])
        cal["heads"] = {f: ({**h, "stand": new} if f in linked else h) for f, h in heads.items()}
        data["calibration"] = cal
    _apply(app, {new if k == old else k: v for k, v in show.items()} if old in show else None, data if linked else None,
           f"stand renamed: {old} -> {new}")
    app.reload()
    return {"ok": True, "stand": new}


def delete_stand(app: Any, name: Any) -> dict[str, Any]:
    """Gone from this laptop and the show; heads set from it keep their pose (a copy)."""
    _locked(app)
    name = check_name(name)
    user = read_file(user_file())
    show = read_file(Path(app.files.root) / FILE)
    if name not in user and name not in show:
        raise ValueError(f"no stand {name!r}")
    if name in user:
        del user[name]
        write_user(user)
    if name in show:
        del show[name]
        _put_show(app, show, f"stand deleted: {name}")
    app.reload()
    return {"ok": True}
