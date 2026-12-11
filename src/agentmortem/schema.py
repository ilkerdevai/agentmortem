"""A small JSON Schema checker for tool arguments.

Covers what tool schemas use in practice: type, required, properties,
additionalProperties, enum, items, minimum/maximum and nested objects.
No dependency, and every message names the offending field.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list, tuple),
    "object": (dict,),
    "null": (type(None),),
}


def _type_ok(value: Any, expected: str | list[str]) -> bool:
    names = expected if isinstance(expected, list) else [expected]
    for name in names:
        types = _TYPES.get(name)
        if types is None:
            return True  # unknown type keyword: do not guess
        if isinstance(value, bool) and name in ("integer", "number"):
            continue
        if isinstance(value, types):
            return True
    return False


def validate(value: Any, schema: Mapping[str, Any], path: str = "") -> list[str]:
    """Return human-readable problems; an empty list means the value fits the schema."""
    if not isinstance(schema, Mapping) or not schema:
        return []
    where = path or "arguments"
    problems: list[str] = []

    if "type" in schema and not _type_ok(value, schema["type"]):
        return [f"'{where}' should be {schema['type']}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        allowed = ", ".join(repr(v) for v in schema["enum"][:8])
        problems.append(f"'{where}' is {value!r}, not one of {allowed}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            problems.append(f"'{where}' is {value}, below the minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            problems.append(f"'{where}' is {value}, above the maximum {schema['maximum']}")

    if isinstance(value, dict):
        props = schema.get("properties") or {}
        for key in schema.get("required") or []:
            if key not in value:
                problems.append(f"missing required '{_join(path, key)}'")
        extra = schema.get("additionalProperties", None)
        for key, sub in value.items():
            if key in props:
                problems.extend(validate(sub, props[key], _join(path, key)))
            elif extra is False or (extra is None and props):
                problems.append(f"unknown argument '{_join(path, key)}'")
            elif isinstance(extra, Mapping):
                problems.extend(validate(sub, extra, _join(path, key)))

    if isinstance(value, (list, tuple)) and isinstance(schema.get("items"), Mapping):
        for i, item in enumerate(value):
            problems.extend(validate(item, schema["items"], f"{where}[{i}]"))
    return problems


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key
