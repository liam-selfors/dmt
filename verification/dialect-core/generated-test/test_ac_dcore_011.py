# hotdocs-criterion: sha256:2a711bb3a4934e56fa2aaff90a3ff5f302602dd42c885c5d1ebd06324c9e5e99
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_MT = []


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()).resolve() / "x")
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _mt():
    if _MT:
        return _MT[0]
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Manifest"):
        _MT.append(existing)
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        mod = load_module(str(path), "manifest_types")
        _MT.append(mod)
        return mod
    raise RuntimeError("manifest-types not found")


def _customer():
    mt = _mt()
    return mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
    )


def _orders(**kw):
    mt = _mt()
    cols = kw.pop("columns", None)
    if cols is None:
        cols = [mt.Column(name="customer_id", type="bigint")]
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=cols,
        **kw
    )


def _manifest():
    mt = _mt()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": _customer(),
            "entity.shop.orders": _orders(),
        },
    )


def _fk():
    return _mt().ForeignKey(
        name="fk_o_c",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
        on_delete="set_null",
        on_update="cascade",
    )


def _fk0():
    return _mt().ForeignKey(
        name="fk_o_c",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
        on_delete="no_action",
        on_update="no_action",
    )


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
    "drop_constraint": True, "index_blocks_alter": False, "not_valid": False,
    "max_identifier_length": 63,
}


def _norm(value):
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    return value


def test_capabilities_defaults_match_document():
    caps = dialect_core.Capabilities()
    for name, expected in EXPECTED_CAPS.items():
        assert _norm(field(caps, name)) == expected, name
    d = dialect_core.BaseDialect().bind(_manifest())
    assert d.capabilities == dialect_core.Capabilities()


def test_constraint_body_foreign_key_actions():
    d = dialect_core.BaseDialect()
    d = d.bind(_manifest())
    plain = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
    assert d.constraint_body("foreign_key", _fk(), mode="native") == (
        plain + " ON DELETE SET NULL ON UPDATE CASCADE"
    )
    assert d.constraint_body("foreign_key", _fk(), mode="informational") == plain
    assert d.constraint_body("foreign_key", _fk0()) == plain


def test_constraint_body_without_fk_actions_capability():
    caps = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActions(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return caps

        @capabilities.setter
        def capabilities(self, value):
            pass

    d = NoActions()
    d = d.bind(_manifest())
    assert d.constraint_body("foreign_key", _fk(), mode="native") == (
        "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
    )


def test_comment_column_empty_and_set():
    mt = _mt()
    d = dialect_core.BaseDialect()
    d = d.bind(_manifest())
    col_empty = mt.Column(name="amount", type="decimal(18,2)", description="")
    node1 = _orders(description="", columns=[col_empty])
    assert list(d.comment_column(node1, col_empty)) == []

    col_net = mt.Column(name="amount", type="decimal(18,2)", description="Net")
    node2 = _orders(description="", columns=[col_net])
    assert list(d.comment_column(node2, col_net)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    mt = _mt()
    base = dialect_core.Capabilities()
    modes = {k: list(v) for k, v in field(base, "modes").items()}
    modes["foreign_key"] = ["informational"]
    caps = dataclasses.replace(base, modes=modes)

    fk_b = mt.ForeignKey(
        name="fk_b",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
        enforcement="native",
    )
    node = _orders(foreign_keys=[fk_b])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = field(result, "errors")
    assert len(list(errors)) == 1, errors