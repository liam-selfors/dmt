# hotdocs-criterion: sha256:966cc88664d48f4f03e2809ad25600ed4425e72e71bedbaa87165ca5357f1108
import dataclasses
import importlib.util
import sys
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(path, "manifest_types")


MT = _manifest_types()

CUSTOMER_ID = "entity.shop.customer"
ORDERS_ID = "entity.shop.orders"

EXPECTED_CAPS = {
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
    "drop_constraint": True, "max_identifier_length": 63,
}

FK_BARE = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
FK_FULL = FK_BARE + " ON DELETE SET NULL ON UPDATE CASCADE"


def _node(uid, name, columns, foreign_keys=None, description=""):
    return MT.Node(
        unique_id=uid,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        description=description,
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=list(foreign_keys or []),
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        original_file_path="models/" + name + ".yml",
    )


def _manifest():
    customer = _node(CUSTOMER_ID, "customer", [MT.Column(name="id", type="bigint")])
    orders = _node(ORDERS_ID, "orders", [MT.Column(name="customer_id", type="bigint")])
    return MT.Manifest(
        metadata={"dmt_schema_version": 1, "dmt_version": "0.1.0",
                  "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={CUSTOMER_ID: customer, ORDERS_ID: orders},
    )


def _fk(name="fk_o_c", on_delete="set_null", on_update="cascade", enforcement="auto"):
    return MT.ForeignKey(
        name=name,
        columns=["customer_id"],
        ref_unique_id=CUSTOMER_ID,
        referenced_columns=["id"],
        on_delete=on_delete,
        on_update=on_update,
        cardinality="many_to_one",
        optional=False,
        enforcement=enforcement,
    )


def _dialect():
    d = dialect_core.BaseDialect()
    bound = d.bind(_manifest())
    assert bound is d
    return d


def test_capabilities_defaults_match_document():
    caps = dialect_core.Capabilities()
    for name, expected in EXPECTED_CAPS.items():
        assert field(caps, name) == expected, name
    d = _dialect()
    assert d.capabilities == dialect_core.Capabilities()


def test_foreign_key_body_modes_and_no_action():
    d = _dialect()
    fk = _fk()
    fk0 = _fk(on_delete="no_action", on_update="no_action")
    assert d.constraint_body("foreign_key", fk, mode="native") == FK_FULL
    assert d.constraint_body("foreign_key", fk, mode="informational") == FK_BARE
    assert d.constraint_body("foreign_key", fk0) == FK_BARE


NO_ACTIONS_CAPS = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)


class NoFkActionsDialect(dialect_core.BaseDialect):
    capabilities = NO_ACTIONS_CAPS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.capabilities = NO_ACTIONS_CAPS


def test_foreign_key_body_without_fk_actions():
    d = NoFkActionsDialect()
    d.bind(_manifest())
    assert field(d.capabilities, "fk_actions") is False
    assert d.constraint_body("foreign_key", _fk(), mode="native") == FK_BARE


def test_comment_column_empty_and_set():
    d = _dialect()
    col_empty = MT.Column(name="amount", type="decimal(18,2)", description="")
    node1 = _node(ORDERS_ID, "orders", [col_empty], description="")
    assert d.comment_column(node1, col_empty) == []

    col_net = MT.Column(name="amount", type="decimal(18,2)", description="Net")
    node2 = _node(ORDERS_ID, "orders", [col_net], description="")
    assert d.comment_column(node2, col_net) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_unsupported_native_without_strict():
    base = dialect_core.Capabilities()
    modes = dict(field(base, "modes"))
    modes["foreign_key"] = ["informational"]
    defaults = dict(field(base, "defaults"))
    defaults["foreign_key"] = "informational"
    caps = dataclasses.replace(base, modes=modes, defaults=defaults)

    fk_b = _fk(name="fk_b", on_delete="no_action", on_update="no_action",
               enforcement="native")
    node = _node(ORDERS_ID, "orders",
                 [MT.Column(name="customer_id", type="bigint")],
                 foreign_keys=[fk_b])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = field(result, "errors")
    assert len(errors) == 1