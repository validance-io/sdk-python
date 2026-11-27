"""Describe the SDK's public surface as plain data.

Used by ``test_contract.py`` to compare the live surface against a committed
snapshot, and runnable directly to regenerate that snapshot:

    python -m tests.surface > tests/surface.json
"""

from __future__ import annotations

import dataclasses
import inspect
import json
from typing import Any, Dict

import validance


def _type_name(annotation: Any) -> str:
    """Stable text form of a type annotation.

    Plain classes render as their bare name; typing constructs render in full,
    so ``Optional[str]`` does not collapse to ``Optional``.
    """
    if isinstance(annotation, str):
        return annotation
    if isinstance(annotation, type):
        return annotation.__name__
    return str(annotation).replace("typing.", "")


def _default_of(field: dataclasses.Field) -> Any:
    """JSON-safe rendering of a field's default."""
    if field.default is not dataclasses.MISSING:
        return field.default
    if field.default_factory is not dataclasses.MISSING:  # type: ignore[misc]
        return field.default_factory()                    # type: ignore[misc]
    return "<required>"


def describe() -> Dict[str, Any]:
    # Declaration order is contract: it is the positional constructor
    # signature, so the list is ordered, not a mapping.
    task_fields = [
        {
            "name": f.name,
            "type": _type_name(f.type),
            "default": _default_of(f),
        }
        for f in dataclasses.fields(validance.Task)
    ]

    def public_callables(cls) -> Dict[str, str]:
        out = {}
        for name, member in inspect.getmembers(cls):
            if name.startswith("_"):
                continue
            if isinstance(member, property):
                out[name] = "property"
            elif callable(member):
                out[name] = str(inspect.signature(member))
        return out

    return {
        "contract_version": validance.__contract_version__,
        "exports": sorted(validance.__all__),
        "task": {
            "frozen": validance.Task.__dataclass_params__.frozen,
            "fields": task_fields,
            "methods": public_callables(validance.Task),
        },
        "workflow": {"members": public_callables(validance.Workflow)},
    }


if __name__ == "__main__":
    print(json.dumps(describe(), indent=2, sort_keys=True, default=str))
