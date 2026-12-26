# hotdocs-criterion: sha256:8e8f9366edd9a50e5a24d6756258e957a473528fec8316d768cfc0a9c9e487bd
import dataclasses
import importlib.util
import sys
import types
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


def _is_mt(mod):
    return isinstance(mod, types.ModuleType) and all(
        hasattr(mod, n) for n in ("Node", "Column", "ForeignKey", "Manifest")
    )


_MT_CACHE = []


def _manifest_types():
    if _MT_CACHE:
        return _MT_CACHE[0]
    found = None
    for value in list(vars(dialect_core).values()):
        if _is_mt(value):
            found = value
            break
    if found is None:
        existing = sys.modules.get("manifest_types")
        if _is_mt(existing):
            found = existing
    if found is None:
        try:
            here = Path(dialect_core.__file__).resolve()
            gens = [p for p in here.parents if p.name == "gen"]
            candidates = []
            for g in gens:
                candidates.append(g / "manifest-types")
            candidates.append(here.parent.parent / "manifest-types")
            for base in candidates:
                flat = base / "manifest_types.py"
                pkg = base / "manifest_types" / "__init__.py"
                path = flat if flat.is_file() else pkg
                if path.is_file():
                    found = load_module(str(path), "manifest_types")
                    break
        except Exception:
            found = None
    _MT_CACHE.append(found)
    return found


def _make(cls_name, **kwargs):
    mt = _manifest_types()
    if mt is not None:
        return getattr(mt, cls_name)(**kwargs)
    return types.SimpleNamespace(**kwargs)


def _column(name, type_, nullable=True, description=""):
    mt = _manifest_types()
    if mt is not None:
        return mt.Column(name=name, type=type_, nullable=nullable, description=description)
    return types.SimpleNamespace(
        name=name, type=type_, nullable=nullable, default=None, identity=False,
        description=description, classification=None, tags=[], accepted_values=None,
        meta={}, renamed_from=None, default_sql=False,
    )


def _node(unique_id, name, columns, foreign_keys=None, description=""):
    mt = _manifest_types()
    if mt is not None:
        return mt.Node(
            unique_id=unique_id, resource_type="entity", package="shop",
            name=name, database=None, schema="core", description=description,
            columns=columns, foreign_keys=foreign_keys or [],
        )
    return types.SimpleNamespace(
        unique_id=unique_id, resource_type="entity", package="shop", name=name,
        database=None, schema="core", source_name=None, description=description,
        subject_area=None, tags=[], owner=None, meta={}, columns=columns,
        primary_key=None, unique_keys=[], foreign_keys=foreign_keys or [],
        checks=[], indexes=[], physical={}, grants=[], renamed_from=None,
        original_file_path=None,
    )


CAPS_JSON = {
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
    "drop_constraint": True, "index_blocks_alter": False, "not_valid": False,
    "max_identifier_length": 63,
}

FK_NATIVE = "FOREIGN KEY (customer_id) REFERENCES core.customer (id) ON DELETE SET NULL ON UPDATE CASCADE"
FK_PLAIN = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"


def _customer():
    return _node("entity.shop.customer", "customer",
                 [_column("id", "bigint", nullable=False)])


def _orders(foreign_keys=None, columns=None):
    cols = columns if columns is not None else [_column("customer_id", "bigint")]
    return _node("entity.shop.orders", "orders", cols, foreign_keys=foreign_keys)


def _fk(on_delete="set_null", on_update="cascade", name="fk_o_c", enforcement="auto"):
    kwargs = dict(
        name=name, columns=["customer_id"], ref_unique_id="entity.shop.customer",
        referenced_columns=["id"], on_delete=on_delete, on_update=on_update,
        enforcement=enforcement,
    )
    mt = _manifest_types()
    if mt is not None:
        return mt.ForeignKey(**kwargs)
    kwargs.update(cardinality="many_to_one", optional=False)
    return types.SimpleNamespace(**kwargs)


def _manifest():
    customer = _customer()
    orders = _orders()
    nodes = {customer.unique_id: customer, orders.unique_id: orders}
    mt = _manifest_types()
    if mt is not None:
        metadata = mt.new_metadata() if hasattr(mt, "new_metadata") else {}
        return mt.Manifest(
            metadata=metadata, project_name="shop", target_name="dev",
            adapter_type="duckdb",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes=nodes,
        )
    return types.SimpleNamespace(
        metadata={}, project_name="shop", target_name="dev", adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes, api=None, platform=None,
    )


def _bound(dialect):
    result = dialect.bind(_manifest())
    return result if result is not None else dialect


def _norm(value):
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    return value


def test_capabilities_defaults_match_document():
    caps = dialect_core.Capabilities()
    for key, expected in CAPS_JSON.items():
        assert _norm(field(caps, key)) == expected, key
    d = _bound(dialect_core.BaseDialect())
    assert d.capabilities == dialect_core.Capabilities()


def test_foreign_key_body_modes_and_actions():
    d = _bound(dialect_core.BaseDialect())
    fk = _fk()
    fk0 = _fk(on_delete="no_action", on_update="no_action")
    assert d.constraint_body("foreign_key", fk, mode="native") == FK_NATIVE
    assert d.constraint_body("foreign_key", fk, mode="informational") == FK_PLAIN
    assert d.constraint_body("foreign_key", fk0) == FK_PLAIN


def test_subclass_without_fk_actions_omits_actions():
    caps = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoFkActions(dialect_core.BaseDialect):
        capabilities = property(lambda self: caps, lambda self, value: None)

    d = _bound(NoFkActions())
    assert field(d.capabilities, "fk_actions") is False
    assert d.constraint_body("foreign_key", _fk(), mode="native") == FK_PLAIN


def test_comment_column_empty_and_described():
    d = _bound(dialect_core.BaseDialect())
    empty_col = _column("amount", "decimal(18,2)", description="")
    node = _orders(columns=[_column("customer_id", "bigint"), empty_col])
    assert list(d.comment_column(node, empty_col)) == []
    net_col = _column("amount", "decimal(18,2)", description="Net")
    node2 = _orders(columns=[_column("customer_id", "bigint"), net_col])
    assert list(d.comment_column(node2, net_col)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    base = dialect_core.Capabilities()
    modes = {k: list(v) for k, v in field(base, "modes").items()}
    modes["foreign_key"] = ["informational"]
    defaults = dict(field(base, "defaults"))
    defaults["foreign_key"] = "informational"
    caps = dataclasses.replace(base, modes=modes, defaults=defaults)
    node = _orders(foreign_keys=[_fk(name="fk_b", enforcement="native")])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors
    assert "strict_constraints" not in errors[0]