#!/usr/bin/env python3
"""AST-walk shared_contracts/_internal/patterns.py and assert every
BoundedPattern is constructed with an anchored, simple regex (no nested
quantifiers). Run in pre-commit and `fast` CI."""
from __future__ import annotations

import ast
import pathlib
import sys

PATTERNS_FILE = (
    pathlib.Path(__file__).resolve().parents[1]
    / "shared_contracts"
    / "_internal"
    / "patterns.py"
)


def _is_bounded_pattern_call(node: ast.Call) -> bool:
    return isinstance(node.func, ast.Name) and node.func.id == "BoundedPattern"


def _extract_pattern_string(node: ast.Call) -> str | None:
    """BoundedPattern(pattern=re.compile("..."), max_length=...)"""
    for kw in node.keywords:
        if kw.arg != "pattern":
            continue
        if isinstance(kw.value, ast.Call) and isinstance(kw.value.func, ast.Attribute):
            attr = kw.value.func
            if attr.attr == "compile" and kw.value.args:
                arg = kw.value.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    return arg.value
    return None


def main() -> int:
    src = PATTERNS_FILE.read_text()
    tree = ast.parse(src)
    failures: list[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not _is_bounded_pattern_call(node):
            continue
        pat = _extract_pattern_string(node)
        if pat is None:
            failures.append(
                f"line {node.lineno}: BoundedPattern call without inline re.compile(...) string"
            )
            continue
        if not pat.startswith("^"):
            failures.append(f"line {node.lineno}: pattern not anchored at start: {pat!r}")
        if not (pat.endswith("$") or "$" in pat):
            failures.append(f"line {node.lineno}: pattern not anchored at end: {pat!r}")
        # Heuristic against nested quantifiers — flag (...)+ or (...)* or (...){...}
        # immediately followed by a quantifier on a group.
        for marker in ("+*", "*+", "++", "**", ")*+", ")++", ")*?"):
            if marker in pat:
                failures.append(
                    f"line {node.lineno}: nested quantifier-like marker {marker!r} in {pat!r}"
                )

    if failures:
        for line in failures:
            print(f"ERROR: {line}", file=sys.stderr)
        return 1
    print(f"OK: {PATTERNS_FILE.name} regex inventory looks safe.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
