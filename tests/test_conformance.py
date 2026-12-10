"""Compare the supported program checkpoints against pinned OpenUI fixtures."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from openui_textual.lang import Event, Fetch, Runtime, Stream
from openui_textual.lang.editing import merge_statements, serialize_tree
from openui_textual.lang.evaluator import analyze, as_value, summarize
from openui_textual.lang.forms import validate_field
from openui_textual.lang.library import Library
from openui_textual.lang.parser import parse
from openui_textual.lang.values import to_data

FIXTURES = Path(__file__).parent / "fixtures" / "openui-1.0"
LIBRARY = Library.from_spec_file(FIXTURES / "library.json")
CASES = sorted(path.parent.relative_to(FIXTURES) for path in FIXTURES.glob("*/*/expected.json"))


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _chunks(case: Path) -> list[str]:
    if (case / "chunks.json").exists():
        chunks: list[str] = _read_json(case / "chunks.json")
        return chunks
    return [(case / "input.oui").read_text(encoding="utf-8")]


def _compare_errors(actual: list[dict[str, str]], expected: list[dict[str, str]]) -> None:
    remaining = Counter((issue["code"], issue.get("statementId")) for issue in actual)
    precise = (issue for issue in expected if "statementId" in issue)
    generic = (issue for issue in expected if "statementId" not in issue)
    for issue in precise:
        key = issue["code"], issue["statementId"]
        assert remaining[key] > 0, (issue, actual)
        remaining[key] -= 1
    for issue in generic:
        match = next((key for key in remaining if key[0] == issue["code"] and remaining[key]), None)
        assert match is not None, (issue, actual)
        remaining[match] -= 1
    assert not +remaining


@pytest.mark.parametrize("case", [str(case) for case in CASES])
def test_program_checkpoint(case: str) -> None:
    directory = FIXTURES / case
    chunks = _chunks(directory)
    expected = _read_json(directory / "expected.json")
    stream = Stream()
    for chunk in chunks:
        analyze(stream.push(chunk), LIBRARY, partial=True)
    source = "".join(chunks)
    parsed = stream.push("", is_last=True)
    assert parsed == parse(source)
    if (patch := directory / "patch.oui").exists():
        parsed = merge_statements(source, patch.read_text(encoding="utf-8"))
        assert list(parsed.statements) == expected["statements"]
    functions = (
        {"Upper": lambda args: str(args["text"]).upper()}
        if "function-registered" in case or "function-literal-args" in case
        else {}
    )
    result = analyze(parsed, LIBRARY, functions=functions)
    snapshot = summarize(parsed, result)
    for field in ("root", "incomplete", "state"):
        if field in expected:
            assert snapshot[field] == expected[field], field
    assert result.unresolved == set(expected["unresolved"])
    assert result.orphans == set(expected["orphans"])

    issues = [issue.as_dict() for issue in result.errors]
    _compare_errors(issues, expected["errors"])
    if "roundtrip" in case:
        assert result.root is not None
        serialized = serialize_tree(result.root, LIBRARY)
        assert to_data(analyze(parse(serialized), LIBRARY).root) == snapshot["root"]
    for shape in expected.get("errorObjects", []):
        assert any(all(issue.get(key) == value for key, value in shape.items()) for issue in issues)


@pytest.mark.parametrize("case", [str(case) for case in CASES])
def test_every_program_prefix_parses(case: str) -> None:
    source = "".join(_chunks(FIXTURES / case))
    stream = Stream()
    for end in range(len(source) + 1):
        parsed = stream.push(source[max(0, end - 1) : end])
        assert parsed == parse(source[:end], partial=True), end
        assert all(error.code != "parse-exception" for error in parsed.errors)


def test_pending_redefinition_waits_for_intrinsic_closing() -> None:
    source = 'root = Text("first")\nroot = Text("second'
    assert (
        analyze(parse(source, partial=True), LIBRARY, partial=True).root
        == analyze(parse('root = Text("first")'), LIBRARY).root
    )
    assert (
        analyze(parse(source), LIBRARY).root
        == analyze(parse('root = Text("second")'), LIBRARY).root
    )


INTERACTIONS = sorted(FIXTURES.glob("*/*/interactions.json"))


@pytest.mark.parametrize("fixture", INTERACTIONS, ids=lambda path: path.parent.name)
def test_interaction_checkpoint(fixture: Path) -> None:
    case = _read_json(fixture)
    responses = {
        record["tool"]: record["result"] for record in case["interactions"] if "tool" in record
    }
    expected = case["expected"]
    runtime = Runtime(LIBRARY)
    runtime.set_program(parse("".join(_chunks(fixture.parent))))
    events: list[dict[str, object]] = []
    calls: list[dict[str, object]] = []

    def deliver(effects: tuple[object, ...]) -> None:
        for effect in effects:
            if isinstance(effect, Event):
                events.append(effect.as_dict())
            elif isinstance(effect, Fetch):
                if effect.tool in responses:
                    calls.append({"tool": effect.tool, "args": to_data(effect.args)})
                    deliver(runtime.complete(effect.id, responses[effect.tool]))
                else:
                    deliver(runtime.complete(effect.id, error="Tool not found", missing=True))

    deliver(runtime.stream_ended())
    for interaction in case["interactions"]:
        if "click" in interaction:
            deliver(runtime.click(interaction["click"]))
        elif "type" in interaction:
            key, value = interaction["type"]
            deliver(runtime.type(key, value))
    assert len(events) == len(expected["events"])
    for actual, fields in zip(events, expected["events"]):
        assert {key: actual[key] for key in fields} == fields
    if "state" in expected:
        assert to_data(runtime.evaluate().state) == expected["state"]
    if "toolCalls" in expected:
        assert calls == expected["toolCalls"]


def test_validation_checkpoint() -> None:
    for case in _read_json(FIXTURES / "state/005-validation-rules/validation.json")["cases"]:
        rules = {key: as_value(value) for key, value in case["rules"].items()}
        assert (validate_field(as_value(case["value"]), rules) is None) == case["valid"], case


def test_stream_waits_for_a_split_comment_before_ternary() -> None:
    stream = Stream()
    chunks = ["root = true\n/", "/ comment\n", ' ? Text("Yes") : Text("No")']
    for index, chunk in enumerate(chunks):
        assert stream.push(chunk) == parse("".join(chunks[: index + 1]), partial=True)
    assert stream.push("", is_last=True) == parse("".join(chunks))
