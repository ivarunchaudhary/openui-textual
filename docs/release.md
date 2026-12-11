# Release and buildathon handoff

## Local verification

```sh
uv sync --extra dev
uv run ruff check .
uv run mypy src tests examples
uv run pytest
uv build
python3 -m venv /tmp/openui-release-check
/tmp/openui-release-check/bin/pip install dist/openui_textual-0.1.0a1-py3-none-any.whl
/tmp/openui-release-check/bin/openui-textual check dashboard
/tmp/openui-release-check/bin/openui-textual replay tickets
```

The wheel and source distribution are under `dist/`. The
[captioned demo video](media/buildathon-demo.mp4) captures the offline
dashboard stream, queue selection, form submission, and table refresh.
The [dashboard GIF](media/dashboard.gif) shows the metric cards streaming in
and the Services tab. The [ticket desk GIF](media/tickets.gif) shows queue
filtering, the priority chart, and a successful ticket submission.

With Cairo and the capture font installed, regenerate both GIFs from the
repository root. The script uses Menlo on macOS and DejaVu Sans Mono elsewhere.

```sh
uv run --with cairosvg --with pillow python docs/media/record.py
```

## Demo sequence

Replay the dashboard at 60 characters per second. In the tickets replay,
select **Closed tickets**, open **Priority mix**, return to **Open tickets**,
and submit `Add export retry`. The new row appears in the queue after the
mutation succeeds. The capture uses local tools and the actual Textual
screens, so it can be reproduced without a model account.

## Submission copy

**OpenUI Textual** · Renderer track

Stream OpenUI Lang into a native Python terminal. Replay a dashboard without
an API key, then filter a ticket queue and create a ticket using reactive forms
and local tools.

Install from the checkout with `python -m pip install .`. Try
`openui-textual replay dashboard` or `openui-textual replay tickets`.

## Publish to PyPI

The PyPI project uses a [GitHub Actions Trusted Publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
for `ivarunchaudhary/openui-textual`, workflow `publish.yml`, and environment
`pypi`. On `main`, set the release version in `pyproject.toml` and update the
lockfile if the version changed. After CI passes, run the **Publish to PyPI**
workflow from GitHub Actions. The workflow checks both archives and validates
the bundled demos from an installed wheel before uploading.

Verify the alpha from PyPI in a fresh virtual environment with
`python -m pip install 'openui-textual==0.1.0a1'` and
`openui-textual check dashboard`.
