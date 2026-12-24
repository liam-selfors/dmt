# hotdocs-criterion: sha256:f775ab48af0d9389f611b2846a04669fcd7addec8854379729576755ffefd36e
"""AC-DCORE-011: BaseDialect capabilities, foreign key bodies, column comments
and resolve_enforcement's strict default (R-DCORE-005)."""

import dataclasses
import importlib.util
import sys
import types
from pathlib import Path

import pytest

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _has_types(mod):
    return all(
        hasattr(mod, n) for n in ("Manifest", "Node", "Column", "ForeignKey")
    )


def _candidate_gen_dirs():
    dirs = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in [Path.cwd()] + list(Path.cwd().resolve().parents):
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    return dirs


def _local_types():
    @dataclasses.dataclass
    class Column:
        name: str = None
        type: str = None
        nullable: bool = True
        default: object = None
        identity: bool = False
        description: str = ""
        classification: object = None
        tags: list = dataclasses.field(default_factory=list)
        accepted_values: object = None
        meta: dict = dataclasses.field(default_factory=dict)
        renamed_from: object = None
        default_sql: bool = False
        default_printed: object = None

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
        database: object = None
        schema: str = None
        source_name: object = None
        description: str = ""
        subject_area: object = None
        tags: list = dataclasses.field(default_factory=list)
        owner: object = None
        meta: dict = dataclasses.field(default_factory=dict)
        columns: list = dataclasses.field(default_factory=list)
        primary_key: object = None
        unique_keys: list = dataclasses.field(default_factory=list)
        foreign_keys: list = dataclasses.field(default_factory=list)
        checks: list = dataclasses.field(default_factory=list)
        indexes: list = dataclasses.field(default_factory=list)
        physical: dict = dataclasses.field(default_factory=dict)
        grants: list = dataclasses.field(default_factory=list)
        renamed_from: object = None
        original_file_path: object = None

    @dataclasses.dataclass
    class Manifest:
        metadata: dict = dataclasses.field(default_factory=dict)
        project_name: object = None
        target_name: object = None
        adapter_type: object = None
        defaults: dict = dataclasses.field(default_factory=dict)
        nodes: dict = dataclasses.field(default_factory=dict)
        api: object = None

    ns = types.SimpleNamespace(
        Column=Column, ForeignKey=ForeignKey, Node=Node, Manifest=Manifest
    )
    return ns


_MT = None


def _mt():
    global _MT
    if _MT is not None:
        return _MT
    existing = sys.modules.get("manifest_types")
    if existing is not None and _has_types(existing):
        _MT = existing
        return _MT
    for value in vars(dialect_core).values():
        if isinstance(value, types.ModuleType) and _has_types(value):
            _MT = value
            return _MT
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
        if path.is_file():
            try:
                mod = load_module(str(path), "manifest_types")
                if _has_types(mod):
                    _MT = mod
                    return _MT
            except Exception:
                pass
    _MT = _local_types()
    return _MT


EXPECTED_CAPS = {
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
    "inline": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
    "alter_add": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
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
    "not_valid": False,
    "max_identifier_length": 63,
}


def _column(name, type_="bigint", description=""):
    return _mt().Column(
        name=name,
        type=type_,
        nullable=True,
        default=None,
        identity=False,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _node(name, columns, foreign_keys=None, description=""):
    return _mt().Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description=description,
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=list(foreign_keys or []),
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _fk(name, on_delete, on_update, enforcement="auto"):
    return _mt().ForeignKey(
        name=name,
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
        on_delete=on_delete,
        on_update=on_update,
        cardinality="many_to_one",
        optional=False,
        enforcement=enforcement,
    )


def _manifest():
    customer = _node("customer", [_column("id")])
    orders = _node("orders", [_column("customer_id")])
    return _mt().Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


PLAIN = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"


def _bound_dialect():
    d = dialect_core.BaseDialect()
    returned = d.bind(_manifest())
    assert returned is d
    return d


def test_capabilities_defaults_match_data_document():
    caps = dialect_core.Capabilities()
    for name, expected in EXPECTED_CAPS.items():
        actual = field(caps, name)
        if isinstance(expected, dict):
            actual = dict(actual)
            if name == "modes":
                actual = {k: list(v) for k, v in actual.items()}
        assert actual == expected, name
    d = _bound_dialect()
    assert d.capabilities == dialect_core.Capabilities()


def test_foreign_key_body_actions_only_native():
    d = _bound_dialect()
    fk = _fk("fk_o_c", "set_null", "cascade")
    fk0 = _fk("fk_o_c", "no_action", "no_action")
    first = d.constraint_body("foreign_key", fk, mode="native")
    second = d.constraint_body("foreign_key", fk, mode="informational")
    third = d.constraint_body("foreign_key", fk0)
    assert first == PLAIN + " ON DELETE SET NULL ON UPDATE CASCADE"
    assert second == PLAIN
    assert third == PLAIN


def test_foreign_key_body_without_fk_actions_capability():
    no_actions_caps = dataclasses.replace(
        dialect_core.Capabilities(), fk_actions=False
    )

    class NoActions(dialect_core.BaseDialect):
        capabilities = no_actions_caps

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.__dict__["capabilities"] = no_actions_caps
            except Exception:
                pass

    d = NoActions()
    d.bind(_manifest())
    assert field(d.capabilities, "fk_actions") is False
    fk = _fk("fk_o_c", "set_null", "cascade")
    assert d.constraint_body("foreign_key", fk, mode="native") == PLAIN


def test_comment_column_empty_and_set():
    d = _bound_dialect()
    empty_col = _column("amount", "decimal(18,2)", "")
    node = _node("orders", [_column("customer_id"), empty_col], description="")
    assert list(d.comment_column(node, empty_col)) == []

    net_col = _column("amount", "decimal(18,2)", "Net")
    node2 = _node("orders", [_column("customer_id"), net_col], description="")
    assert list(d.comment_column(node2, net_col)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    fk_b = _fk("fk_b", "no_action", "no_action", enforcement="native")
    node = _node("orders", [_column("customer_id")], foreign_keys=[fk_b])
    base = dialect_core.Capabilities()
    modes = {k: list(v) for k, v in dict(field(base, "modes")).items()}
    modes["foreign_key"] = ["informational"]
    caps = dataclasses.replace(base, modes=modes)
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors