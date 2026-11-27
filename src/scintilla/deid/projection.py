"""Field allowlists for tool outputs.

Each tool output is a Pydantic model with ``extra="forbid"``, so unknown fields
can't be added at runtime. At registration we also check that every field
path of the output model is in the tool's declared allowlist, so the
allowlist and the model can never drift apart silently.
"""

from __future__ import annotations

import types
from typing import Any, Union, get_args, get_origin

from pydantic import BaseModel


def field_paths(model: type[BaseModel], prefix: str = "") -> set[str]:
    paths: set[str] = set()
    for name, info in model.model_fields.items():
        path = f"{prefix}{name}"
        paths.add(path)
        for nested in _nested_models(info.annotation):
            paths |= field_paths(nested, prefix=f"{path}.")
    return paths


def _nested_models(annotation: Any) -> list[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    origin = get_origin(annotation)
    if origin is None:
        return []
    if origin in (Union, types.UnionType, list, tuple, set, frozenset):
        found: list[type[BaseModel]] = []
        for arg in get_args(annotation):
            found += _nested_models(arg)
        return found
    return []


def check_allowlist(model: type[BaseModel], allowlist: frozenset[str]) -> None:
    extra = field_paths(model) - allowlist
    if extra:
        raise ValueError(f"output fields not in allowlist: {sorted(extra)}")
