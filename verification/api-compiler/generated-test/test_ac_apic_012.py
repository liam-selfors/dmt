# hotdocs-criterion: sha256:84d8725c83f418701447f8114c57a97e7ba944073fea0e7e6511699c86e55fc4
import copy
import dataclasses
import importlib.util
import os
import sys
import types
from pathlib import Path
from typing import Any, Optional

import pytest

import api_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _module_path(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _candidate_dirs(slug):
    starts = []
    try:
        starts.append(Path(api_compiler.__file__).resolve().parent)
    except Exception:
        pass
    starts.append(Path.cwd().resolve())
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen":
                cand = p / slug
                if cand not in seen:
                    seen.append(cand)
            cand = p / "gen" / slug
            if cand not in seen:
                seen.append(cand)
    return seen


def _fallback_manifest_types():
    mod = types.ModuleType("manifest_types_standin")

    @dataclasses.dataclass
    class Column:
        name: str = None
        type: str = None
        nullable: bool = True
        default: Optional[str] = None
        identity: bool = False
        description: str = ""
        classification: Optional[str] = None
        tags: list = dataclasses.field(default_factory=list)
        accepted_values: Any = None
        meta: dict = dataclasses.field(default_factory=dict)
        renamed_from: Optional[str] = None

    @dataclasses.dataclass
    class KeyConstraint:
        name: str = None
        columns: list = dataclasses.field(default_factory=list)
        enforcement: str = "auto"

    @dataclasses.dataclass
    class ForeignKey:
        name: str = None
        columns: list = dataclasses.field(default_factory=list)
        ref_unique_id: str = None
        referenced_columns: list = dataclasses.field(default_factory=list)
        on_delete: str = "no_action"
        on_update: str = "no_action"
        cardinality: str = "many_to_one"
        optional: bool = False
        enforcement: str = "auto"

    @dataclasses.dataclass
    class Node:
        unique_id: str = None
        resource_type: str = None
        package: str = None
        name: str = None
        database: Optional[str] = None
        schema: Optional[str] = None
        source_name: Optional[str] = None
        description: str = ""
        subject_area: Optional[str] = None
        tags: list = dataclasses.field(default_factory=list)
        owner: Optional[str] = None
        meta: dict = dataclasses.field(default_factory=dict)
        columns: list = dataclasses.field(default_factory=list)
        primary_key: Any = None
        unique_keys: list = dataclasses.field(default_factory=list)
        foreign_keys: list = dataclasses.field(default_factory=list)
        checks: list = dataclasses.field(default_factory=list)
        indexes: list = dataclasses.field(default_factory=list)
        physical: dict = dataclasses.field(default_factory=dict)
        grants: list = dataclasses.field(default_factory=list)
        renamed_from: Optional[str] = None
        original_file_path: Optional[str] = None

    @dataclasses.dataclass
    class Manifest:
        metadata: dict = dataclasses.field(default_factory=dict)
        project_name: Optional[str] = None
        target_name: Optional[str] = None
        adapter_type: Optional[str] = None
        defaults: dict = dataclasses.field(default_factory=dict)
        nodes: dict = dataclasses.field(default_factory=dict)
        api: Any = None

    def new_metadata():
        return {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-01-01T00:00:00Z",
            "invocation_id": "test",
        }

    mod.Column = Column
    mod.KeyConstraint = KeyConstraint
    mod.ForeignKey = ForeignKey
    mod.Node = Node
    mod.Manifest = Manifest
    mod.new_metadata = new_metadata
    return mod


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, "Manifest"):
        return existing
    for base in _candidate_dirs(slug):
        path = _module_path(base, module_name)
        if path is None:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    return None


@pytest.fixture(scope="module")
def mt():
    mod = _load_dependency("manifest-types")
    if mod is None:
        mod = _fallback_manifest_types()
    return mod


def _col(mt, name, type_, nullable=True, classification=None, accepted_values=None):
    return mt.Column(
        name=name,
        type=type_,
        nullable=nullable,
        classification=classification,
        accepted_values=accepted_values,
    )


def _node(mt, name, columns, primary_key, unique_keys=None, foreign_keys=None):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        columns=columns,
        primary_key=primary_key,
        unique_keys=unique_keys or [],
        foreign_keys=foreign_keys or [],
    )


def _shop_manifest(mt):
    app_user = _node(
        mt,
        "app_user",
        [
            _col(mt, "user_id", "bigint", nullable=False),
            _col(mt, "handle", "string(40)"),
            _col(mt, "email", "string(320)", classification="pii"),
            _col(mt, "is_admin", "boolean"),
        ],
        mt.KeyConstraint(name="pk_app_user", columns=["user_id"], enforcement="auto"),
        unique_keys=[
            mt.KeyConstraint(name="uq_app_user_handle", columns=["handle"], enforcement="auto"),
            mt.KeyConstraint(name="uq_app_user_email", columns=["email"], enforcement="auto"),
        ],
    )
    price = _node(
        mt,
        "price",
        [
            _col(mt, "product_id", "bigint", nullable=False),
            _col(mt, "day", "date", nullable=False),
            _col(mt, "amount", "decimal(10,0)"),
        ],
        mt.KeyConstraint(name="pk_price", columns=["product_id", "day"], enforcement="auto"),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_price_product",
                columns=["product_id"],
                ref_unique_id="entity.shop.product",
                referenced_columns=["product_id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            )
        ],
    )
    product = _node(
        mt,
        "product",
        [
            _col(mt, "product_id", "bigint", nullable=False),
            _col(mt, "slug", "string(80)"),
            _col(mt, "name", "string(200)"),
            _col(mt, "kind", "string(20)", accepted_values=["book", "record"]),
            _col(mt, "on_day", "date", accepted_values=["2026-01-01"]),
        ],
        mt.KeyConstraint(name="pk_product", columns=["product_id"], enforcement="auto"),
        unique_keys=[
            mt.KeyConstraint(name="uq_product_slug", columns=["slug"], enforcement="auto"),
        ],
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.app_user": app_user,
            "entity.shop.price": price,
            "entity.shop.product": product,
        },
    )


def _compile(mt, field_def):
    section = {"shapes": {"S": {"f": copy.deepcopy(field_def)}}}
    return api_compiler.compile_api(section, _shop_manifest(mt), "shop")


def _e404s(result):
    return [i for i in field(result, "issues") if field(i, "code") == "E404"]


def _field_f(result):
    assert list(field(result, "issues")) == []
    api = field(result, "api")
    assert api is not None
    shapes = [s for s in field(api, "shapes") if field(s, "name") == "S"]
    assert len(shapes) == 1
    fs = [f for f in field(shapes[0], "fields") if field(f, "name") == "f"]
    assert len(fs) == 1
    return fs[0]


@pytest.mark.parametrize(
    "field_def",
    [
        {"type": "string", "accepted_values": ["a", 1]},
        {"type": "integer", "accepted_values": [1, True]},
    ],
)
def test_wrong_kind_of_accepted_value_is_e404_at_field(mt, field_def):
    result = _compile(mt, field_def)
    issues = _e404s(result)
    assert len(issues) == 1, field(result, "issues")
    assert field(issues[0], "pointer") == "/api/shapes/S/f"
    assert "f" in field(issues[0], "message")
    assert field(result, "api") is None


def test_own_accepted_values_on_date_is_e404(mt):
    result = _compile(mt, {"type": "date", "accepted_values": ["2026-01-01"]})
    issues = _e404s(result)
    assert len(issues) == 1, field(result, "issues")
    assert field(issues[0], "pointer") in (
        "/api/shapes/S/f",
        "/api/shapes/S/f/accepted_values",
    )
    assert "f" in field(issues[0], "message")
    assert field(result, "api") is None


def test_column_accepted_values_on_date_are_left_out(mt):
    result = _compile(mt, {"column": "product.on_day"})
    f = _field_f(result)
    assert field(f, "type") == "date"
    assert field(f, "accepted_values") is None


def test_decimal_scale_zero_keeps_whole_number_values(mt):
    result = _compile(mt, {"type": "decimal(5,0)", "accepted_values": [1, 2]})
    f = _field_f(result)
    values = field(f, "accepted_values")
    assert list(values) == [1, 2]
    assert all(not isinstance(v, bool) for v in values)


def test_boolean_keeps_boolean_values(mt):
    result = _compile(mt, {"type": "boolean", "accepted_values": [True]})
    f = _field_f(result)
    values = field(f, "accepted_values")
    assert list(values) == [True]
    assert all(isinstance(v, bool) for v in values)