"""Tree comparisons for the first supported upstream fixture cases."""

import json
from pathlib import Path

import pytest

from openui_textual.lang.evaluator import Node, evaluate
from openui_textual.lang.parser import parse

FIXTURES = Path(__file__).parent / "fixtures" / "openui-1.0"


def _fixture_tree(node: Node) -> dict[str, object]:
    if node.name == "Stack":
        return {
            "type": node.name,
            "props": {"children": [_fixture_tree(child) for _, child in node.children]},
        }
    assert node.name == "Text"
    return {"type": node.name, "props": {"text": node.args[0]}}


@pytest.mark.parametrize(
    "case",
    ["entry/001-root-statement", "grammar/004-comment-strip", "grammar/005-lex-escapes"],
)
def test_static_program_tree(case: str) -> None:
    directory = FIXTURES / case
    source = (directory / "input.oui").read_text(encoding="utf-8")
    expected = json.loads((directory / "expected.json").read_text(encoding="utf-8"))
    program = parse(source)
    node = evaluate(program.statements)
    assert not program.errors
    assert node is not None
    assert _fixture_tree(node) == expected["root"]
    for end in range(len(source) + 1):
        evaluate(parse(source[:end], partial=True).statements)
    assert parse(source, partial=True) == program
