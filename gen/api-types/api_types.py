"""Data classes of a compiled API and their plain JSON form."""

from __future__ import annotations

import copy
import dataclasses
from typing import Any, Dict, List, Optional


class ApiFormatError(ValueError):
    """A dict that is not the JSON form of an Api."""


@dataclasses.dataclass(eq=True)
class Field:
    name: str
    type: Optional[str] = None
    shape: Optional[str] = None
    list: bool = False
    nullable: bool = False
    required: bool = True
    accepted_values: Optional[List[Any]] = None
    min: Optional[Any] = None
    max: Optional[Any] = None


@dataclasses.dataclass(eq=True)
class Shape:
    name: str
    fields: List[Field] = dataclasses.field(default_factory=list)


@dataclasses.dataclass(eq=True)
class Lookup:
    entity: str
    missing: str
    columns: List[Dict[str, Any]]


@dataclasses.dataclass(eq=True)
class Endpoint:
    name: str
    kind: str
    method: str
    path: str
    lookups: List[Lookup] = dataclasses.field(default_factory=list)
    access: str = "signed_in"
    guard: Optional[str] = None
    entity: Optional[str] = None
    columns: List[str] = dataclasses.field(default_factory=list)
    filters: List[Any] = dataclasses.field(default_factory=list)
    sort: List[Dict[str, Any]] = dataclasses.field(default_factory=list)
    page_size: int = 50
    parent: Optional[List[List[str]]] = None
    handler: Optional[str] = None
    lock: Optional[str] = None
    body: Optional[str] = None
    query: List[Field] = dataclasses.field(default_factory=list)
    response: Optional[Dict[str, Any]] = None
    status: int = 200
    refusals: Dict[str, int] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass(eq=True)
class Api:
    title: str
    user: Optional[Dict[str, Any]] = None
    max_body_bytes: int = 1048576
    missing: Dict[str, str] = dataclasses.field(default_factory=dict)
    shapes: List[Shape] = dataclasses.field(default_factory=list)
    endpoints: List[Endpoint] = dataclasses.field(default_factory=list)


_NESTED = {
    (Api, "shapes"): Shape,
    (Api, "endpoints"): Endpoint,
    (Endpoint, "lookups"): Lookup,
    (Endpoint, "query"): Field,
    (Shape, "fields"): Field,
}

_KINDS = ("list", "get", "bound")


def api_to_dict(api: Api) -> dict:
    return dataclasses.asdict(api)


def _build(cls, d):
    kwargs = {}
    for f in dataclasses.fields(cls):
        if f.name in d:
            item_cls = _NESTED.get((cls, f.name))
            if item_cls is None:
                kwargs[f.name] = copy.deepcopy(d[f.name])
            else:
                kwargs[f.name] = [_build(item_cls, x) for x in d[f.name]]
        elif f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING:
            raise ApiFormatError(
                f"{cls.__name__} is missing required key {f.name!r}"
            )
    obj = cls(**kwargs)
    if cls is Endpoint and obj.kind not in _KINDS:
        raise ApiFormatError(
            f"Endpoint kind {obj.kind!r} is not one of 'list', 'get', 'bound'"
        )
    return obj


def api_from_dict(d: dict) -> Api:
    if not isinstance(d, dict):
        raise ApiFormatError(f"Api must be a dict, got {type(d).__name__}")
    return _build(Api, d)
