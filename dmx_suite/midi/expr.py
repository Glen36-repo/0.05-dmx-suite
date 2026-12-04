"""v21: the small arithmetic language device profile helpers use to work out MIDI numbers.

    pc: "(bank - 1) * 3 + slot"

Whole numbers only: the helper's field names, integer constants, + - * / // % and brackets, unary minus.
`/` is whole-number division (rounded down), the same as `//`. Anything else (calls, attributes, other names,
decimals, comparisons) is refused when the profile loads, so a shared profile file can't run code.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping

from ..fixtures import ConfigError

_BIN = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)
_UNARY = (ast.USub, ast.UAdd)
MAX_LEN = 200


class Expr:
    """A checked expression over `names`. `eval(values)` gives a whole number."""

    def __init__(self, text: object, names: set[str] | frozenset[str], what: str) -> None:
        if isinstance(text, bool) or not isinstance(text, (int, str)):
            raise ConfigError(f"{what}: must be a whole number or a formula like \"(bank - 1) * 3 + slot\"")
        self.text = str(text).strip()
        if not self.text or len(self.text) > MAX_LEN:
            raise ConfigError(f"{what}: formula is empty or longer than {MAX_LEN} characters")
        try:
            tree = ast.parse(self.text, mode="eval")
        except SyntaxError as e:
            raise ConfigError(f"{what}: can't read the formula {self.text!r}") from e
        self.names = frozenset(names)
        self._check(tree.body, what)
        self._tree = tree.body

    def _check(self, n: ast.AST, what: str) -> None:
        if isinstance(n, ast.BinOp) and isinstance(n.op, _BIN):
            self._check(n.left, what)
            self._check(n.right, what)
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, _UNARY):
            self._check(n.operand, what)
        elif isinstance(n, ast.Constant) and isinstance(n.value, int) and not isinstance(n.value, bool):
            pass
        elif isinstance(n, ast.Name):
            if n.id not in self.names:
                have = ", ".join(sorted(self.names)) or "none"
                raise ConfigError(f"{what}: {n.id!r} isn't one of the fields ({have})")
        else:
            raise ConfigError(f"{what}: only whole numbers, field names, + - * / % and brackets are allowed "
                              f"in {self.text!r}")

    def eval(self, values: Mapping[str, int]) -> int:
        return _ev(self._tree, values)

    def __repr__(self) -> str:
        return f"Expr({self.text!r})"


def _ev(n: ast.AST, v: Mapping[str, int]) -> int:
    if isinstance(n, ast.Constant):
        assert isinstance(n.value, int)
        return n.value
    if isinstance(n, ast.Name):
        return int(v[n.id])
    if isinstance(n, ast.UnaryOp):
        x = _ev(n.operand, v)
        return -x if isinstance(n.op, ast.USub) else x
    assert isinstance(n, ast.BinOp)
    a, b = _ev(n.left, v), _ev(n.right, v)
    if isinstance(n.op, ast.Add):
        return a + b
    if isinstance(n.op, ast.Sub):
        return a - b
    if isinstance(n.op, ast.Mult):
        return a * b
    if b == 0:
        raise ConfigError("formula divides by zero")
    if isinstance(n.op, ast.Mod):
        return a % b
    return a // b  # / and // are both whole-number division
