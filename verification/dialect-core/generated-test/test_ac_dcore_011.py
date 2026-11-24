# hotdocs-criterion: sha256:f4d38fdc3249858c1b14ff68b3f3231af4d35b1181a03ed8b88aa3322a0ac107
import dataclasses
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


_MT_CACHE = {}


def _manifest_types():
    if "mt" in _MT_CACHE:
        return _MT_CACHE["mt"]
    mt = None
    try:
        candidates = []
        for p in Path(dialect_core.__file__).resolve().parents:
            if p.name == "gen":
                candidates.append(p)
                break
        candidates.append(Path.cwd() / "gen")
        for gen in candidates:
            base = gen / "manifest-types"
            flat = base / "manifest_types.py"
            pkg = base / "manifest_types" / "__init__.py"
            path = flat if flat.is_file() else pkg
            if path.is_file():
                mt = load_module(path, "manifest_types")
                break
    except Exception:
        mt = None
    _MT_CACHE["mt"] = mt
    return mt


def _norm(value):
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    return value


EXPECTED_CAPS = {
    "dialect": "ansi",
    "modes": {"primary_key": ["native"], "unique": ["native"],
              "foreign_key": ["native"], "check": ["native"]},
    "defaults": {"primary_key": "native", "unique": "native",
                 "foreign_key": "native", "check": "native"},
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
    "max_identifier_length": 63,
}


def _column(name, type_, nullable=True, description=""):
    kwargs = dict(
        name=name, type=type_, nullable=nullable, default=None, identity=False,
        description=description, classification=None, tags=[],
        accepted_values=None, meta={}, renamed_from=None,
    )
    mt = _manifest_types()
    if mt is not None:
        return mt.Column(**kwargs)
    return SimpleNamespace(**kwargs)


def _foreign_key(name, on_delete="no_action", on_update="no_action", enforcement="auto"):
    kwargs = dict(
        name=name, columns=["customer_id"], ref_unique_id="entity.shop.customer",
        referenced_columns=["id"], on_delete=on_delete, on_update=on_update,
        cardinality="many_to_one", optional=False, enforcement=enforcement,
    )
    mt = _manifest_types()
    if mt is not None:
        return mt.ForeignKey(**kwargs)
    return SimpleNamespace(**kwargs)


def _node(unique_id, name, columns, foreign_keys=None, description=""):
    kwargs = dict(
        unique_id=unique_id, resource_type="entity", package="shop", name=name,
        database=None, schema="core", source_name=None, description=description,
        subject_area=None, tags=[], owner=None, meta={}, columns=list(columns),
        primary_key=None, unique_keys=[], foreign_keys=list(foreign_keys or []),
        checks=[], indexes=[], physical={}, grants=[], renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )
    mt = _manifest_types()
    if mt is not None:
        return mt.Node(**kwargs)
    return SimpleNamespace(**kwargs)


def _customer_node():
    return _node("entity.shop.customer", "customer",
                 [_column("id", "bigint", nullable=False)])


def _orders_node(columns=None, foreign_keys=None, description=""):
    if columns is None:
        columns = [_column("customer_id", "bigint")]
    return _node("entity.shop.orders", "orders", columns,
                 foreign_keys=foreign_keys, description=description)


def _manifest():
    customer = _customer_node()
    orders = _orders_node()
    kwargs = dict(
        metadata={"dmt_schema_version": 1, "dmt_version": "0.1.0",
                  "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    mt = _manifest_types()
    if mt is not None:
        return mt.Manifest(**kwargs)
    return SimpleNamespace(**kwargs)


def _fk():
    return _foreign_key("fk_o_c", on_delete="set_null", on_update="cascade")


def _fk0():
    return _foreign_key("fk_o_c", on_delete="no_action", on_update="no_action")


def _bound_dialect():
    d = dialect_core.BaseDialect()
    result = d.bind(_manifest())
    assert result is d
    return d


def test_capabilities_defaults_match_document():
    caps = dialect_core.Capabilities()
    for name, expected in EXPECTED_CAPS.items():
        assert _norm(field(caps, name)) == expected, name
    for name in ("fk_actions", "transactional_ddl", "indexes", "identity", "comments",
                 "grants", "rename_column", "rename_table", "alter_type",
                 "constraint_names", "drop_constraint"):
        assert field(caps, name) is True, name
    assert field(caps, "dialect") == "ansi"
    assert field(caps, "max_identifier_length") == 63
    d = _bound_dialect()
    assert d.capabilities == dialect_core.Capabilities()


def test_constraint_body_foreign_key_actions():
    d = _bound_dialect()
    native = d.constraint_body("foreign_key", _fk(), mode="native")
    informational = d.constraint_body("foreign_key", _fk(), mode="informational")
    no_action = d.constraint_body("foreign_key", _fk0())
    assert native == (
        "FOREIGN KEY (customer_id) REFERENCES core.customer (id) "
        "ON DELETE SET NULL ON UPDATE CASCADE"
    )
    assert informational == "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
    assert no_action == "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"


def test_constraint_body_without_fk_actions_capability():
    no_actions_caps = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActionsDialect(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return no_actions_caps

        @capabilities.setter
        def capabilities(self, value):
            pass

    d = NoActionsDialect()
    d.bind(_manifest())
    assert field(d.capabilities, "fk_actions") is False
    body = d.constraint_body("foreign_key", _fk(), mode="native")
    assert body == "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"


def test_comment_column_empty_and_described():
    d = _bound_dialect()
    empty_col = _column("amount", "decimal(18,2)", description="")
    node = _orders_node(
        columns=[_column("customer_id", "bigint"), empty_col],
        description="",
    )
    assert list(d.comment_column(node, empty_col)) == []

    net_col = _column("amount", "decimal(18,2)", description="Net")
    node2 = _orders_node(
        columns=[_column("customer_id", "bigint"), net_col],
        description="",
    )
    assert list(d.comment_column(node2, net_col)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    base = dialect_core.Capabilities()
    modes = dict(_norm(field(base, "modes")))
    modes["foreign_key"] = ["informational"]
    defaults = dict(_norm(field(base, "defaults")))
    defaults["foreign_key"] = "informational"
    caps = dataclasses.replace(base, modes=modes, defaults=defaults)

    fk_b = _foreign_key("fk_b", enforcement="native")
    node = _orders_node(foreign_keys=[fk_b])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors