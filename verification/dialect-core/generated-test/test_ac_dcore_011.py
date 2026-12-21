# hotdocs-criterion: sha256:f8da0fbce376e6d2f5ef48af5060ec4d9bbe893fa8b6a6323f25b9ab04138959
"""AC-DCORE-011 (covers R-DCORE-005): BaseDialect capabilities, foreign key
bodies, column comments and the non-strict default of resolve_enforcement."""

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

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_REQUIRED = ("Node", "Column", "ForeignKey", "Manifest", "new_metadata")


def _looks_like_manifest_types(mod):
    try:
        return mod is not None and all(hasattr(mod, n) for n in _REQUIRED)
    except Exception:
        return False


def _scan_loaded():
    found = []
    for mod in list(sys.modules.values()):
        if _looks_like_manifest_types(mod):
            found.append(mod)
    if not found:
        return None
    for mod in found:
        if "manifest_types" in str(getattr(mod, "__name__", "")):
            return mod
    for mod in found:
        if "manifest_types" in str(getattr(mod, "__file__", "")):
            return mod
    return found[0]


def _from_catalog():
    # build_catalog returns a manifest-types Manifest: its class leads to the
    # very module the component under test uses.
    try:
        manifest = dialect_core.BaseDialect().build_catalog({})
    except Exception:
        return None
    try:
        mod = sys.modules.get(type(manifest).__module__)
    except Exception:
        mod = None
    if _looks_like_manifest_types(mod):
        return mod
    return _scan_loaded()


def _from_files():
    starts = []
    for origin in (getattr(dialect_core, "__file__", None), __file__, os.getcwd()):
        if not origin:
            continue
        try:
            p = Path(origin).resolve()
        except Exception:
            continue
        starts.append(p)
        starts.extend(p.parents)
    seen = set()
    for p in starts:
        if p in seen:
            continue
        seen.add(p)
        bases = [p / "gen" / "manifest-types"]
        if p.name == "gen":
            bases.append(p / "manifest-types")
        for base in bases:
            for path in (
                base / "manifest_types.py",
                base / "manifest_types" / "__init__.py",
            ):
                if path.is_file():
                    try:
                        mod = load_module(str(path), "manifest_types")
                    except Exception:
                        continue
                    if _looks_like_manifest_types(mod):
                        return mod
    return None


def _standins():
    # Last resort: dataclasses with exactly the documented manifest-types
    # fields and defaults.
    @dataclass
    class Column:
        name: Optional[str] = None
        type: Optional[str] = None
        nullable: bool = True
        default: Optional[str] = None
        identity: bool = False
        description: str = ""
        classification: Optional[str] = None
        tags: list = dc_field(default_factory=list)
        accepted_values: Any = None
        meta: dict = dc_field(default_factory=dict)
        renamed_from: Optional[str] = None

    @dataclass
    class ForeignKey:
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
    class Node:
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
    class Manifest:
        metadata: dict = dc_field(default_factory=dict)
        project_name: Optional[str] = None
        target_name: Optional[str] = None
        adapter_type: Optional[str] = None
        defaults: dict = dc_field(default_factory=dict)
        nodes: dict = dc_field(default_factory=dict)

    def new_metadata():
        return {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        }

    return types.SimpleNamespace(
        Column=Column,
        ForeignKey=ForeignKey,
        Node=Node,
        Manifest=Manifest,
        new_metadata=new_metadata,
    )


_MT_CACHE = []


def _manifest_types():
    if _MT_CACHE:
        return _MT_CACHE[0]
    mod = _scan_loaded()
    if mod is None:
        mod = _from_catalog()
    if mod is None:
        mod = _from_files()
    if mod is None:
        mod = _standins()
    _MT_CACHE.append(mod)
    return mod


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


EXPECTED_CAPABILITIES = {
    "dialect": "ansi",
    "modes": {
        "primary_key": ["native"],
        "unique": ["native"],
        "foreign_key": ["native"],
        "check": ["native"],
    },
    "defaults": {
        "primary_key": "native",
        "unique": "native",
        "foreign_key": "native",
        "check": "native",
    },
    "inline": {
        "primary_key": True,
        "unique": True,
        "foreign_key": True,
        "check": True,
    },
    "alter_add": {
        "primary_key": True,
        "unique": True,
        "foreign_key": True,
        "check": True,
    },
    "fk_actions": True,
    "transactional_ddl": True,
    "indexes": True,
    "identity": True,
    "comments": True,
    "grants": True,
    "rename_column": True,
    "rename_table": True,
    "alter_type": True,
    "constraint_names": True,
    "drop_constraint": True,
    "index_blocks_alter": False,
    "max_identifier_length": 63,
}

CUSTOMER_ID = "entity.shop.customer"
ORDERS_ID = "entity.shop.orders"
PLAIN_FK = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"


@pytest.fixture
def mt():
    return _manifest_types()


def _customer(mt):
    return mt.Node(
        unique_id=CUSTOMER_ID,
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[mt.Column(name="id", type="bigint")],
    )


def _orders(mt, columns=None, foreign_keys=None):
    return mt.Node(
        unique_id=ORDERS_ID,
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="",
        columns=columns
        if columns is not None
        else [mt.Column(name="customer_id", type="bigint")],
        foreign_keys=foreign_keys if foreign_keys is not None else [],
    )


def _manifest(mt):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={CUSTOMER_ID: _customer(mt), ORDERS_ID: _orders(mt)},
    )


def _fk(mt, on_delete, on_update):
    return mt.ForeignKey(
        name="fk_o_c",
        columns=["customer_id"],
        ref_unique_id=CUSTOMER_ID,
        referenced_columns=["id"],
        on_delete=on_delete,
        on_update=on_update,
    )


def test_capabilities_defaults_equal_data_document(mt):
    caps = dialect_core.Capabilities()
    for name, expected in EXPECTED_CAPABILITIES.items():
        assert field(caps, name) == expected, name
    if dataclasses.is_dataclass(caps):
        names = {f.name for f in dataclasses.fields(caps)}
        assert names == set(EXPECTED_CAPABILITIES)

    d = dialect_core.BaseDialect()
    d.bind(_manifest(mt))
    assert d.capabilities == dialect_core.Capabilities()


def test_foreign_key_body_actions_by_mode(mt):
    d = dialect_core.BaseDialect()
    d.bind(_manifest(mt))
    fk = _fk(mt, "set_null", "cascade")
    fk0 = _fk(mt, "no_action", "no_action")

    native = d.constraint_body("foreign_key", fk, mode="native")
    informational = d.constraint_body("foreign_key", fk, mode="informational")
    plain = d.constraint_body("foreign_key", fk0)

    assert native == (
        "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
        " ON DELETE SET NULL ON UPDATE CASCADE"
    )
    assert informational == PLAIN_FK
    assert plain == PLAIN_FK


def test_foreign_key_body_without_fk_actions(mt):
    no_actions = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActionsDialect(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return no_actions

        @capabilities.setter
        def capabilities(self, value):
            pass

    d = NoActionsDialect()
    d.bind(_manifest(mt))
    assert field(d.capabilities, "fk_actions") is False
    fk = _fk(mt, "set_null", "cascade")
    assert d.constraint_body("foreign_key", fk, mode="native") == PLAIN_FK


def test_comment_column_empty_and_described(mt):
    d = dialect_core.BaseDialect()
    d.bind(_manifest(mt))

    empty_col = mt.Column(name="amount", type="decimal(18,2)", description="")
    node_empty = _orders(mt, columns=[empty_col])
    assert list(d.comment_column(node_empty, empty_col)) == []

    net_col = mt.Column(name="amount", type="decimal(18,2)", description="Net")
    node_net = _orders(mt, columns=[net_col])
    assert list(d.comment_column(node_net, net_col)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_to_false(mt):
    fk_b = mt.ForeignKey(
        name="fk_b",
        columns=["customer_id"],
        ref_unique_id=CUSTOMER_ID,
        referenced_columns=["id"],
        enforcement="native",
    )
    node = _orders(mt, foreign_keys=[fk_b])

    base = dialect_core.Capabilities()
    modes = copy.deepcopy(field(base, "modes"))
    modes["foreign_key"] = ["informational"]
    caps = dataclasses.replace(base, modes=modes)

    resolved = dialect_core.resolve_enforcement(node, caps)
    errors = field(resolved, "errors")
    assert len(errors) == 1