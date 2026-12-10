# openui-textual

Stream OpenUI Lang into native terminal widgets with Python and Textual.

## Try the static replay

After installing from this checkout, run:

```sh
openui-textual replay examples/dashboard.oui --cps 60
openui-textual check examples/dashboard.oui
```

The dashboard builds as the recorded program streams. Press `q` to exit. This
preview supports `Stack`, `Card`, `CardHeader`, and `TextContent` with forward
references. Replay runs offline without an API key. The checker covers the
supported syntax. Full schema validation and interactive components are in
development.

## Develop locally

Use Python 3.10 or later. From the project directory:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
ruff check .
mypy src tests
python -m pytest
python -m build
```

See the [build notes](docs/build.md) for implementation checkpoints,
[fixture guide](docs/fixtures.md) for conformance work, and
[project brief](project.md) for the buildathon plan.

The upstream OpenUI fixtures and generated library assets are provided under
the [OpenUI MIT license](LICENSE-openui).
