# hotdocs-criterion: sha256:cb6d8eb369255691af3cd9106d3e477fd074190cf4a38084b4c2db2f10111358
"""AC-DIFF-006: structural constraint matching (R-DIFF-006)."""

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


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Locating dependencies
# ---------------------------------------------------------------------------

def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve() / "x")
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _loaded_modules():
    mods = []
    for m in list(sys.modules.values()):
        if isinstance(m, types.ModuleType):
            mods.append(m)
    for v in list(vars(diff_engine).values()):
        if isinstance(v, types.ModuleType):
            mods.append(v)
    return mods


def _find_loaded(attrs):
    for m in _loaded_modules():
        try:
            if all(hasattr(m, a) for a in attrs):
                return m
        except Exception:
            continue
    return None


def _load_dep(slug, attrs):
    found = _find_loaded(attrs)
    if found is not None:
        return found
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        try:
            return load_module(str(path), module_name)
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# Fallback types mirroring manifest-types' documented dataclasses
# ---------------------------------------------------------------------------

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


def _fallback_manifest_from_dict(d):
    nodes = {}
    for uid, n in d["nodes"].items():
        nd = dict(n)
        nd["columns"] = [_Column(**c) for c in n["columns"]]
        nd["primary_key"] = _KeyConstraint(**n["primary_key"]) if n["primary_key"] else None
        nd["unique_keys"] = [_KeyConstraint(**k) for k in n["unique_keys"]]
        nd["foreign_keys"] = [_ForeignKey(**k) for k in n["foreign_keys"]]
        nodes[uid] = _Node(**nd)
    return _Manifest(
        metadata=d["metadata"], project_name=d["project_name"],
        target_name=d["target_name"], adapter_type=d["adapter_type"],
        defaults=d["defaults"], nodes=nodes,
    )


_FALLBACK_MT = types.SimpleNamespace(
    manifest_from_dict=_fallback_manifest_from_dict,
    new_metadata=lambda: {
        "dmt_schema_version": 1, "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test",
    },
)


class _FallbackDialect:
    """Minimal ANSI dialect following dialect-core's documented BaseDialect."""

    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        kinds = ("primary_key", "unique", "foreign_key", "check")
        self.capabilities = types.SimpleNamespace(
            dialect="ansi",
            modes={k: ["native"] for k in kinds},
            defaults={k: "native" for k in kinds},
            inline={k: True for k in kinds},
            alter_add={k: True for k in kinds},
            fk_actions=True, transactional_ddl=True, indexes=True,
            identity=True, comments=True, grants=True, rename_column=True,
            rename_table=True, alter_type=True, constraint_names=True,
            drop_constraint=True, index_blocks_alter=False,
            max_identifier_length=63,
        )
        self._manifest = None

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def quote_identifier(self, name):
        return name

    def relation(self, node):
        parts = [p for p in (node.database, node.schema, node.name) if p]
        return ".".join(parts)

    def normalize_physical(self, text):
        t = re.sub(r"\s+", " ", str(text).upper()).strip()
        return re.sub(r"\s*([(),])\s*", r"\1", t)

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        table = {"BIGINT": "bigint", "INTEGER": "integer", "VARCHAR": "string",
                 "SMALLINT": "smallint", "BOOLEAN": "boolean", "DATE": "date"}
        if p in table:
            return table[p]
        raise ValueError(p)

    def render_type(self, type_text):
        table = {"bigint": "BIGINT", "integer": "INTEGER", "string": "VARCHAR",
                 "smallint": "SMALLINT", "boolean": "BOOLEAN", "date": "DATE"}
        return table.get(type_text, str(type_text).upper())

    def normalize_default(self, raw):
        return raw

    def render_default(self, text):
        return text


@pytest.fixture(scope="module")
def deps():
    mt = _load_dep("manifest-types", ("manifest_from_dict", "new_metadata", "relation_key"))
    dc = _load_dep("dialect-core", ("BaseDialect", "resolve_enforcement"))
    if mt is None:
        mt = _FALLBACK_MT
    dialect = dc.BaseDialect() if dc is not None else _FallbackDialect()
    return mt, dialect


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------

def _column(name, type_text, nullable, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": meta, "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, primary_key,
          unique_keys, foreign_keys, original_file_path):
    return {
        "unique_id": unique_id, "resource_type": resource_type,
        "package": package, "name": name, "database": None, "schema": "core",
        "source_name": None, "description": "", "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": primary_key, "unique_keys": unique_keys,
        "foreign_keys": foreign_keys, "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _key(name, columns, enforcement="auto"):
    return {"name": name, "columns": columns, "enforcement": enforcement}


def _fk(name, columns, ref_unique_id, referenced_columns, enforcement="auto"):
    return {
        "name": name, "columns": columns, "ref_unique_id": ref_unique_id,
        "referenced_columns": referenced_columns, "on_delete": "no_action",
        "on_update": "no_action", "cardinality": "many_to_one",
        "optional": False, "enforcement": enforcement,
    }


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _desired(mt):
    customer = _node(
        "entity.shop.customer", "entity", "shop", "customer",
        [_column("id", "bigint", False)],
        _key("pk_customer", ["id"], "native"),
        [], [], "models/customer.yml",
    )
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders",
        [
            _column("id", "bigint", False),
            _column("ref", "string", True),
            _column("customer_id", "bigint", True),
        ],
        _key("pk_orders", ["id"], "native"),
        [_key("uq_orders_ref", ["ref"], "informational")],
        [_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer",
             ["id"], "native")],
        "models/orders.yml",
    )
    return _manifest(mt, "shop", [customer, orders])


def _catalog(mt, fk_target_table):
    customer = _node(
        "table.core.customer", "table", None, "customer",
        [_column("id", "bigint", False, "BIGINT")],
        _key("customer_pkey", ["id"]), [], [], None,
    )
    client = _node(
        "table.core.client", "table", None, "client",
        [_column("id", "bigint", False, "BIGINT")],
        _key("client_pkey", ["id"]), [], [], None,
    )
    orders = _node(
        "table.core.orders", "table", None, "orders",
        [
            _column("id", "bigint", False, "BIGINT"),
            _column("ref", "string", True, "VARCHAR"),
            _column("customer_id", "bigint", True, "BIGINT"),
        ],
        _key("orders_id_pkey", ["ID"]),
        [_key("orders_ref_key", ["ref"])],
        [_fk("x_fk", ["customer_id"], "table.core." + fk_target_table, ["id"])],
        None,
    )
    return _manifest(mt, None, [customer, client, orders])


MODES = {
    "entity.shop.orders": {
        "pk_orders": "native",
        "uq_orders_ref": "informational",
        "fk_orders_customer": "native",
    },
    "entity.shop.customer": {"pk_customer": "native"},
}


def _detail(c):
    d = field(c, "detail")
    return d if isinstance(d, dict) else {}


def _constraint_changes(change_set):
    return [
        c for c in field(change_set, "changes")
        if field(c, "kind") in ("add_constraint", "drop_constraint")
    ]


def _summary(changes):
    return [
        (field(c, "kind"), field(c, "constraint"), field(c, "detail"))
        for c in changes
    ]


def test_structurally_matching_constraints_produce_no_changes(deps):
    mt, dialect = deps
    cs = diff_engine.diff(_desired(mt), _catalog(mt, "customer"), dialect, MODES)
    changes = _constraint_changes(cs)
    assert changes == [], _summary(changes)


def test_fk_with_different_referenced_relation_is_replaced(deps):
    mt, dialect = deps
    cs = diff_engine.diff(_desired(mt), _catalog(mt, "client"), dialect, MODES)
    changes = _constraint_changes(cs)
    summary = _summary(changes)

    adds = [
        c for c in changes
        if field(c, "kind") == "add_constraint"
        and field(c, "constraint") == "fk_orders_customer"
    ]
    assert len(adds) == 1, summary
    assert _detail(adds[0]).get("mode") == "native", summary

    drops = [
        c for c in changes
        if field(c, "kind") == "drop_constraint"
        and _detail(c).get("name") == "x_fk"
    ]
    assert len(drops) == 1, summary

    # The primary key and unique key still match structurally.
    for c in changes:
        assert field(c, "constraint") not in ("pk_orders", "uq_orders_ref"), summary
        assert _detail(c).get("name") not in ("orders_id_pkey", "orders_ref_key"), summary