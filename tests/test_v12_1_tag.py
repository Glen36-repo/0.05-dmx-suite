# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12.1 item 2: Tag from the Seen list - one role list for the dialog and the inputs.yaml check, role optional,
every row type with every role saves, an existing input is re-tagged (no clash), a refused Tag writes nothing."""

import mido
import pytest
import yaml
from test_web import CLAUDE, SHOWS, running  # noqa: F401 - pytest fixture

from dmx_suite.midi.named import CONTINUOUS_ROLES, ROLES, TAG_ROLES

ROWS = {  # row type -> (message, port, row id)
    "drum": (mido.Message("note_on", channel=9, note=77, velocity=100), "TD-25", "TD-25|note|10|77"),
    "fcb_pc": (mido.Message("program_change", channel=0, program=111), "FCB1010", "FCB1010|program_change|1|111"),
    "fcb_note": (mido.Message("note_on", channel=0, note=100, velocity=100), "FCB1010", "FCB1010|note|1|100"),
    "cc": (mido.Message("control_change", channel=0, control=70, value=40), "FCB1010", "FCB1010|control_change|1|70"),
}


def _inputs(root):
    return yaml.safe_load((root / "inputs.yaml").read_text(encoding="utf-8"))


def test_one_role_list():
    assert set(TAG_ROLES) <= set(ROLES)  # never offer a role the save rejects
    assert {"pedal", "button", "fader"} <= set(TAG_ROLES) and "trigger_only" not in TAG_ROLES


def test_view_serves_the_roles(running):
    app, url, root = running
    v = app.seen_view()
    assert v["roles"] == list(TAG_ROLES) and v["cc_roles"] == list(CONTINUOUS_ROLES)


@pytest.mark.parametrize("kind", list(ROWS))
def test_every_row_type_with_every_role_and_none(running, kind):
    app, url, root = running
    msg, port, rid = ROWS[kind]
    app.router.handle_mido(msg, port)
    for i, role in enumerate(["", *TAG_ROLES]):
        if role in CONTINUOUS_ROLES and kind != "cc":
            with pytest.raises(ValueError, match="needs a CC"):
                app.seen_tag(rid, f"{kind} {i}", role)
            continue
        app.seen_tag(rid, f"{kind} {i}", role)
        tag = app.seen.doc["tags"][rid]
        assert tag["name"] == f"{kind} {i}" and tag.get("role", "") == role
    # one input for the row, however many times it was tagged
    iid = app.seen.doc["tags"][rid]["input"]
    assert app.router.inputs.match(msg.type.replace("note_on", "note"), msg.channel + 1,
                                   getattr(msg, "note", getattr(msg, "program", getattr(msg, "control", 0))), port)[0].id == iid


def test_l_fb_b1_pedal_from_the_fault_report(running):
    app, url, root = running
    app.router.handle_mido(mido.Message("program_change", channel=0, program=112), "FCB1010")
    out = app.seen_tag("FCB1010|program_change|1|112", "L FB B1", "pedal")
    assert out["input"] == "l_fb_b1"
    entry = next(d["inputs"]["l_fb_b1"] for d in _inputs(root)["devices"].values() if "l_fb_b1" in (d.get("inputs") or {}))
    assert entry["roles"] == ["pedal"]


def test_an_input_that_already_claims_the_message_is_retagged(running):
    app, url, root = running
    have = app.router.inputs.match("program_change", 1, 3, "FCB1010")
    assert have, "the shipped show names FCB1010 PC 3"
    before = _inputs(root)
    app.router.handle_mido(mido.Message("program_change", channel=0, program=3), "FCB1010")
    out = app.seen_tag("FCB1010|program_change|1|3", "Pedal 3", "pedal")
    assert out["input"] == have[0].id  # no second input clashing with it
    after = _inputs(root)
    n = lambda d: sum(len(v.get("inputs") or {}) for v in d["devices"].values())  # noqa: E731
    assert n(after) == n(before)


def test_bad_role_rejected_and_nothing_written(running):
    app, url, root = running
    app.router.handle_mido(mido.Message("program_change", channel=0, program=113), "FCB1010")
    before = (root / "inputs.yaml").read_text(encoding="utf-8")
    seen_before = dict(app.seen.doc["tags"])
    with pytest.raises(ValueError, match=r"role 'wah' isn't one of .*optional"):
        app.seen_tag("FCB1010|program_change|1|113", "Wah", "wah")
    with pytest.raises(ValueError, match="unknown action"):
        app.seen_tag("FCB1010|program_change|1|113", "Wah", "pedal", action="no_such_action")
    with pytest.raises(ValueError, match="no group"):
        app.seen_tag("FCB1010|program_change|1|113", "Wah", "pedal", group="nope")
    assert (root / "inputs.yaml").read_text(encoding="utf-8") == before
    assert app.seen.doc["tags"] == seen_before
    assert "wah" not in [i.id for i in app.router.inputs.inputs.values()]


def test_bad_role_over_the_api_says_why(running):
    from test_web import call

    app, url, root = running
    app.router.handle_mido(mido.Message("program_change", channel=0, program=114), "FCB1010")
    code, body = call(url + "/api/midi/seen", "POST", {"action": "tag", "id": "FCB1010|program_change|1|114",
                                                        "name": "X", "role": "wah"})
    assert code == 400 and "'wah'" in body["error"] and "optional" in body["error"]


def test_inputs_yaml_check_names_the_role():
    from dmx_suite.fixtures import ConfigError
    from dmx_suite.midi.named import parse_inputs

    with pytest.raises(ConfigError, match=r"role 'wah' isn't one of .* optional"):
        parse_inputs({"devices": {"fcb": {"name": "FCB", "inputs": {"x": {"type": "program_change", "number": 1,
                                                                             "roles": ["wah"]}}}}})


def test_claude_tag_with_a_pedal_role(running):
    from dmx_suite.claude_tools import DmxTools

    app, url, root = running
    app.router.handle_mido(mido.Message("program_change", channel=0, program=115), "FCB1010")
    DmxTools(shows=root, url=url, token=CLAUDE).tag_midi_seen("FCB1010|program_change|1|115",
                                                                                "Bank 2", "pedal")
    assert app.seen.doc["tags"]["FCB1010|program_change|1|115"]["role"] == "pedal"
