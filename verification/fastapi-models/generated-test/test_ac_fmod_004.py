# hotdocs-criterion: sha256:b5836cb494b103904d22124c610b41c71824c3ca2d1ef0a9a57ed6854e84990b
import dataclasses
import importlib.util
import os
import sys
import types
import uuid
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Optional

import pytest
import pydantic

import fastapi_models


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Locating the dependencies the component itself uses
# ---------------------------------------------------------------------------

def _candidate_roots():
    roots = []
    starts = []
    try:
        starts.append(Path(fastapi_models.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    for entry in list(sys.path):
        try:
            if entry:
                starts.append(Path(entry).resolve())
        except Exception:
            pass
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if f and "gen" in Path(f).parts:
            try:
                starts.append(Path(f).resolve())
            except Exception:
                pass
    for start in starts:
        for p in [start] + list(start.parents):
            if p not in roots:
                roots.append(p)
    return roots


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        bases = []
        if root.name == "gen":
            bases.append(root / slug)
        bases.append(root / "gen" / slug)
        for base in bases:
            try:
                flat = base / (module_name + ".py")
                if flat.is_file():
                    return flat
                pkg = base / module_name / "__init__.py"
                if pkg.is_file():
                    return pkg
            except Exception:
                continue
    return None


def _from_component_globals(required_attrs):
    for value in list(vars(fastapi_models).values()):
        if isinstance(value, types.ModuleType) and all(hasattr(value, a) for a in required_attrs):
            return value
    return None


def _dependency(slug, required_attrs):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and all(hasattr(existing, a) for a in required_attrs):
        return existing
    found = _from_component_globals(required_attrs)
    if found is not None:
        return found
    path = _dependency_path(slug)
    if path is None:
        return None
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


# ---------------------------------------------------------------------------
# Last-resort stand-ins with exactly the documented fields, used only when
# the real dependency modules cannot be located from this test.
# ---------------------------------------------------------------------------

@dataclass
class _Lookup:
    entity: str
    missing: str
    columns: list


@dataclass
class _Field:
    name: str
    type: Optional[str] = None
    shape: Optional[str] = None
    list: bool = False
    nullable: bool = False
    required: bool = True
    accepted_values: Any = None
    min: Any = None
    max: Any = None


@dataclass
class _Shape:
    name: str
    fields: list = dc_field(default_factory=list)


@dataclass
class _Endpoint:
    name: str
    kind: str
    method: str
    path: str
    lookups: list = dc_field(default_factory=list)
    access: str = "signed_in"
    guard: Any = None
    entity: Any = None
    columns: list = dc_field(default_factory=list)
    filters: list = dc_field(default_factory=list)
    sort: list = dc_field(default_factory=list)
    page_size: int = 50
    parent: Any = None
    handler: Any = None
    lock: Any = None
    body: Any = None
    query: list = dc_field(default_factory=list)
    response: Any = None
    status: int = 200
    refusals: dict = dc_field(default_factory=dict)


@dataclass
class _Api:
    title: str
    user: Any = None
    max_body_bytes: int = 1048576
    missing: dict = dc_field(default_factory=dict)
    shapes: list = dc_field(default_factory=list)
    endpoints: list = dc_field(default_factory=list)


def _api_to_dict(api):
    return dataclasses.asdict(api)


_fake_api_types = types.SimpleNamespace(
    Api=_Api, Endpoint=_Endpoint, Lookup=_Lookup, Shape=_Shape, Field=_Field,
    api_to_dict=_api_to_dict,
)


@dataclass
class _Column:
    name: str
    type: str
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Any = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Any = None


@dataclass
class _KeyConstraint:
    name: str
    columns: list = dc_field(default_factory=list)
    enforcement: str = "auto"


@dataclass
class _ForeignKey:
    name: str
    columns: list = dc_field(default_factory=list)
    ref_unique_id: Any = None
    referenced_columns: list = dc_field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass
class _Node:
    unique_id: str
    resource_type: str
    package: str
    name: str
    database: Any = None
    schema: Any = None
    source_name: Any = None
    description: str = ""
    subject_area: Any = None
    tags: list = dc_field(default_factory=list)
    owner: Any = None
    meta: dict = dc_field(default_factory=dict)
    columns: list = dc_field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dc_field(default_factory=list)
    foreign_keys: list = dc_field(default_factory=list)
    checks: list = dc_field(default_factory=list)
    indexes: list = dc_field(default_factory=list)
    physical: dict = dc_field(default_factory=dict)
    grants: list = dc_field(default_factory=list)
    renamed_from: Any = None
    original_file_path: Any = None


@dataclass
class _Manifest:
    metadata: dict = dc_field(default_factory=dict)
    project_name: Any = None
    target_name: Any = None
    adapter_type: Any = None
    defaults: dict = dc_field(default_factory=dict)
    nodes: dict = dc_field(default_factory=dict)
    api: Any = None


def _new_metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": uuid.uuid4().hex,
    }


_fake_manifest_types = types.SimpleNamespace(
    Manifest=_Manifest, Node=_Node, Column=_Column, KeyConstraint=_KeyConstraint,
    ForeignKey=_ForeignKey, new_metadata=_new_metadata,
)


# ---------------------------------------------------------------------------
# The Given clause
# ---------------------------------------------------------------------------

def _build(api_types, manifest_types):
    mt = manifest_types
    kind = mt.Node(
        unique_id="entity.shop.kind",
        resource_type="entity",
        package="shop",
        name="kind",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="code", type="string(3)", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_kind", columns=["code"]),
        original_file_path="models/kind.yml",
    )
    thing = mt.Node(
        unique_id="entity.shop.thing",
        resource_type="entity",
        package="shop",
        name="thing",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="class", type="boolean", nullable=False),
            mt.Column(name="kind_code", type="string(3)", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_thing", columns=["id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_thing_kind",
                columns=["kind_code"],
                ref_unique_id="entity.shop.kind",
                referenced_columns=["code"],
            )
        ],
        original_file_path="models/thing.yml",
    )

    at = api_types
    list_thing = at.Endpoint(
        name="list_thing",
        kind="list",
        method="get",
        path="/kinds/{thing_code}/things",
        lookups=[
            at.Lookup(
                entity="entity.shop.kind",
                missing="unknown_kind",
                columns=[{"column": "code", "param": "thing_code"}],
            )
        ],
        access="public",
        entity="entity.shop.thing",
        columns=["id", "class"],
        filters=["id", "class"],
        sort=[{"column": "id", "descending": False}],
        page_size=50,
        parent=[["kind_code", "code"]],
    )
    buy = at.Endpoint(
        name="buy",
        kind="bound",
        method="post",
        path="/buy",
        access="public",
        handler="shop_handlers:buy",
        query=[
            at.Field(name="side", type="string(4)", accepted_values=["fan", "soup"]),
            at.Field(name="size", type="integer", accepted_values=[1, 2]),
        ],
        response=None,
        status=200,
        refusals={},
    )
    api = at.Api(
        title="shop",
        missing={"entity.shop.kind": "unknown_kind", "entity.shop.thing": "unknown_thing"},
        shapes=[],
        endpoints=[list_thing, buy],
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.kind": kind, "entity.shop.thing": thing},
        api=at.api_to_dict(api),
    )
    return api, manifest


@pytest.fixture
def models(tmp_path):
    api_types = _dependency("api-types", ["Endpoint", "Api", "api_to_dict"])
    manifest_types = _dependency("manifest-types", ["Manifest", "Node", "new_metadata"])
    if api_types is None:
        api_types = _fake_api_types
    if manifest_types is None:
        manifest_types = _fake_manifest_types
    api, manifest = _build(api_types, manifest_types)
    source = fastapi_models.models_source(api, manifest)
    name = "fmod_models_" + uuid.uuid4().hex
    path = tmp_path / (name + ".py")
    path.write_text(source, encoding="utf-8")
    return load_module(str(path), name)


def _accepts(adapter, value):
    return adapter.validate_python(value)


def _refuses(adapter, value):
    with pytest.raises(pydantic.ValidationError):
        adapter.validate_python(value)


def test_ac_fmod_004_params_types_from_url_text(models):
    list_params = models.list_thing_params
    buy_params = models.buy_params

    assert fastapi_models.python_name("id") == "id_"
    assert fastapi_models.python_name("class") == "class_"

    thing_code = pydantic.TypeAdapter(getattr(list_params, fastapi_models.python_name("thing_code")))
    id_ = pydantic.TypeAdapter(getattr(list_params, "id_"))
    class_ = pydantic.TypeAdapter(getattr(list_params, "class_"))
    side = pydantic.TypeAdapter(getattr(buy_params, fastapi_models.python_name("side")))
    size = pydantic.TypeAdapter(getattr(buy_params, fastapi_models.python_name("size")))

    # path param: no length limit, but no NUL character
    assert _accepts(thing_code, "much longer") == "much longer"
    _refuses(thing_code, "a\x00")

    # filter id (bigint)
    assert _accepts(id_, "12") == 12
    _refuses(id_, "9223372036854775808")
    _refuses(id_, "x")

    # filter class (boolean)
    assert _accepts(class_, "true") is True

    # query field side: accepted values
    assert _accepts(side, "fan") == "fan"
    _refuses(side, "other")

    # query field size: accepted values
    result = _accepts(size, "2")
    assert result == 2
    assert isinstance(result, int) and not isinstance(result, bool)
    _refuses(size, "3")