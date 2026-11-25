# hotdocs-criterion: sha256:f3af5aceaf99db6cd9779f00f26af0021a86632f66898e273d4e0d5bdd9f9b7e
import copy
import dataclasses
import importlib.util
import os
import sys
import types
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Optional

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_candidates():
    seen = []

    def add(p):
        try:
            p = Path(p).resolve()
        except Exception:
            return
        if p not in seen and p.is_dir():
            seen.append(p)

    bases = []
    try:
        bases.extend(Path(diff_engine.__file__).resolve().parents)
    except Exception:
        pass
    try:
        bases.extend(Path(__file__).resolve().parents)
    except Exception:
        pass
    try:
        cwd = Path(os.getcwd()).resolve()
        bases.append(cwd)
        bases.extend(cwd.parents)
    except Exception:
        pass
    for entry in sys.path:
        if entry:
            try:
                bases.append(Path(entry).resolve())
            except Exception:
                pass
    for b in bases:
        if b.name == "gen":
            add(b)
        g = b / "gen"
        if g.is_dir():
            add(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _find_dep(slug, marker):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, marker):
        return existing
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType) and hasattr(value, marker):
            if getattr(value, "__name__", "").endswith(module_name):
                return value
    path = _dep_path(slug)
    if path is not None:
        return load_module(str(path), module_name)
    return None


# ---- local fallback shapes (documented fields, in order) ----

@dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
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
class _ForeignKey:
    name: Optional[str] = None
    columns: list = dc_field(default_factory=list)
    ref_unique_id: Optional[str] = None
    referenced_columns: list = dc_field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass
class _Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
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
    original_file_path: Optional[str] = None


@dataclass
class _Manifest:
    metadata: dict = dc_field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = dc_field(default_factory=dict)
    nodes: dict = dc_field(default_factory=dict)


def _fallback_mt():
    ns = types.SimpleNamespace()
    ns.Column = _Column
    ns.ForeignKey = _ForeignKey
    ns.Node = _Node
    ns.Manifest = _Manifest
    ns.new_metadata = lambda: {
        "dmt_schema_version": 1, "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test",
    }
    return ns


def _base_caps_dict():
    return {
        "dialect": "ansi",
        "modes": {"primary_key": ["native"], "unique": ["native"],
                  "foreign_key": ["native"], "check": ["native"]},
        "defaults": {"primary_key": "native", "unique": "native",
                     "foreign_key": "native", "check": "native"},
        "inline": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
        "alter_add": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
        "fk_actions": True, "transactional_ddl": True, "indexes": True,
        "identity": True, "comments": True, "grants": True, "rename_column": True,
        "rename_table": True, "alter_type": True, "constraint_names": True,
        "drop_constraint": True, "index_blocks_alter": False,
        "max_identifier_length": 63,
    }


class _FallbackDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'

    def __init__(self, caps):
        self.capabilities = caps
        self._bound = None

    def bind(self, manifest):
        self._bound = manifest
        return self

    def quote_identifier(self, name):
        return name

    def normalize_physical(self, text):
        return " ".join(str(text).upper().split())

    def logical_type(self, physical):
        return str(physical).lower()

    def normalize_default(self, raw):
        return raw


@pytest.fixture(scope="module")
def deps():
    mt = _find_dep("manifest-types", "Manifest")
    if mt is None:
        mt = _fallback_mt()
    dc = _find_dep("dialect-core", "BaseDialect")
    return mt, dc


def _col(mt, name):
    return mt.Column(name=name, type="bigint", nullable=False)


def _desired(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer", resource_type="entity", package="shop",
        name="customer", schema="core", columns=[_col(mt, "id")],
        original_file_path="models/customer.yml",
    )
    region = mt.Node(
        unique_id="entity.shop.region", resource_type="entity", package="shop",
        name="region", schema="core", columns=[_col(mt, "id")],
        original_file_path="models/region.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", schema="core",
        columns=[_col(mt, "id"), _col(mt, "customer_id"), _col(mt, "region_id")],
        foreign_keys=[mt.ForeignKey(
            name="fk_orders_customer", columns=["customer_id"],
            ref_unique_id="entity.shop.customer", referenced_columns=["id"],
            enforcement="test",
        )],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(), project_name="shop", target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in (customer, region, orders)},
    )


def _catalog(mt):
    customer = mt.Node(
        unique_id="table.core.customer", resource_type="table", package=None,
        name="customer", schema="core", columns=[_col(mt, "id")],
        original_file_path=None,
    )
    region = mt.Node(
        unique_id="table.core.region", resource_type="table", package=None,
        name="region", schema="core", columns=[_col(mt, "id")],
        original_file_path=None,
    )
    orders = mt.Node(
        unique_id="table.core.orders", resource_type="table", package=None,
        name="orders", schema="core",
        columns=[_col(mt, "id"), _col(mt, "customer_id"), _col(mt, "region_id")],
        foreign_keys=[
            mt.ForeignKey(
                name="orders_customer_id_fkey", columns=["customer_id"],
                ref_unique_id="table.core.customer", referenced_columns=["id"],
            ),
            mt.ForeignKey(
                name="stray_fk", columns=["region_id"],
                ref_unique_id="table.core.region", referenced_columns=["id"],
            ),
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(), project_name=None, target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in (customer, region, orders)},
    )


def _dialect(dc, drop_constraint):
    if dc is None:
        d = _base_caps_dict()
        d["drop_constraint"] = drop_constraint
        caps = types.SimpleNamespace(**d)
        return _FallbackDialect(caps)

    caps = copy.deepcopy(dc.BaseDialect().capabilities)
    if isinstance(caps, dict):
        caps["drop_constraint"] = drop_constraint
    elif dataclasses.is_dataclass(caps):
        caps = dataclasses.replace(caps, drop_constraint=drop_constraint)
    else:
        caps.drop_constraint = drop_constraint

    class _Dialect(dc.BaseDialect):
        pass

    _Dialect.capabilities = caps
    d = _Dialect()
    try:
        d.capabilities = caps
    except Exception:
        pass
    return d


MODES = {
    "entity.shop.customer": {},
    "entity.shop.region": {},
    "entity.shop.orders": {"fk_orders_customer": "test"},
}


def _changes(deps, drop_constraint):
    mt, dc = deps
    cs = diff_engine.diff(
        _desired(mt), _catalog(mt), _dialect(dc, drop_constraint), copy.deepcopy(MODES)
    )
    return list(field(cs, "changes"))


def _orders_changes(changes):
    return [c for c in changes
            if field(c, "relation_key") == "core.orders"
            or field(c, "unique_id") in ("entity.shop.orders", "table.core.orders")]


def _drop_names(changes):
    return [field(field(c, "detail"), "name") for c in changes
            if field(c, "kind") == "drop_constraint"]


def test_ac_diff_014_test_mode_match_kept_without_drop_constraint(deps):
    changes = _changes(deps, False)
    assert _drop_names(changes) == ["stray_fk"]
    assert [c for c in changes if field(c, "kind") == "add_constraint"] == []


def test_ac_diff_014_test_mode_match_dropped_with_drop_constraint(deps):
    changes = _changes(deps, True)
    names = _drop_names(changes)
    assert "orders_customer_id_fkey" in names
    assert "stray_fk" in names