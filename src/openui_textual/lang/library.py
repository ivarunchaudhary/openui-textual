"""Load component definitions and positional argument order from LibrarySpec."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from pathlib import Path


def _object(value: object, field: str) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError(f"LibrarySpec {field} must be an object")
    return dict(value)


@dataclass(frozen=True)
class Prop:
    name: str
    schema: dict[str, object]
    required: bool
    bindable: bool = False


@dataclass(frozen=True)
class Component:
    props: tuple[Prop, ...]

    def hint(self, name: str) -> str:
        slots = ", ".join(prop.name + ("*" if prop.required else "") for prop in self.props)
        return f"Signature: {name}({slots}). * marks required"


@dataclass(frozen=True)
class Library:
    root: str | None
    components: dict[str, Component]
    definitions: dict[str, object]
    functions: frozenset[str]
    actions: frozenset[str]
    function_specs: dict[str, object]
    action_specs: dict[str, object]

    def binding_props(self, component: str) -> frozenset[str]:
        definition = self.components.get(component)
        return (
            frozenset(prop.name for prop in definition.props if prop.bindable)
            if definition
            else frozenset()
        )

    @classmethod
    def from_spec_file(cls, path: str | Path) -> Library:
        return cls.from_spec(json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def from_spec(cls, data: object) -> Library:
        spec = _object(data, "document")
        schema = _object(spec.get("schema"), "schema")
        entries = _object(schema.get("properties"), "schema.properties")
        definitions = _object(schema.get("$defs", {}), "schema.$defs")
        components: dict[str, Component] = {}
        metadata = _object(spec.get("components", {}), "components")
        functions = _object(schema.get("functions", {}), "schema.functions")
        actions = _object(schema.get("actions", {}), "schema.actions")
        for name, entry in entries.items():
            definition = _object(entry, name)
            ref = definition.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/$defs/"):
                definition = _object(definitions.get(ref.removeprefix("#/$defs/")), ref)
            properties = _object(definition.get("properties", {}), f"{name}.properties")
            required = definition.get("required", [])
            if not isinstance(required, list) or not all(
                isinstance(key, str) and key in properties for key in required
            ):
                raise ValueError(f"LibrarySpec has invalid required properties for {name}")
            entry_metadata = _object(metadata.get(name, {}), name)
            signature = str(entry_metadata.get("signature", ""))
            bindable = set(re.findall(r"(\w+)\??:\s*\$binding<", signature))
            components[name] = Component(
                tuple(
                    Prop(key, _object(prop, f"{name}.{key}"), key in required, key in bindable)
                    for key, prop in properties.items()
                )
            )
        root = spec.get("root")
        if root is not None and (not isinstance(root, str) or root not in components):
            raise ValueError("LibrarySpec root must name a component")
        return cls(
            root,
            components,
            definitions,
            frozenset(functions),
            frozenset(actions),
            functions,
            actions,
        )

    @classmethod
    @lru_cache(maxsize=1)
    def default(cls) -> Library:
        spec = files("openui_textual").joinpath("specs").joinpath("openui-library.spec.json")
        return cls.from_spec(json.loads(spec.read_text(encoding="utf-8")))
