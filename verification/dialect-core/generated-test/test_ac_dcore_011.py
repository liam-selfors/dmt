# hotdocs-criterion: sha256:2ddfba5b0a6214fa83d9a9f5944952fc6bfaf7f001380aa7504fe7868105de97
import dataclasses
import importlib.util
import os
import sys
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


def _is_mt(module):
    return module is not None and all(
        hasattr(module, n) for n in ("Node", "Column", "ForeignKey", "Manifest")
    )


def _candidate_gen_dirs():
    dirs = []
    here = Path(__file__).resolve()
    for p in here.parents:
        g = p / "gen"
        if g.is_dir():
            dirs.append(g)
    try:
        dc = Path(dialect_core.__file__).resolve()
        for p in dc.parents:
            if p.name == "gen":
                dirs.append(p)
            g = p / "gen"
            if g.is_dir():
                dirs.append(g)
    except Exception:
        pass
    cwd_gen = Path(os.getcwd()) / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


_MT = None


def _manifest_types():
    global _MT
    if _MT is not None:
        return _MT
    existing = sys.modules.get("manifest_types")
    if _is_mt(existing):
        _MT = existing
        return _MT
    for value in vars(dialect_core).values():
        if isinstance(value, type(sys)) and _is_mt(value):
            _MT = value
            return _MT
    for g in _candidate_gen_dirs():
        base = g / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            _MT = load_module(str(path), "manifest_types")
            return _MT
    pytest.fail("manifest_types could not be located")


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
    "fk_actions": True, "transactional_ddl": True, "indexes": True,
    "identity": True, "comments": True, "grants": True, "rename_column": True,
    "rename_table": True, "alter_type": True, "constraint_names": True,
    "drop_constraint": True, "index_blocks_alter": False,
    "max_identifier_length": 63,
}


def _fk(name="fk_o_c", on_delete="set_null", on_update="cascade", enforcement="auto"):
    mt = _manifest_types()
    return mt.ForeignKey(
        name=name,
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
        on_delete=on_delete,
        on_update=on_update,
        enforcement=enforcement,
    )


def _customer():
    mt = _manifest_types()
    return mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
    )


def _orders(columns=None, foreign_keys=None, description=""):
    mt = _manifest_types()
    if columns is None:
        columns = [mt.Column(name="customer_id", type="bigint")]
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description=description,
        columns=columns,
        foreign_keys=foreign_keys if foreign_keys is not None else [],
    )


def _manifest():
    mt = _manifest_types()
    customer = _customer()
    orders = _orders()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def _dialect():
    d = dialect_core.BaseDialect()
    bound = d.bind(_manifest())
    assert bound is d
    return d


def test_capabilities_defaults():
    caps = dialect_core.Capabilities()
    for key, expected in EXPECTED_CAPS.items():
        actual = field(caps, key)
        if isinstance(expected, dict):
            assert _norm(dict(actual)) == expected, key
        else:
            assert actual == expected, key
    d = _dialect()
    assert d.capabilities == dialect_core.Capabilities()


def test_constraint_body_foreign_key():
    d = _dialect()
    fk = _fk()
    fk0 = _fk(on_delete="no_action", on_update="no_action")
    plain = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
    assert d.constraint_body("foreign_key", fk, mode="native") == (
        plain + " ON DELETE SET NULL ON UPDATE CASCADE"
    )
    assert d.constraint_body("foreign_key", fk, mode="informational") == plain
    assert d.constraint_body("foreign_key", fk0) == plain


def test_constraint_body_without_fk_actions():
    no_actions_caps = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActions(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return no_actions_caps

        @capabilities.setter
        def capabilities(self, value):
            pass

    d = NoActions()
    d.bind(_manifest())
    assert field(d.capabilities, "fk_actions") is False
    assert d.constraint_body("foreign_key", _fk(), mode="native") == (
        "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
    )


def test_comment_column():
    mt = _manifest_types()
    d = _dialect()
    empty_col = mt.Column(name="amount", type="decimal(18,2)", description="")
    node = _orders(columns=[mt.Column(name="customer_id", type="bigint"), empty_col])
    assert list(d.comment_column(node, empty_col)) == []

    net_col = mt.Column(name="amount", type="decimal(18,2)", description="Net")
    node2 = _orders(columns=[mt.Column(name="customer_id", type="bigint"), net_col])
    assert list(d.comment_column(node2, net_col)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_default_not_strict():
    base = dialect_core.Capabilities()
    modes = {k: list(v) for k, v in dict(field(base, "modes")).items()}
    modes["foreign_key"] = ["informational"]
    defaults = dict(field(base, "defaults"))
    defaults["foreign_key"] = "informational"
    caps = dataclasses.replace(base, modes=modes, defaults=defaults)

    node = _orders(foreign_keys=[_fk(name="fk_b", enforcement="native")])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors
    assert "strict_constraints" not in errors[0]