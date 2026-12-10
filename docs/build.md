# Build notes

## 1. Foundation

- Set up a Hatchling package, typed source layout, and CI for Python 3.10–3.13.
- Installed the official OpenUI skill locally under `.agents/skills/openui`
  from `thesysdev/skills` at `e900a62473992e070c5e6c5696ee7e2e4c5522eb`.
  From a new checkout, install it with
  `npx skills add thesysdev/skills --skill openui`.
- Pinned the spec and fixtures to OpenUI commit
  `cb7413a67678fe60e15bc679c38d7d163f701c7b`. See the
  [fixture guide](fixtures.md) for the suite layout and comparison rules.

## 2. Library assets

`specs/openui-library.spec.json` and `prompts/system-prompt.txt` come
from the same `openuiLibrary` export. Run these commands from the
checkout root to regenerate them in an isolated temporary directory.

```sh
export_dir=$(mktemp -d)
npm install --prefix "$export_dir" --no-audit --no-fund \
  @openuidev/cli@0.6.4 @openuidev/react-ui@0.20.3
cat > "$export_dir/library.mjs" <<'JS'
export { openuiLibrary } from "@openuidev/react-ui/genui-lib";
JS
"$export_dir/node_modules/.bin/openui" --no-telemetry generate \
  "$export_dir/library.mjs" --export openuiLibrary --no-interactive \
  --out "$export_dir/system-prompt.txt"
cp "$export_dir/system-prompt.txt" prompts/system-prompt.txt
cp "$export_dir/system-prompt.spec.json" specs/openui-library.spec.json
```

The Python package runs without Node. The current preview uses the four
component signatures directly. A LibrarySpec loader will replace that
mapping during grammar and validation work.

## 3. Static replay

Run `openui-textual replay examples/dashboard.oui --cps 60` after the
[development install](../README.md#develop-locally).
The lexer preserves token offsets and newlines. The preview parser handles
literals, arrays, component calls, and references. The evaluator omits
unresolved children, and Textual updates mounted children by source slot
and component type. Tests cover partial strings, forward references,
insertion order, and the identity of an existing widget.

Replay currently reparses the accumulated source on each chunk. Its
coverage is limited to a static dashboard. The program runner compares
trees for three upstream cases. Schema validation, state, actions, tools,
and the full streaming rules are future stages.

### Verification

Run `ruff check .`, `mypy src tests`, and `python -m pytest` in the
development environment. All eight tests passed on Python 3.10 and 3.13,
including a headless dashboard replay. Use `python -m build` or `uv build`
to produce the source distribution and wheel under `dist/`. Test the
wheel by installing it into a fresh virtual environment and running
`openui-textual check examples/dashboard.oui` from the checkout.

## 4. Continue implementation

1. Add a LibrarySpec loader and expand grammar coverage with fixtures.
   Implement statement boundary handling, fences, and structured errors.
2. Cache completed statements and reconcile the pending tail using the
   streaming rules. Extend prefix checks across the upstream suite.
3. Add stable keys for dynamic children, native interactive widgets, and
   the reactive runtime. Keep effects in the host and add interaction tests.
4. Build live chat and the submission demo after the offline replay and
   conformance checks are stable.

See [open questions](../OPEN_QUESTIONS.md) for decisions that still need
verification.
