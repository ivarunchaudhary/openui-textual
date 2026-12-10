"""Compare the supported program checkpoints against pinned OpenUI fixtures."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from openui_textual.lang.evaluator import analyze, summarize
from openui_textual.lang.library import Library
from openui_textual.lang.parser import parse

FIXTURES = Path(__file__).parent / "fixtures" / "openui-1.0"
LIBRARY = Library.from_spec_file(FIXTURES / "library.json")
STABLE_AREAS = {"entry", "grammar", "streaming"}
SUPPORTED = {
    "errors": {"001", "002", "003", "005", "006", "007", "008", "009", "010", "012", "013"},
    "evaluation": {"003", "004", "005", "006", "011", "012"},
    "state": {"001"},
}
CASES = sorted(path.parent.relative_to(FIXTURES) for path in FIXTURES.glob("*/*/expected.json"))


def _supported(case: Path) -> bool:
    return case.parts[0] in STABLE_AREAS or case.name[:3] in SUPPORTED.get(case.parts[0], set())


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


@pytest.mark.parametrize("case", [str(case) for case in CASES if _supported(case)])
def test_program_checkpoint(case: str) -> None:
    directory = FIXTURES / case
    chunks = _chunks(directory)
    expected = _read_json(directory / "expected.json")
    source = ""
    for chunk in chunks:
        source += chunk
        analyze(parse(source, partial=True), LIBRARY, partial=True)

    parsed = parse(source)
    result = analyze(parsed, LIBRARY)
    snapshot = summarize(parsed, result)
    for field in ("root", "incomplete", "state"):
        if field in expected:
            assert snapshot[field] == expected[field], field
    assert result.unresolved == set(expected["unresolved"])
    assert result.orphans == set(expected["orphans"])

    issues = [issue.as_dict() for issue in result.errors]
    _compare_errors(issues, expected["errors"])
    for shape in expected.get("errorObjects", []):
        assert any(all(issue.get(key) == value for key, value in shape.items()) for issue in issues)


@pytest.mark.parametrize("case", [str(case) for case in CASES])
def test_every_program_prefix_parses(case: str) -> None:
    source = "".join(_chunks(FIXTURES / case))
    for end in range(len(source) + 1):
        parsed = parse(source[:end], partial=True)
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
