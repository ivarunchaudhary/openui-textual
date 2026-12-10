"""Evaluate OpenUI expressions and validate named component props."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from . import builtins
from .ast import Binary, Binding, Call, Conditional, Expression, Member, Object, Reference, Unary
from .errors import OpenUIError
from .library import Library
from .operators import binary, number, string, truthy
from .parser import ParseResult
from .values import MISSING, Action, BoundValue, Node, Step, Value, to_data

_RESERVED = {"Query", "Mutation"}
_ACTIONS = {"Set", "Reset", "Run", "ToAssistant", "OpenUrl"}
Function = Callable[[dict[str, Value]], object]


@dataclass(frozen=True)
class Evaluation:
    root: Node | None
    errors: tuple[OpenUIError, ...]
    unresolved: frozenset[str]
    orphans: frozenset[str]
    state: dict[str, Value]


def references(expr: Expression) -> set[str]:
    match expr:
        case Reference(name):
            return {name}
        case Call("@Each", (items, str() as name, template)):
            return references(items) | (references(template) - {name})
        case Call(_, items):
            return references(items)
        case tuple():
            return set().union(*(references(item) for item in expr))
        case Object(entries):
            return set().union(*(references(value) for _, value in entries))
        case Member(target, key, _) | Binary(_, target, key):
            return references(target) | references(key)
        case Binding(name, child):
            return {name} | references(child)
        case Unary(_, child):
            return references(child)
        case Conditional(condition, yes, no):
            return references(condition) | references(yes) | references(no)
        case _:
            return set()


def _member(target: Value, key: Value, indexed: bool) -> Value:
    if key is None or key is MISSING:
        return None
    if isinstance(target, dict):
        return target.get(string(key))
    if not isinstance(target, tuple):
        return None
    items = tuple(item for item in target if item is not MISSING)
    if indexed:
        try:
            index = int(string(key))
        except ValueError:
            return None
        return items[index] if str(index) == string(key) and 0 <= index < len(items) else None
    if key == "length":
        return len(items)
    return tuple(_member(item, key, indexed=isinstance(item, tuple)) for item in items)


def as_value(data: object) -> Value:
    if data is None or isinstance(data, (str, bool, int, float)):
        return data
    if isinstance(data, (list, tuple)):
        return tuple(as_value(item) for item in data)
    if isinstance(data, dict):
        return {str(key): as_value(item) for key, item in data.items()}
    raise ValueError("Unsupported schema default")


def _schema(data: object) -> dict[str, object]:
    return {str(key): value for key, value in data.items()} if isinstance(data, dict) else {}


class _Evaluator:
    def __init__(self, program: ParseResult, library: Library, partial: bool) -> None:
        self.program = program
        self.library = library
        self.partial = partial
        self.errors: dict[OpenUIError, None] = dict.fromkeys(program.errors)
        self.unresolved: set[str] = set()
        self.state: dict[str, Value] = {}
        self.initializing = False
        self.results: Mapping[str, Value] = {}
        self.functions: Mapping[str, Function] = {}
        self.locals: dict[str, Value] = {}

    def report(self, error: OpenUIError) -> None:
        self.errors[error] = None

    def reference(self, name: str, stack: tuple[str, ...]) -> Value:
        if name in stack or name not in self.program.statements:
            if not name.startswith("$"):
                self.unresolved.add(name)
            return MISSING
        if name.startswith("$") and name in self.state:
            return self.state[name]
        expr = self.program.statements[name]
        return self.safe_expression(expr, (*stack, name), top_level=True)

    def safe_expression(
        self,
        expr: Expression,
        stack: tuple[str, ...],
        *,
        top_level: bool = False,
    ) -> Value:
        try:
            return self.expression(expr, stack, top_level=top_level)
        except (ValueError, ArithmeticError, RecursionError) as error:
            self.report(
                OpenUIError("runtime-error", str(error), "runtime", stack[-1] if stack else None)
            )
            return MISSING

    def expression(
        self,
        expr: Expression,
        stack: tuple[str, ...],
        *,
        direct: bool = False,
        top_level: bool = False,
        path: str = "",
    ) -> Value:
        match expr:
            case Reference(name):
                if name in self.locals:
                    return self.locals[name]
                if name in self.results:
                    return self.results[name]
                if name.startswith("$"):
                    return self.state.get(name)
                return self.reference(name, stack)
            case Binding(name, initial):
                if name in self.state:
                    return self.state[name]
                value = self.expression(initial, stack)
                self.state[name] = value
                return value
            case tuple():
                return tuple(
                    self.expression(item, stack, direct=True, path=f"{path}/{index}")
                    for index, item in enumerate(expr)
                )
            case Object(entries):
                return {key: self.expression(value, stack) for key, value in entries}
            case Member(target, key, indexed):
                return _member(self.expression(target, stack), self.expression(key, stack), indexed)
            case Unary(op, operand):
                value = self.expression(operand, stack)
                return not truthy(value) if op == "!" else -number(value)
            case Binary(op, lhs, rhs):
                left = self.expression(lhs, stack)
                if op == "&&":
                    return self.expression(rhs, stack) if truthy(left) else left
                if op == "||":
                    return left if truthy(left) else self.expression(rhs, stack)
                return binary(op, left, self.expression(rhs, stack))
            case Conditional(condition, yes, no):
                branch = yes if truthy(self.expression(condition, stack)) else no
                return self.expression(branch, stack, direct=direct, path=path)
            case Call(name, args):
                if name in _RESERVED:
                    if top_level:
                        if self.initializing:
                            return None
                        if stack[-1] in self.results:
                            return self.results[stack[-1]]
                        if name == "Query":
                            return self.expression(args[2], stack) if len(args) > 2 else None
                        return {"status": "idle", "data": None, "error": None}
                    if direct:
                        self.report(
                            OpenUIError(
                                "inline-reserved",
                                f"{name} must be a statement",
                                statement_id=stack[-1],
                                path=path or None,
                            )
                        )
                        return MISSING
                    return None
                if name.startswith("@") or name == "Action":
                    return self.function(name.removeprefix("@"), args, stack, path)
                return self.component(name, args, stack, path)
            case _:
                return expr

    def function(
        self,
        name: str,
        args: tuple[Expression, ...],
        stack: tuple[str, ...],
        path: str,
    ) -> Value:
        if name in builtins.SUPPORTED:
            return builtins.run(name, tuple(self.expression(arg, stack) for arg in args))
        if name == "Each" and len(args) >= 3 and isinstance(args[1], str):
            items = self.expression(args[0], stack)
            local_name = args[1]
            previous = self.locals
            try:
                return tuple(
                    self.iteration(local_name, item, args[2], stack, f"{path}/{index}")
                    for index, item in enumerate(items if isinstance(items, tuple) else ())
                    if item is not MISSING
                )
            finally:
                self.locals = previous
        if name == "Action":
            steps = self.expression(args[0], stack) if args else ()
            return Action(
                tuple(
                    step
                    for item in (steps if isinstance(steps, tuple) else (steps,))
                    if isinstance(item, Action)
                    for step in item.steps
                )
            )
        if name in _ACTIONS | self.library.actions:
            if self.initializing:
                return None
            target_count = len(args) if name == "Reset" else int(name in {"Set", "Run"})
            values = tuple(
                arg.name
                if index < target_count and isinstance(arg, Reference)
                else self.expression(arg, stack)
                for index, arg in enumerate(args)
            )
            if (
                name in self.library.actions
                and self.parameters(name, args, values, stack, action=True, literals_only=True)
                is None
            ):
                return None
            return Action((Step(name, args, stack[-1], values, dict(self.locals)),))
        if name in self.library.functions:
            if self.initializing:
                return None
            values = tuple(self.expression(arg, stack) for arg in args)
            fn = self.functions.get(name)
            params = self.parameters(name, args, values, stack, literals_only=fn is None)
            if fn is None or params is None:
                return None
            try:
                value = as_value(fn(params))
                schema = _schema(_schema(self.library.function_specs[name]).get("returns"))
                if not self.matches(value, schema, frozenset()):
                    raise ValueError(f"Invalid return value for @{name}")
                return value
            except Exception as error:
                self.report(OpenUIError("runtime-error", str(error), "runtime", stack[-1]))
                return None
        self.report(
            OpenUIError(
                "unknown-function",
                f"Unknown function @{name}",
                statement_id=stack[-1],
                path=path or None,
            )
        )
        return None

    def iteration(
        self, name: str, item: Value, template: Expression, stack: tuple[str, ...], path: str
    ) -> Value:
        self.locals = {**self.locals, name: item}
        identity = item.get("id") if isinstance(item, dict) else None
        if isinstance(identity, (str, int)):
            path = path.rsplit("/", 1)[0] + f"/id={identity}"
        return self.expression(template, stack, path=path)

    def parameters(
        self,
        name: str,
        args: tuple[Expression, ...],
        values: tuple[Value, ...],
        stack: tuple[str, ...],
        *,
        action: bool = False,
        literals_only: bool = False,
    ) -> dict[str, Value] | None:
        definitions = self.library.action_specs if action else self.library.function_specs
        params = _schema(_schema(definitions[name]).get("params"))
        properties = _schema(params.get("properties"))
        required = params.get("required", [])
        result: dict[str, Value] = {}
        valid = True
        if len(args) > len(properties):
            self.report(
                OpenUIError(
                    "excess-args", f"Too many arguments for @{name}", statement_id=stack[-1]
                )
            )
        for index, (key, definition) in enumerate(properties.items()):
            schema = _schema(definition)
            mandatory = isinstance(required, list) and key in required
            value = values[index] if index < len(values) else MISSING
            code = None
            dynamic = index < len(args) and not isinstance(
                args[index], (str, int, float, bool, type(None))
            )
            if value is MISSING or value is None:
                if mandatory and "default" not in schema:
                    valid &= literals_only and dynamic
                    if not dynamic:
                        code = "missing-required" if index >= len(args) else "null-required"
            elif not (dynamic and literals_only) and not self.matches(value, schema, frozenset()):
                code = "runtime-error" if dynamic else "type-mismatch"
                valid &= not action and (not mandatory or "default" in schema)
            else:
                result[key] = value
                continue
            if code is not None and not (self.partial and dynamic):
                source: Literal["runtime", "parser"] = (
                    "runtime" if code == "runtime-error" else "parser"
                )
                self.report(
                    OpenUIError(code, f"Invalid argument {key} to @{name}", source, stack[-1])
                )
            if "default" in schema:
                result[key] = as_value(schema["default"])
        return result if valid else None

    def component(
        self,
        name: str,
        args: tuple[Expression, ...],
        stack: tuple[str, ...],
        path: str,
    ) -> Value:
        statement = stack[-1]
        definition = self.library.components.get(name)
        if definition is None:
            self.report(
                OpenUIError(
                    "unknown-component",
                    f"Unknown component {name}",
                    statement_id=statement,
                    component=name,
                    path=path or None,
                    hint="Available components: " + ", ".join(self.library.components),
                )
            )
            return MISSING
        hint = definition.hint(name)
        if len(args) > len(definition.props):
            self.report(
                OpenUIError(
                    "excess-args",
                    f"Too many arguments for {name}",
                    statement_id=statement,
                    component=name,
                    path=path or None,
                    hint=hint,
                )
            )
        props: dict[str, Value] = {}
        valid = True
        for index, prop in enumerate(definition.props):
            key = prop.name.replace("~", "~0").replace("/", "~1")
            prop_path = f"{path}/{key}"
            value = (
                self.expression(args[index], stack, direct=True, path=prop_path)
                if index < len(args)
                else MISSING
            )
            binding_arg = args[index] if index < len(args) else None
            if (
                prop.bindable
                and isinstance(binding_arg, (Binding, Reference))
                and binding_arg.name.startswith("$")
            ):
                props[prop.name] = BoundValue(binding_arg.name, None if value is MISSING else value)
                continue
            if value is MISSING or value is None:
                if prop.required and "default" not in prop.schema:
                    if index >= len(args) or args[index] is None:
                        code = "missing-required" if index >= len(args) else "null-required"
                        self.report(
                            OpenUIError(
                                code,
                                f"Required field {prop_path} has no value",
                                statement_id=statement,
                                component=name,
                                path=prop_path,
                                hint=hint,
                            )
                        )
                    valid = False
                if "default" in prop.schema:
                    props[prop.name] = as_value(prop.schema["default"])
                continue
            checked = self.validate(value, prop.schema, statement, name, prop_path, hint)
            if checked is MISSING:
                if "default" in prop.schema:
                    props[prop.name] = as_value(prop.schema["default"])
                elif prop.required:
                    valid = False
            else:
                props[prop.name] = checked
        return Node(name, props, statement + path) if valid else MISSING

    def validate(
        self,
        value: Value,
        schema: dict[str, object],
        statement: str,
        component: str,
        path: str,
        hint: str,
    ) -> Value:
        if isinstance(value, tuple) and schema.get("type") == "array":
            items = _schema(schema.get("items"))
            return tuple(
                self.validate(item, items, statement, component, f"{path}/{index}", hint)
                if item is not None and item is not MISSING
                else item
                for index, item in enumerate(value)
            )
        if self.matches(value, schema, frozenset()):
            return value
        self.report(
            OpenUIError(
                "type-mismatch",
                f"Unexpected value for {path}",
                statement_id=statement,
                component=component,
                path=path,
                hint=hint,
            )
        )
        return MISSING

    def matches(self, value: Value, schema: dict[str, object], seen: frozenset[str]) -> bool:
        ref = schema.get("$ref")
        if isinstance(value, Action) or (
            isinstance(value, tuple) and value and all(isinstance(item, Action) for item in value)
        ):
            if isinstance(ref, str):
                return ref.rsplit("/", 1)[-1] in self.library.actions | {"ActionExpression"}

        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            name = ref.removeprefix("#/$defs/")
            if name in self.library.components:
                return isinstance(value, Node)
            if name in seen:
                return True
            return self.matches(value, _schema(self.library.definitions.get(name)), seen | {name})
        for union in ("anyOf", "oneOf"):
            choices = schema.get(union)
            if isinstance(choices, list):
                return any(self.matches(value, _schema(choice), seen) for choice in choices)
        enum = schema.get("enum")
        if not self.partial and isinstance(enum, list) and value not in enum:
            return False
        if "const" in schema and value != schema["const"]:
            return False
        number_value = isinstance(value, (int, float)) and not isinstance(value, bool)
        match schema.get("type"):
            case "string":
                return isinstance(value, str)
            case "boolean":
                return isinstance(value, bool)
            case "number":
                return number_value
            case "integer":
                return number_value and isinstance(value, (int, float)) and value % 1 == 0
            case "object":
                return isinstance(value, dict)
            case "array":
                return isinstance(value, tuple)
            case "null":
                return value is None
            case _:
                return True


def analyze(
    program: ParseResult,
    library: Library,
    *,
    partial: bool = False,
    state: Mapping[str, Value] | None = None,
    results: Mapping[str, Value] | None = None,
    functions: Mapping[str, Function] | None = None,
) -> Evaluation:
    evaluator = _Evaluator(program, library, partial)
    evaluator.functions = functions or {}
    evaluator.results = results or {}
    statements = program.statements
    state_names = {name for name in statements if name.startswith("$")}
    tool_names = {
        name
        for name, expr in statements.items()
        if isinstance(expr, Call) and expr.name in _RESERVED
    }
    declared = state_names - tool_names
    evaluator.initializing = True
    for name in statements:
        if name in declared:
            value = evaluator.reference(name, ())
            evaluator.state[name] = None if value is MISSING else value
    evaluator.initializing = False
    if state is not None:
        evaluator.state.update(state)
    entry = (
        "root"
        if "root" in statements
        else next(
            (
                name
                for name, expr in statements.items()
                if name not in state_names | tool_names
                and isinstance(expr, Call)
                and expr.name == library.root
            ),
            None,
        )
    )
    value = evaluator.reference(entry, ()) if entry is not None else None
    root = value if isinstance(value, Node) else None
    if not partial and (root is None or entry != "root"):
        evaluator.report(
            OpenUIError(
                "no-root",
                "No usable root component" if root is None else f"Using {entry} as the root",
                severity="warning" if root is not None else None,
            )
        )
    dependencies: dict[str, set[str]] = {}
    for name, expr in statements.items():
        try:
            dependencies[name] = references(expr)
        except RecursionError:
            evaluator.report(
                OpenUIError(
                    "runtime-error",
                    "Expression nesting too deep",
                    "runtime",
                    name,
                )
            )
    for name in set().union(*dependencies.values()) | state_names:
        if name.startswith("$") and name not in evaluator.state:
            evaluator.state[name] = None
    reached: set[str] = set()
    if entry is not None:
        pending = [entry, *tool_names]
        while pending:
            name = pending.pop()
            if name in reached:
                continue
            reached.add(name)
            pending.extend(dependencies.get(name, set()))
        evaluator.unresolved.update(
            name for name in reached - statements.keys() if not name.startswith("$")
        )
    orphans = statements.keys() - reached - state_names - tool_names if entry is not None else set()
    return Evaluation(
        root,
        tuple(evaluator.errors),
        frozenset(evaluator.unresolved),
        frozenset(orphans),
        evaluator.state,
    )


def summarize(program: ParseResult, result: Evaluation) -> dict[str, object]:
    return {
        "root": to_data(result.root),
        "errors": [error.as_dict() for error in result.errors],
        "state": to_data(result.state),
        "unresolved": sorted(result.unresolved),
        "orphans": sorted(result.orphans),
        "incomplete": program.incomplete,
    }
