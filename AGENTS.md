# Repository Guidelines

## Project Structure

- [project.md](project.md) defines the scope for `openui-textual`, a Python library that streams OpenUI Lang into native Textual widgets. This workspace is at the planning stage. The paths and commands below describe the intended scaffold.
- Keep the parser, evaluator, and reactive runtime in `src/openui_textual/lang/`. Keep Textual imports in the UI layer. The runtime returns effects for the host to execute.
- Put widget factories and streaming tree updates in `src/openui_textual/ui/`, CLI commands in `cli.py`, and the OpenAI-compatible client in `llm/`. Store the exported library schema in `specs/`, the system prompt in `prompts/`, and runnable demos in `examples/`.

## Build and Development

Once the package and development tools are set up, run these commands from the repository root.

| Command | Purpose |
| --- | --- |
| `python -m pip install -e .` | Install the package and CLI for local development. |
| `python -m build` | Build the Hatchling wheel and source distribution. |
| `openui-textual replay examples/dashboard.oui` | Smoke-test streaming without an API key. |
| `openui-textual check examples/dashboard.oui` | Validate an example and report structured errors. |
| `ruff check .` and `mypy --strict src` | Check lint and types before opening a PR. |

## Coding Style

- Target Python 3.10+, use four-space indentation, and fully type function signatures. Use `snake_case` for modules and functions and `PascalCase` for classes.
- Follow upstream `spec/language.md` for language semantics. Patch widgets by stable identity to preserve focus and typed input during streaming.

## Testing

- Use pytest and name test modules `test_*.py`. Run `python -m pytest` for the full suite or `python -m pytest tests/test_conformance.py` for conformance.
- Add tests alongside language changes. Aim to pass every upstream program and interaction fixture. Verify that every stream prefix parses and the final result matches a one-shot parse.
- Use fake tool providers and recorded streams. Capture mid-stream and final Textual snapshots for the examples. Preserve upstream fixture licensing and attribution.

## Commits and Pull Requests

- Keep commits small with clear, imperative subjects such as `Preserve input focus during streaming`.
- Describe the behavior changed, list checks run, link the issue when available, and attach a terminal capture for visible UI changes.
