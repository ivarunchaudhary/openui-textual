from pathlib import Path

import pytest

from openui_textual.cli import main
from openui_textual.lang.library import Library


def test_default_library_is_packaged_and_uses_schema_order() -> None:
    library = Library.default()
    assert library.root == "Stack"
    assert [prop.name for prop in library.components["Card"].props][:3] == [
        "children",
        "variant",
        "direction",
    ]


def test_check_reports_bad_prop_and_keeps_valid_sibling(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "program.oui"
    path.write_text('root = Stack([TextContent("visible"), bad])\nbad = TextContent(7)')
    assert main(["check", str(path), "--json"]) == 1
    output = capsys.readouterr().out
    assert '"path": "/text"' in output
    assert '"statementId": "bad"' in output
    assert '"text": "visible"' in output
