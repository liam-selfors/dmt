# hotdocs-criterion: sha256:f63ae20cd5723915ac8ef689bf127764c034943504aa1662c333c1c3a27c21db
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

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


_MT_CACHE = {}


def _manifest_types():
    if "mt" in _MT_CACHE:
        return _MT_CACHE["mt"]
    mt = None
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node"):
        mt = existing
    if mt is None:
        try:
            gen = None
            for p in Path(dialect_core.__file__).resolve().parents:
                if p.name == "gen":
                    gen = p
                    break
            if gen is not None:
                base = gen / "manifest-types"
                flat = base / "manifest_types.py"
                pkg = base / "manifest_types" / "__init__.py"
                path = flat if flat.is_file() else pkg
                if path.is_file():
                    mt = load_module(str(path), "manifest_types")
        except Exception:
            mt = None
    if mt is not None and not all(
        hasattr(mt, n) for n in ("Node", "Column", "ForeignKey", "Manifest")
    ):
        mt = None
    _MT_CACHE["mt"] = mt
    return mt


def _build(cls_name, **kwargs):
    mt = _manifest_types()
    if mt is not None:
        try:
            return getattr(mt, cls_name)(**kwargs)
        except Exception:
            pass
    return SimpleNamespace(**kwargs)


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
    "inline": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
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
    "not_valid": False,
    "max_identifier_length": 63,
}


def make_column(name, type_, description=""):
    return _build(
        "Column",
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


def make_fk(on_delete, on_update, name="fk_o_c", enforcement="auto"):
    return _build(
        "ForeignKey",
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


def make_node(unique_id, name, columns, description="", foreign_keys=None):
    return _build(
        "Node",
        unique_id=unique_id,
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
        columns=list(columns),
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


def make_manifest():
    customer = make_node(
        "entity.shop.customer", "customer", [make_column("id", "bigint")]
    )
    orders = make_node(
        "entity.shop.orders", "orders", [make_column("customer_id", "bigint")]
    )
    return _build(
        "Manifest",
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
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )


@pytest.fixture
def d():
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(make_manifest())
    assert bound is dialect
    return dialect


FK_NATIVE = (
    "FOREIGN KEY (customer_id) REFERENCES core.customer (id) "
    "ON DELETE SET NULL ON UPDATE CASCADE"
)
FK_PLAIN = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"


def test_capabilities_defaults(d):
    caps = dialect_core.Capabilities()
    for name, expected in EXPECTED_CAPABILITIES.items():
        assert field(caps, name) == expected, name
    assert d.capabilities == dialect_core.Capabilities()


def test_foreign_key_body(d):
    fk = make_fk("set_null", "cascade")
    fk0 = make_fk("no_action", "no_action")
    assert d.constraint_body("foreign_key", fk, mode="native") == FK_NATIVE
    assert d.constraint_body("foreign_key", fk, mode="informational") == FK_PLAIN
    assert d.constraint_body("foreign_key", fk0) == FK_PLAIN


def test_foreign_key_body_without_fk_actions():
    no_actions = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoFkActions(dialect_core.BaseDialect):
        capabilities = no_actions

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.capabilities = no_actions
            except AttributeError:
                pass

    dialect = NoFkActions()
    dialect.bind(make_manifest())
    assert field(dialect.capabilities, "fk_actions") is False
    fk = make_fk("set_null", "cascade")
    assert dialect.constraint_body("foreign_key", fk, mode="native") == FK_PLAIN


def test_comment_column(d):
    empty_col = make_column("amount", "decimal(18,2)", description="")
    node = make_node("entity.shop.orders", "orders", [empty_col], description="")
    assert list(d.comment_column(node, empty_col)) == []

    net_col = make_column("amount", "decimal(18,2)", description="Net")
    node2 = make_node("entity.shop.orders", "orders", [net_col], description="")
    assert list(d.comment_column(node2, net_col)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    fk_b = make_fk("no_action", "no_action", name="fk_b", enforcement="native")
    node = make_node(
        "entity.shop.orders",
        "orders",
        [make_column("customer_id", "bigint")],
        foreign_keys=[fk_b],
    )
    base = dialect_core.Capabilities()
    modes = dict(field(base, "modes"))
    modes["foreign_key"] = ["informational"]
    caps = dataclasses.replace(base, modes=modes)
    result = dialect_core.resolve_enforcement(node, caps)
    errors = field(result, "errors")
    assert len(errors) == 1, errors