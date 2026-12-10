# OpenUI fixture guide

The fixtures in `tests/fixtures/openui-1.0/` are copied unchanged from
OpenUI commit `cb7413a67678fe60e15bc679c38d7d163f701c7b`. The upstream
license is at [LICENSE-openui](../LICENSE-openui). The pinned inventory is
58 program cases, one standalone validation case, and 12 interaction
files attached to program cases.

- `library.json` defines the test components. Property order in each
  `schema.$defs` entry determines positional arguments. The fixture
  library's component signatures identify two-way bindings.
- Each program case has `input.oui` or `chunks.json` and
  `expected.json`. Compare the evaluated tree and optional state.
  Compare errors as a multiset and unresolved names and orphans as sets.
  For chunked cases, also compare the finalized result with a one-shot parse.
- `patch.oui` adds an edit whose merged program and statement order are
  compared. `validation.json` supplies rule/value pairs and expected
  outcomes.
- `interactions.json` sets tool results and replays clicks and typing.
  Compare ordered host events, final state, and any expected tool calls.
  Use fake tools so the suite stays offline.

Run `python -m pytest tests/test_conformance.py` to compare 36 program
checkpoints and exercise every character prefix of all 58 program inputs.
The adapter checks final trees, errors, state, unresolved names, orphans,
and completion metadata. Add edit patches, tree serialization, validation
rules, and interaction playback as those features land. Follow the
[upstream fixture guide](https://github.com/thesysdev/openui/blob/cb7413a67678fe60e15bc679c38d7d163f701c7b/spec/fixtures/1.0/README.md)
when adding each comparison.
