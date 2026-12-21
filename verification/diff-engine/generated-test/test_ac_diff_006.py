# hotdocs-criterion: sha256:a0a758d4164b28eb6bbd1a036f4fde7081db305390b79f8c3ca7395a351e40f8
import dataclasses
import importlib.util
import os
import re
import sys
import types
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Optional

import pytest

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    roots = []
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                roots.append(p)
            roots.append(p / "gen")
    except Exception:
        pass
    try:
        roots.append(Path(os.getcwd()).resolve() / "gen")
    except Exception:
        pass
    seen = set()
    out = []
    for r in roots:
        base = r / slug
        for path in (base / (module_name + ".py"), base / module_name / "__init__.py"):
            key = str(path)
            if key in seen:
                continue
            seen.add(key)
            try:
                if path.is_file():
                    out.append(path)
            except OSError:
                pass
    return out


def _find_loaded(attr_names):
    pools = []
    for v in list(vars(diff_engine).values()):
        if isinstance(v, types.ModuleType):
            pools.append(v)
    pools.extend(list(sys.modules.values()))
    for m in pools:
        if m is None:
            continue
        try:
            if all(hasattr(m, a) for a in attr_names):
                return m
        except Exception:
            continue
    return None


def _try_dep(slug, attr_names):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and all(hasattr(existing, a) for a in attr_names):
        return existing
    for c in _candidate_paths(slug):
        try:
            return load_module(str(c), module_name)
        except Exception:
            continue
    return _find_loaded(attr_names)


# ---------------------------------------------------------------------------
# Local stand-ins with the documented manifest-types shapes, used only when the
# real dependency cannot be located from the test.
# ---------------------------------------------------------------------------

@dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Optional[str] = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Optional[list] = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclass
class _KeyConstraint:
    name: Optional[str] = None
    columns: list = dc_field(default_factory=list)
    enforcement: str = "auto"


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
    subject_area: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = dc_field(default_factory=dict)
    columns: list = dc_field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dc_field(default_factory=list)
    foreign_keys: list = dc_field(default_factory=list)
    checks: list = dc_field(default_factory=list)
    indexes: list = dc_field(default_factory=list)
    physical: dict = dc_field(default_factory=dict)
    grants: list = dc_field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


@dataclass
class _Manifest:
    metadata: dict = dc_field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = dc_field(default_factory=dict)
    nodes: dict = dc_field(default_factory=dict)


def _local_manifest_from_dict(d):
    nodes = {}
    for uid, n in d["nodes"].items():
        nd = dict(n)
        nd["columns"] = [_Column(**c) for c in n["columns"]]
        nd["primary_key"] = _KeyConstraint(**n["primary_key"]) if n["primary_key"] else None
        nd["unique_keys"] = [_KeyConstraint(**k) for k in n["unique_keys"]]
        nd["foreign_keys"] = [_ForeignKey(**f) for f in n["foreign_keys"]]
        nodes[uid] = _Node(**nd)
    return _Manifest(
        metadata=dict(d["metadata"]), project_name=d["project_name"],
        target_name=d["target_name"], adapter_type=d["adapter_type"],
        defaults=dict(d["defaults"]), nodes=nodes,
    )


@dataclass
class _Capabilities:
    dialect: str = "ansi"
    modes: dict = dc_field(default_factory=lambda: {
        "primary_key": ["native"], "unique": ["native"],
        "foreign_key": ["native"], "check": ["native"]})
    defaults: dict = dc_field(default_factory=lambda: {
        "primary_key": "native", "unique": "native",
        "foreign_key": "native", "check": "native"})
    inline: dict = dc_field(default_factory=lambda: {
        "primary_key": True, "unique": True, "foreign_key": True, "check": True})
    alter_add: dict = dc_field(default_factory=lambda: {
        "primary_key": True, "unique": True, "foreign_key": True, "check": True})
    fk_actions: bool = True
    transactional_ddl: bool = True
    indexes: bool = True
    identity: bool = True
    comments: bool = True
    grants: bool = True
    rename_column: bool = True
    rename_table: bool = True
    alter_type: bool = True
    constraint_names: bool = True
    drop_constraint: bool = True
    index_blocks_alter: bool = False
    not_valid: bool = False
    max_identifier_length: int = 63


class _StubDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}

    def __init__(self, *, quoting=False):
        self.capabilities = _Capabilities()
        self._bound = None

    def bind(self, manifest):
        self._bound = manifest
        return self

    def quote_identifier(self, name):
        return name

    def normalize_physical(self, text):
        t = re.sub(r"\s+", " ", str(text).upper()).strip()
        return re.sub(r"\s*([(),])\s*", r"\1", t)

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        mapping = {"BIGINT": "bigint", "VARCHAR": "string", "INTEGER": "integer"}
        return mapping.get(p, p.lower())

    def normalize_default(self, raw):
        return None if raw is None else str(raw).strip()


@pytest.fixture(scope="module")
def env():
    mt = _try_dep("manifest-types", ["manifest_from_dict", "new_metadata"])
    dc = _try_dep("dialect-core", ["BaseDialect", "resolve_enforcement"])
    if mt is not None:
        from_dict = mt.manifest_from_dict
        metadata = mt.new_metadata()
    else:
        from_dict = _local_manifest_from_dict
        metadata = {"dmt_schema_version": 1, "dmt_version": "0.0.0",
                    "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "t"}
    if dc is not None:
        make_dialect = lambda: dc.BaseDialect()
    else:
        make_dialect = lambda: _StubDialect()
    return from_dict, metadata, make_dialect


CONSTRAINT_KINDS = {"add_constraint", "drop_constraint", "validate_constraint"}


def _col(name, type_text, nullable=False, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": meta, "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, primary_key,
          unique_keys, foreign_keys, original_file_path):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": unique_keys,
        "foreign_keys": foreign_keys, "checks": [], "indexes": [], "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": original_file_path,
    }


def _fk(name, columns, ref_unique_id, referenced_columns, enforcement="auto"):
    return {
        "name": name, "columns": columns, "ref_unique_id": ref_unique_id,
        "referenced_columns": referenced_columns, "on_delete": "no_action",
        "on_update": "no_action", "cardinality": "many_to_one", "optional": False,
        "enforcement": enforcement,
    }


def _key(name, columns, enforcement="auto"):
    return {"name": name, "columns": columns, "enforcement": enforcement}


def _manifest(env, project_name, nodes):
    from_dict, metadata, _ = env
    return from_dict({
        "metadata": dict(metadata),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _desired(env):
    customer = _node(
        "entity.shop.customer", "entity", "shop", "customer",
        [_col("id", "bigint"), _col("name", "string", nullable=True)],
        _key("pk_customer", ["id"], "native"), [], [], "models/customer.yml",
    )
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders",
        [_col("id", "bigint"), _col("ref", "string"), _col("customer_id", "bigint")],
        _key("pk_orders", ["id"], "native"),
        [_key("uq_orders_ref", ["ref"], "informational")],
        [_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"], "native")],
        "models/orders.yml",
    )
    return _manifest(env, "shop", [customer, orders])


def _catalog(env, fk_ref_unique_id):
    customer = _node(
        "table.core.customer", "table", None, "customer",
        [_col("id", "bigint", physical="BIGINT"),
         _col("name", "string", nullable=True, physical="VARCHAR")],
        _key("customer_pkey", ["id"]), [], [], None,
    )
    orders = _node(
        "table.core.orders", "table", None, "orders",
        [_col("id", "bigint", physical="BIGINT"),
         _col("ref", "string", physical="VARCHAR"),
         _col("customer_id", "bigint", physical="BIGINT")],
        _key("orders_id_pkey", ["ID"]),
        [_key("orders_ref_key", ["ref"])],
        [_fk("x_fk", ["customer_id"], fk_ref_unique_id, ["id"])],
        None,
    )
    return _manifest(env, None, [customer, orders])


MODES = {
    "entity.shop.customer": {"pk_customer": "native"},
    "entity.shop.orders": {
        "pk_orders": "native",
        "uq_orders_ref": "informational",
        "fk_orders_customer": "native",
    },
}


def _constraint_changes(change_set):
    return [c for c in field(change_set, "changes") if field(c, "kind") in CONSTRAINT_KINDS]


def _describe(changes):
    return [(field(c, "kind"), field(c, "unique_id"), field(c, "constraint"), field(c, "detail"))
            for c in changes]


def _detail_get(detail, key):
    if isinstance(detail, dict):
        return detail.get(key)
    return getattr(detail, key, None)


def test_structural_match_yields_no_constraint_changes(env):
    dialect = env[2]()
    cs = diff_engine.diff(_desired(env), _catalog(env, "table.core.customer"),
                          dialect, MODES)
    changes = _constraint_changes(cs)
    assert changes == [], _describe(changes)


def test_fk_referencing_other_relation_is_replaced(env):
    dialect = env[2]()
    cs = diff_engine.diff(_desired(env), _catalog(env, "table.core.client"),
                          dialect, MODES)
    changes = _constraint_changes(cs)

    adds = [c for c in changes
            if field(c, "kind") == "add_constraint"
            and field(c, "constraint") == "fk_orders_customer"]
    assert len(adds) == 1, _describe(changes)
    assert _detail_get(field(adds[0], "detail"), "mode") == "native"
    assert field(adds[0], "unique_id") == "entity.shop.orders"

    drops = [c for c in changes
             if field(c, "kind") == "drop_constraint"
             and _detail_get(field(c, "detail"), "name") == "x_fk"]
    assert len(drops) == 1, _describe(changes)

    others = [c for c in changes if c is not adds[0] and c is not drops[0]]
    assert others == [], _describe(others)