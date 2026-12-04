"""v21: device profiles: how a piece of MIDI gear is addressed, as data (not locked to one band's rig).

    id: line6_hx_stomp
    name: Line 6 HX Stomp
    maker: Line 6
    channel: 1                        # the gear's default receive channel
    confirmed: "04/12/2026 on the unit: 02C -> PC 5"     # empty: "check against your manual"
    helpers:
      preset:
        name: Preset
        fields: {bank: 1-42, slot: [A, B, C]}     # a range (whole number) or a list (its 0-based index)
        pc: "(bank - 1) * 3 + slot"
        label: "{bank:02}{slot}"                   # how a stored message reads ("02C")
      snapshot: {name: Snapshot, fields: {n: 1-3}, cc: 69, value: "n - 1"}

A helper makes one message: an optional bank select first (`bank: {msb: <expr>, lsb: <expr>}` -> CC0 / CC32),
then one of `pc: <expr>`, `cc: <expr>` + `value: <expr>`, or `note: <expr>` + `value: <expr>` (velocity).
Formulas use `midi/expr.py` (whole numbers, the helper's fields, + - * / %).

Built-in profiles ship in `dmx_suite/profiles/` (read-only). User profiles live in the app data folder
(`profiles/`), so they work in every show; a show also carries copies of the user profiles its gear uses in its
own `profiles/` folder, so it still works opened on another laptop. Lookup: built-in, then this laptop's, then
the show's copy.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ..fixtures import ConfigError
from ..versions import read_doc
from .expr import Expr

BUILTIN_DIR = Path(__file__).resolve().parent.parent / "profiles"
ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_RANGE = re.compile(r"^\s*(-?\d+)\s*-\s*(-?\d+)\s*$")
FIELD = re.compile(r"^[a-z_][a-z0-9_]{0,31}$")
_LABEL = re.compile(r"\{(\w+)(?::(0?\d))?\}")
GENERIC = "generic"


@dataclass(frozen=True)
class Field:
    name: str
    lo: int = 0
    hi: int = 127
    choices: tuple[str, ...] = ()  # a list field: the value is a name, the formula sees its 0-based index

    def spec(self) -> Any:
        return list(self.choices) if self.choices else f"{self.lo}-{self.hi}"

    def number(self, v: Any, what: str) -> int:
        if self.choices:
            s = str(v).strip()
            for i, c in enumerate(self.choices):
                if s.lower() == c.lower():
                    return i
            raise ConfigError(f"{what}: {self.name} must be one of {', '.join(self.choices)}")
        if isinstance(v, bool):
            raise ConfigError(f"{what}: {self.name} must be a whole number {self.lo}-{self.hi}")
        try:
            n = int(v)
        except (TypeError, ValueError) as e:
            raise ConfigError(f"{what}: {self.name} must be a whole number {self.lo}-{self.hi}") from e
        if not self.lo <= n <= self.hi or (isinstance(v, float) and v != n):
            raise ConfigError(f"{what}: {self.name} must be a whole number {self.lo}-{self.hi}")
        return n


def _field(name: str, spec: Any, what: str) -> Field:
    if not FIELD.match(name):
        raise ConfigError(f"{what}: field name {name!r}: use lower case letters, digits and _ (not starting with a digit)")
    if isinstance(spec, list):
        ch = tuple(str(x) for x in spec)
        if not ch or len(set(c.lower() for c in ch)) != len(ch) or len(ch) > 128:
            raise ConfigError(f"{what}: field {name}: a list needs 1-128 different names")
        return Field(name, 0, len(ch) - 1, ch)
    m = _RANGE.match(str(spec)) if isinstance(spec, (str, int)) and not isinstance(spec, bool) else None
    if m is None:
        raise ConfigError(f"{what}: field {name}: give a range like 1-42 or a list like [A, B, C]")
    lo, hi = int(m.group(1)), int(m.group(2))
    if lo > hi or hi - lo > 16383:
        raise ConfigError(f"{what}: field {name}: range {lo}-{hi} is the wrong way round or too big")
    return Field(name, lo, hi)


@dataclass(frozen=True)
class Helper:
    id: str
    name: str
    fields: tuple[Field, ...]
    kind: str  # pc | cc | note
    number: Expr
    value: Expr | None = None
    msb: Expr | None = None
    lsb: Expr | None = None
    label: str = ""

    def field(self, name: str) -> Field:
        for f in self.fields:
            if f.name == name:
                return f
        raise ConfigError(f"helper {self.id}: no field {name!r}")

    def make(self, values: Any, what: str = "") -> list[dict[str, Any]]:
        """The message's parts (no port / channel: those come from the gear) for these field values."""
        what = what or f"helper {self.id}"
        if not isinstance(values, dict):
            raise ConfigError(f"{what}: fields must be a mapping like {{bank: 2, slot: C}}")
        bad = set(values) - {f.name for f in self.fields}
        if bad:
            raise ConfigError(f"{what}: unknown fields {sorted(bad)} (helper {self.id} has "
                              f"{', '.join(f.name for f in self.fields)})")
        missing = [f.name for f in self.fields if f.name not in values]
        if missing:
            raise ConfigError(f"{what}: needs {', '.join(missing)}")
        nums = {f.name: f.number(values[f.name], what) for f in self.fields}

        def num(e: Expr, label: str) -> int:
            n = e.eval(nums)
            if not 0 <= n <= 127:
                raise ConfigError(f"{what}: {label} works out to {n}; MIDI needs 0-127")
            return n

        out: list[dict[str, Any]] = []
        if self.msb is not None:
            out.append({"type": "cc", "number": 0, "value": num(self.msb, "bank select (CC0)"), "off": None})
        if self.lsb is not None:
            out.append({"type": "cc", "number": 32, "value": num(self.lsb, "bank select (CC32)"), "off": None})
        if self.kind == "pc":
            out.append({"type": "pc", "number": num(self.number, "the program change")})
        else:
            assert self.value is not None
            p: dict[str, Any] = {"type": self.kind, "number": num(self.number, f"the {self.kind} number"),
                                 "value": num(self.value, "the value")}
            if self.kind == "cc":
                p["off"] = None  # a stored cc is a one-shot (no off value at let go)
            out.append(p)
        return out

    def describe(self, values: Any) -> str:
        """How a stored message reads, e.g. "02C" (the helper's label), else "bank 2, slot C"."""
        if not isinstance(values, dict):
            return self.name
        if self.label:
            def sub(m: re.Match[str]) -> str:
                v = values.get(m.group(1), "")
                if m.group(2) and not isinstance(v, bool):
                    try:
                        return f"{int(v):0{int(m.group(2))}d}"
                    except (TypeError, ValueError):
                        pass
                return str(v)
            return _LABEL.sub(sub, self.label)
        return ", ".join(f"{f.name} {values.get(f.name, '?')}" for f in self.fields)

    def info(self) -> dict[str, Any]:
        d: dict[str, Any] = {"id": self.id, "name": self.name, "fields": {f.name: f.spec() for f in self.fields},
                             self.kind: self.number.text}
        if self.value is not None:
            d["value"] = self.value.text
        if self.msb is not None or self.lsb is not None:
            d["bank"] = {k: e.text for k, e in (("msb", self.msb), ("lsb", self.lsb)) if e is not None}
        if self.label:
            d["label"] = self.label
        return d


def _helper(hid: str, d: Any, what: str) -> Helper:
    w = f"{what} helper {hid}"
    if not ID.match(str(hid)):
        raise ConfigError(f"{w}: use lower case letters, digits, _ or -")
    if not isinstance(d, dict):
        raise ConfigError(f"{w}: needs fields and pc / cc / note")
    bad = set(d) - {"name", "fields", "pc", "cc", "note", "value", "bank", "label"}
    if bad:
        raise ConfigError(f"{w}: unknown keys {sorted(bad)}")
    fields = tuple(_field(str(k), v, w) for k, v in (d.get("fields") or {}).items())
    names = {f.name for f in fields}
    kinds = [k for k in ("pc", "cc", "note") if k in d]
    if len(kinds) != 1:
        raise ConfigError(f"{w}: give one of pc, cc or note")
    kind = kinds[0]
    value = None
    if kind in ("cc", "note"):
        if "value" not in d:
            raise ConfigError(f"{w}: a {kind} helper needs value (the {'velocity' if kind == 'note' else 'cc value'})")
        value = Expr(d["value"], names, f"{w} value")
    elif "value" in d:
        raise ConfigError(f"{w}: a pc has no value")
    bank = d.get("bank") or {}
    if not isinstance(bank, dict) or set(bank) - {"msb", "lsb"}:
        raise ConfigError(f"{w}: bank takes msb (CC0) and / or lsb (CC32)")
    msb = Expr(bank["msb"], names, f"{w} bank msb") if "msb" in bank else None
    lsb = Expr(bank["lsb"], names, f"{w} bank lsb") if "lsb" in bank else None
    return Helper(str(hid), str(d.get("name") or hid), fields, kind, Expr(d[kind], names, f"{w} {kind}"), value,
                  msb, lsb, str(d.get("label") or ""))


@dataclass
class Profile:
    id: str
    name: str
    maker: str = ""
    channel: int = 1
    confirmed: str = ""
    helpers: dict[str, Helper] = field(default_factory=dict)
    source: str = "builtin"  # builtin | user | show
    path: Path | None = None

    def helper(self, hid: str) -> Helper:
        if hid not in self.helpers:
            raise ConfigError(f"profile {self.id} has no helper {hid!r} (has {', '.join(self.helpers) or 'none'})")
        return self.helpers[hid]

    def info(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "maker": self.maker, "channel": self.channel,
                "confirmed": self.confirmed, "check": not self.confirmed, "source": self.source,
                "read_only": self.source == "builtin", "helpers": [h.info() for h in self.helpers.values()]}


def parse_profile(d: Any, where: str = "profile", source: str = "user") -> Profile:
    if not isinstance(d, dict):
        raise ConfigError(f"{where}: expected a mapping")
    bad = set(d) - {"id", "name", "maker", "channel", "confirmed", "helpers"}
    if bad:
        raise ConfigError(f"{where}: unknown keys {sorted(bad)}")
    pid = str(d.get("id") or "")
    if not ID.match(pid):
        raise ConfigError(f"{where}: id must be lower case letters, digits, _ or - (up to 40)")
    ch = d.get("channel", 1)
    if isinstance(ch, bool) or not isinstance(ch, int) or not 1 <= ch <= 16:
        raise ConfigError(f"{where}: channel must be 1-16")
    helpers = d.get("helpers") or {}
    if not isinstance(helpers, dict):
        raise ConfigError(f"{where}: helpers must be a mapping")
    hs = {str(k): _helper(str(k), v, f"{where}") for k, v in helpers.items()}
    return Profile(pid, str(d.get("name") or pid), str(d.get("maker") or ""), ch, str(d.get("confirmed") or ""),
                   hs, source)


def user_dir() -> Path:
    from ..paths import data_dir

    return data_dir() / "profiles"


def _load_dir(folder: Path, source: str, out: dict[str, Profile], problems: list[str]) -> None:
    if not folder.is_dir():
        return
    for p in sorted(folder.glob("*.yaml")):
        try:
            prof = parse_profile(read_doc(p, "device_profile"), f"profiles/{p.name}", source)
        except (ConfigError, OSError, yaml.YAMLError) as e:
            problems.append(f"{'built-in ' if source == 'builtin' else ''}profiles/{p.name}: {e}")
            continue
        if prof.id != p.stem:
            problems.append(f"profiles/{p.name}: id {prof.id!r} doesn't match the file name")
            continue
        prof.path = p
        out.setdefault(prof.id, prof)  # the first source wins: built-in, then this laptop, then the show


@dataclass
class Profiles:
    by_id: dict[str, Profile] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    def get(self, pid: str | None) -> Profile:
        p = self.by_id.get(pid or GENERIC)
        if p is None:
            raise ConfigError(f"no device profile {pid!r}")
        return p

    def __contains__(self, pid: object) -> bool:
        return pid in self.by_id


def load_profiles(show_root: Path | None = None, user: Path | None = None) -> Profiles:
    out: dict[str, Profile] = {}
    problems: list[str] = []
    _load_dir(BUILTIN_DIR, "builtin", out, problems)
    _load_dir(user if user is not None else user_dir(), "user", out, problems)
    if show_root is not None:
        _load_dir(Path(show_root) / "profiles", "show", out, problems)
    return Profiles(out, problems)
