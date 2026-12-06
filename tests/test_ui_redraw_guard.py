# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""#71: a timed or state-driven redraw must never replace a control that's in use. Every function run from
setInterval / onState (and the functions those call by name) in web/static/js/views that calls replaceChildren must
also check busy(...) or put options with setOptions(...) - or say why it's safe with a `// redraw-ok: <why>` comment
(nothing in it can be focused or open). Also unit-checks dom.js setOptions / busy in a real browser."""

import re
from pathlib import Path

import pytest

VIEWS = Path(__file__).resolve().parents[1] / "dmx_suite" / "web" / "static" / "js" / "views"
TIMED = re.compile(r"(?:setInterval|onState)\(\s*(?:\(\)\s*=>\s*)?(?:\(?[^;]*?\b)?([A-Za-z_]\w*)\s*(?:\)|\(|,)")


def _body(src: str, name: str) -> str | None:
    m = re.search(rf"(?:async\s+)?function\s+{name}\s*\([^)]*\)\s*\{{", src)
    if not m:
        return None
    i, depth = m.end(), 1
    while depth and i < len(src):
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        i += 1
    return src[m.end():i]


def _timed_functions(src: str) -> set[str]:
    out: set[str] = set()
    for m in re.finditer(r"(?:setInterval|onState)\(([^;]*?)(?:,\s*\d+\s*\)|\)\s*;)", src):
        arg = m.group(1)
        out |= set(re.findall(r"(?<![.\w$])([A-Za-z_]\w*)\s*\(", arg)) | set(re.findall(r"^\s*([A-Za-z_]\w*)\s*$", arg))
    return {n for n in out if _body(src, n) is not None}


HANDLER = re.compile(r"\bon[a-z]+\s*[:=]\s*(?:async\s*)?(?:\([^()]*\)|\w+)\s*=>")


def _no_handlers(body: str) -> str:
    """The body without event-handler functions (`onclick: () => ...`): what a click runs isn't a timed redraw."""
    out, i = [], 0
    for m in HANDLER.finditer(body):
        if m.start() < i:
            continue
        out.append(body[i:m.start()])
        j, depth = m.end(), 0
        while j < len(body):
            c = body[j]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif c in ",;" and depth == 0:
                break
            j += 1
        i = j
    out.append(body[i:])
    return "".join(out)


def _reachable(src: str, start: set[str]) -> set[str]:
    seen, todo = set(), list(start)
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        body = _no_handlers(_body(src, n) or "")
        todo += [c for c in re.findall(r"(?<![.\w$])([A-Za-z_]\w*)\s*\(", body) if c not in seen and _body(src, c) is not None]
    return seen


def offenders() -> list[str]:
    bad = []
    for f in sorted(VIEWS.glob("*.js")):
        src = f.read_text(encoding="utf-8")
        for n in sorted(_reachable(src, _timed_functions(src))):
            body = _no_handlers(_body(src, n) or "")
            if "replaceChildren(" in body and not re.search(r"\bbusy\(|\bsetOptions\(|redraw-ok:", body):
                bad.append(f"{f.name}: {n}()")
    return bad


def test_timed_redraws_are_guarded():
    assert offenders() == []


def test_the_check_finds_an_unguarded_redraw(tmp_path, monkeypatch):
    (tmp_path / "x.js").write_text("function draw() { $('#a').replaceChildren(el('select')); }\n"
                                   "export function init() { setInterval(draw, 1000); }\n")
    monkeypatch.setattr(__import__(__name__), "VIEWS", tmp_path)
    assert offenders() == ["x.js: draw()"]


pw = pytest.importorskip("playwright.sync_api")
from test_ui import browser, go, ui  # noqa: E402,F401 - pytest fixtures


def test_set_options_writes_nothing_when_unchanged(ui):
    page, app, root, errors = ui
    go(page, "live")
    r = page.evaluate("""async () => {
      const { setOptions, busy } = await import('/static/js/dom.js');
      const s = document.createElement('select'); document.body.append(s);
      const first = setOptions(s, [['a', 'A'], ['b', 'B']], 'b');
      const kids = [...s.options];
      let writes = 0;
      new MutationObserver((m) => { writes += m.length; }).observe(s,
        { childList: true, subtree: true, attributes: true, characterData: true });
      const again = setOptions(s, [['a', 'A'], ['b', 'B']], 'b');
      await new Promise((r) => setTimeout(r, 0));
      const same = [...s.options].every((o, i) => o === kids[i]);
      s.focus();
      const whileBusy = setOptions(s, [['c', 'C']], 'c');
      const isBusy = busy(document.body);
      s.blur();
      const changed = setOptions(s, [['a', 'A'], ['c', 'C']], 'c');
      return { first, again, writes, same, whileBusy, isBusy, value: s.value, n: s.options.length, changed };
    }""")
    assert r["first"] and not r["again"] and r["writes"] == 0 and r["same"]
    assert not r["whileBusy"] and r["isBusy"]
    assert r["changed"] and r["value"] == "c" and r["n"] == 2
    assert not errors
