"""Reactive engine. The host owns I/O and delivers effect results back to the runtime."""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace

from .ast import Call, Reference
from .errors import OpenUIError
from .evaluator import Evaluation, Function, _Evaluator, analyze, as_value, references
from .forms import field_value, validate_field
from .library import Library
from .operators import number, string
from .parser import ParseResult
from .values import MISSING, Action, BoundValue, Node, Step, Value, to_data


@dataclass(frozen=True)
class Fetch:
    id: int
    statement: str
    tool: str
    args: dict[str, Value]
    mutation: bool = False


@dataclass(frozen=True)
class Wake:
    statement: str
    after_seconds: float
    generation: int


@dataclass(frozen=True)
class Event:
    type: str
    message: str
    params: dict[str, Value]
    form_name: str | None
    form_state: dict[str, Value]

    def as_dict(self) -> dict[str, object]:
        return {
            "type": self.type,
            "humanFriendlyMessage": self.message,
            "params": to_data(self.params),
            "formName": self.form_name,
            "formState": to_data(self.form_state),
        }


Effect = Fetch | Wake | Event


def nested_nodes(value: Value) -> Iterator[Node]:
    if isinstance(value, Node):
        yield value
    elif isinstance(value, tuple):
        for item in value:
            yield from nested_nodes(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from nested_nodes(item)


def walk(node: Node, scope: str | None = None) -> Iterator[tuple[Node, str | None]]:
    if node.name == "Form" and isinstance(name := node.props.get("name"), str):
        scope = name
    yield node, scope
    for child in nested_nodes(node.props):
        yield from walk(child, scope)


class Runtime:
    def __init__(
        self,
        library: Library | None = None,
        *,
        state: Mapping[str, Value] | None = None,
        functions: Mapping[str, Function] | None = None,
    ) -> None:
        self.library = library or Library.default()
        self.functions = dict(functions or {})
        self.program = ParseResult({}, ())
        self.streaming = True
        self._written = dict(state or {})
        self._settled: dict[str, Value] = {}
        self._defaults: dict[str, Value] = {}
        self._results: dict[str, Value] = {}
        self._issues: dict[str, OpenUIError] = {}
        self._queries: dict[str, Call] = {}
        self._fields: dict[str | None, dict[str, Value]] = {}
        self._pending: dict[int, Fetch] = {}
        self._active: dict[str, int] = {}
        self._last_request: dict[str, tuple[str, dict[str, Value], dict[str, Value]]] = {}
        self._timers: dict[str, int] = {}
        self._continuations: dict[int, tuple[tuple[Step, ...], str | None]] = {}
        self._serial = 0
        self._cached: Evaluation | None = None
        self.field_errors: dict[tuple[str | None, str], str] = {}

    def set_program(self, program: ParseResult, *, partial: bool = True) -> None:
        self.streaming = partial
        definitions = {
            name: expr
            for name, expr in program.statements.items()
            if isinstance(expr, Call) and expr.name in {"Query", "Mutation"}
        }
        for name in (
            set(self._last_request) | set(self._active) | set(self._results) | set(self._issues)
        ):
            if definitions.get(name) != self.program.statements.get(name):
                self._invalidate(name)
                self._last_request.pop(name, None)
                self._results.pop(name, None)
                self._issues.pop(name, None)
                self._timers.pop(name, None)
        self.program = program
        self._queries = {name: expr for name, expr in definitions.items() if expr.name == "Query"}
        self._defaults = analyze(program, self.library, partial=partial).state
        self._cached = None

    def evaluate(self) -> Evaluation:
        if self._cached is None:
            evaluated = analyze(
                self.program,
                self.library,
                partial=self.streaming,
                state={**self._defaults, **self._settled, **self._written},
                results=self._results,
                functions=self.functions,
            )
            self._cached = replace(evaluated, errors=(*evaluated.errors, *self._issues.values()))
        return self._cached

    def tree(self) -> tuple[Node | None, tuple[OpenUIError, ...]]:
        result = self.evaluate()
        return result.root, result.errors

    @property
    def loading(self) -> bool:
        return bool(self._active)

    @property
    def query_status(self) -> dict[str, Value]:
        active = self._active.keys() & self._queries.keys()
        return {
            "__openui_loading": tuple(
                name for name in self._queries if name in active and name not in self._results
            ),
            "__openui_refetching": tuple(
                name for name in self._queries if name in active and name in self._results
            ),
            "__openui_errors": {
                name: issue.message for name, issue in self._issues.items() if name in self._queries
            },
        }

    def stream_ended(self) -> tuple[Effect, ...]:
        self.streaming = False
        self._cached = None
        for name, value in self.evaluate().state.items():
            self._settled.setdefault(name, value)
        return self._refresh()

    def _evaluator(self, locals_: dict[str, Value] | None = None) -> _Evaluator:
        evaluator = _Evaluator(self.program, self.library, self.streaming)
        evaluator.state = dict(self.evaluate().state)
        evaluator.results = self._results
        evaluator.functions = self.functions
        evaluator.locals = locals_ or {}
        return evaluator

    def _dependencies(self, call: Call) -> set[str]:
        pending = list(references(call.args[:2]))
        seen: set[str] = set()
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            if name not in self._queries and not name.startswith("$"):
                pending.extend(references(self.program.statements.get(name)))
        return seen

    @staticmethod
    def _cycle(graph: dict[str, set[str]], origin: str) -> bool:
        pending = list(graph[origin])
        seen: set[str] = set()
        while pending:
            name = pending.pop()
            if name == origin:
                return True
            if name not in seen:
                seen.add(name)
                pending.extend(graph[name])
        return False

    def _refresh(self, force: str | None = None) -> tuple[Effect, ...]:
        if self.streaming:
            return ()
        dependencies_by_name = {
            name: self._dependencies(call) for name, call in self._queries.items()
        }
        graph = {
            name: dependencies & self._queries.keys()
            for name, dependencies in dependencies_by_name.items()
        }
        state = self.evaluate().state
        effects: list[Effect] = []
        for name, dependencies in graph.items():
            issue = self._issues.get(name)
            if self._cycle(graph, name):
                self._invalidate(name)
                self._last_request.pop(name, None)
                self._issues[name] = OpenUIError(
                    "query-cycle", "Query has a circular dependency", "runtime", name
                )
                self._cached = None
                continue
            if issue is not None and issue.code == "query-cycle":
                self._issues.pop(name)
                self._cached = None
            if any(dep not in self._results or dep in self._issues for dep in dependencies):
                self._invalidate(name)
                self._last_request.pop(name, None)
                continue
            request = self._request(name, self._queries[name])
            inputs = {
                dep: self._results.get(dep, state.get(dep))
                for dep in dependencies_by_name[name]
                if dep.startswith("$") or dep in self._queries
            }
            signature = (*request, inputs)
            if name == force or signature != self._last_request.get(name):
                self._last_request[name] = signature
                effects.append(self._fetch(name, request))
        return tuple(effects)

    def _request(self, name: str, expr: Call) -> tuple[str, dict[str, Value]]:
        evaluator = self._evaluator()
        tool = evaluator.safe_expression(expr.args[0], (name,)) if expr.args else None
        args = evaluator.safe_expression(expr.args[1], (name,)) if len(expr.args) > 1 else {}
        return string(tool), args if isinstance(args, dict) else {}

    def _invalidate(self, name: str) -> None:
        active = self._active.pop(name, None)
        if active is not None:
            self._pending.pop(active, None)
            self._continuations.pop(active, None)

    def _fetch(
        self, name: str, request: tuple[str, dict[str, Value]], *, mutation: bool = False
    ) -> Fetch:
        self._invalidate(name)
        self._timers.pop(name, None)
        self._serial += 1
        fetch = Fetch(self._serial, name, *request, mutation)
        self._active[name] = fetch.id
        self._pending[fetch.id] = fetch
        return fetch

    def complete(
        self,
        id: int,
        result: object = None,
        *,
        error: str | None = None,
        missing: bool = False,
        hint: str | None = None,
    ) -> tuple[Effect, ...]:
        fetch = self._pending.pop(id, None)
        if fetch is None:
            return ()
        self._active.pop(fetch.statement, None)
        steps, scope = self._continuations.pop(id, ((), None))
        if error is None:
            try:
                value = as_value(result)
            except ValueError as exc:
                error = str(exc)
        else:
            value = None
        name = fetch.statement
        if error is None:
            self._issues.pop(name, None)
            self._results[name] = (
                {"status": "success", "data": value, "error": None} if fetch.mutation else value
            )
        else:
            self._issues[name] = OpenUIError(
                "tool-not-found" if missing else "tool-error",
                error,
                "mutation" if fetch.mutation else "query",
                name,
                hint=hint,
                tool_name=fetch.tool,
            )
            if fetch.mutation:
                self._results[name] = {"status": "error", "data": None, "error": error}
        self._cached = None
        effects = list(self._refresh())
        if error is None and steps:
            effects.extend(self._run(steps, scope))
        query = self._queries.get(name)
        if query is not None and len(query.args) > 3 and name not in self._active:
            delay = number(self._evaluator().safe_expression(query.args[3], (name,)))
            if math.isfinite(delay) and delay > 0:
                self._timers[name] = id
                effects.append(Wake(name, delay, id))
        return tuple(effects)

    def wake(self, effect: Wake) -> tuple[Effect, ...]:
        if self._timers.get(effect.statement) != effect.generation:
            return ()
        self._timers.pop(effect.statement)
        return self._refresh(effect.statement)

    def set_state(self, name: str, value: Value) -> tuple[Effect, ...]:
        if not name.startswith("$"):
            raise ValueError("State names must start with $")
        self._written[name] = value
        self._cached = None
        return self._refresh()

    def _nodes(self) -> Iterable[tuple[Node, str | None]]:
        root = self.evaluate().root
        return walk(root) if root is not None else ()

    def find(self, key: str) -> tuple[Node, str | None] | None:
        return next((pair for pair in self._nodes() if pair[0].key == key), None)

    def input_value(self, node: Node, scope: str | None) -> Value:
        name = string(node.props.get("name"))
        value = node.props.get("value")
        if isinstance(value, BoundValue):
            return value.value
        fields = self._fields.get(scope, {})
        if name in fields:
            return fields[name]
        if value is None and node.name == "CheckBoxGroup":
            return {
                string(item.props.get("name")): bool(item.props.get("defaultChecked"))
                for item in nested_nodes(node.props.get("items"))
            }
        if value is None and node.name == "RadioGroup":
            return node.props.get("defaultValue")
        return value

    def type(self, key: str, value: Value) -> tuple[Effect, ...]:
        target = self.find(key)
        if target is None:
            return ()
        node, scope = target
        if node.name not in {
            "Input",
            "Select",
            "TextArea",
            "Checkbox",
            "Switch",
            "CheckBoxGroup",
            "RadioGroup",
        }:
            return ()
        name = string(node.props.get("name"))
        self.field_errors.pop((scope, name), None)
        binding = node.props.get("value")
        if isinstance(binding, BoundValue):
            return self.set_state(binding.name, value)
        self._fields.setdefault(scope, {})[name] = value
        return ()

    def _form_state(self, scope: str | None) -> dict[str, Value]:
        fields: dict[str, Value] = {}
        for node, current_scope in self._nodes():
            if current_scope == scope and node.name in {
                "Input",
                "Select",
                "TextArea",
                "Checkbox",
                "RadioGroup",
                "CheckBoxGroup",
                "Switch",
            }:
                name = string(node.props.get("name"))
                value = self.input_value(node, scope)
                fields[name] = {
                    "value": value,
                    "componentType": node.name[0].lower() + node.name[1:],
                }
        if scope is None:
            return {**self.evaluate().state, **fields}
        return {scope: fields}

    def _validate(self, scope: str | None) -> bool:
        valid = True
        for node, name in self._nodes():
            rules = node.props.get("rules")
            if name == scope and isinstance(rules, dict):
                field = string(node.props.get("name"))
                key = (scope, field)
                error = validate_field(self.input_value(node, scope), rules)
                if error is None:
                    self.field_errors.pop(key, None)
                else:
                    valid = False
                    self.field_errors[key] = error
        return valid

    def click(self, key: str) -> tuple[Effect, ...]:
        target = self.find(key)
        if self.streaming or target is None:
            return ()
        node, scope = target
        if node.name != "Button":
            return ()
        if scope is not None and not self._validate(scope):
            return ()
        action = node.props.get("action", node.props.get("share"))
        label = string(node.props.get("label"))
        if isinstance(action, Action):
            return self._run(action.steps, scope)
        if action is None:
            return (self._event("continue_conversation", label, {"context": {}}, scope),)
        return ()

    def _event(self, kind: str, message: str, params: dict[str, Value], scope: str | None) -> Event:
        return Event(kind, message, params, scope, self._form_state(scope))

    def _run(self, steps: tuple[Step, ...], scope: str | None) -> tuple[Effect, ...]:
        effects: list[Effect] = []
        for index, step in enumerate(steps):
            evaluator = self._evaluator(step.locals)
            args = step.expressions
            target = args[0].name if args and isinstance(args[0], Reference) else ""
            if step.name == "Set" and target.startswith("$") and len(args) > 1:
                value = evaluator.safe_expression(args[1], (step.statement,))
                effects.extend(self.set_state(target, None if value is MISSING else value))
            elif step.name == "Reset":
                for arg in args:
                    if isinstance(arg, Reference) and arg.name.startswith("$"):
                        effects.extend(self.set_state(arg.name, self._defaults.get(arg.name)))
            elif step.name == "Run":
                if target in self._queries:
                    effects.extend(self._refresh(target))
                elif (
                    isinstance(call := self.program.statements.get(target), Call)
                    and call.name == "Mutation"
                ):
                    if target in self._active:
                        break
                    request = self._request(target, call)
                    self._results[target] = {"status": "loading", "data": None, "error": None}
                    self._cached = None
                    fetch = self._fetch(target, request, mutation=True)
                    self._continuations[fetch.id] = (steps[index + 1 :], scope)
                    effects.append(fetch)
                    break
            else:
                values = tuple(evaluator.safe_expression(arg, (step.statement,)) for arg in args)
                first = field_value(values[0]) if values else None
                if step.name == "ToAssistant":
                    context = values[1] if len(values) > 1 else {}
                    effects.append(
                        self._event(
                            "continue_conversation", string(first), {"context": context}, scope
                        )
                    )
                elif step.name == "OpenUrl":
                    effects.append(self._event("open_url", "", {"url": first}, scope))
                elif step.name in self.library.actions:
                    params = evaluator.parameters(
                        step.name, args, values, (step.statement,), action=True
                    )
                    if params is not None:
                        effects.append(self._event(step.name, "", params, scope))
                for issue in evaluator.errors:
                    if issue.source == "runtime":
                        self._issues[f"action:{issue.statement_id}:{issue.message}"] = issue
                        self._cached = None
        return tuple(effects)
