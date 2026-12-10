"""Evaluate OpenUI expressions and validate named component props."""

from __future__ import annotations

from dataclasses import dataclass

from . import builtins
from .ast import Binary, Binding, Call, Conditional, Expression, Member, Object, Reference, Unary
from .errors import OpenUIError
from .library import Library
from .operators import binary, number, string, truthy
from .parser import ParseResult
from .values import MISSING, Node, Value, to_data

_RESERVED = {"Query", "Mutation"}
_ACTIONS = {"Set", "Reset", "Run", "ToAssistant", "OpenUrl", "Action"}


@dataclass(frozen=True)
class Evaluation:
    root: Node | None
    errors: tuple[OpenUIError, ...]
    unresolved: frozenset[str]
    orphans: frozenset[str]
    state: dict[str, Value]


def _references(expr: Expression) -> set[str]:
    match expr:
        case Reference(name):
            return {name}
        case Call(_, items):
            return _references(items)
        case tuple():
            return set().union(*(_references(item) for item in expr))
        case Object(entries):
            return set().union(*(_references(value) for _, value in entries))
        case Member(target, key, _) | Binary(_, target, key):
            return _references(target) | _references(key)
        case Unary(_, child) | Binding(_, child):
            return _references(child)
        case Conditional(condition, yes, no):
            return _references(condition) | _references(yes) | _references(no)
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


def _value(data: object) -> Value:
    if data is None or isinstance(data, (str, bool, int, float)):
        return data
    if isinstance(data, list):
        return tuple(_value(item) for item in data)
    if isinstance(data, dict):
        return {str(key): _value(item) for key, item in data.items()}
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
            self.report(OpenUIError("runtime-error", str(error), "runtime", stack[-1]))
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
                if name.startswith("$"):
                    return self.state.get(name)
                return self.reference(name, stack)
            case Binding(name, initial):
                if name in self.state:
                    return self.state[name]
                return self.expression(initial, stack)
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
                return self.expression(branch, stack)
            case Call(name, args):
                if name in _RESERVED:
                    if top_level:
                        if self.initializing:
                            return None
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
        if name in {"Sort", "Each"} | _ACTIONS | self.library.functions | self.library.actions:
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
                    props[prop.name] = _value(prop.schema["default"])
                continue
            checked = self.validate(value, prop.schema, statement, name, prop_path, hint)
            if checked is MISSING:
                if "default" in prop.schema:
                    props[prop.name] = _value(prop.schema["default"])
                elif prop.required:
                    valid = False
            else:
                props[prop.name] = checked
        return Node(name, props) if valid else MISSING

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


def analyze(program: ParseResult, library: Library, *, partial: bool = False) -> Evaluation:
    evaluator = _Evaluator(program, library, partial)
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
    references: dict[str, set[str]] = {}
    for name, expr in statements.items():
        try:
            references[name] = _references(expr)
        except RecursionError:
            evaluator.report(
                OpenUIError(
                    "runtime-error",
                    "Expression nesting too deep",
                    "runtime",
                    name,
                )
            )
    for name in set().union(*references.values()) | state_names:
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
            pending.extend(references.get(name, set()))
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
