# hotdocs-criterion: sha256:c24bc5c8ef6a96511fce6feb8975c86d4b95edb60ed7a4ab6f664fe52b23d71b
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


_NEEDED = ("Node", "Column", "ForeignKey", "Manifest")


def _is_mt(mod):
    return isinstance(mod, types.ModuleType) and all(hasattr(mod, n) for n in _NEEDED)


def _candidate_gen_dirs():
    dirs = []
    try:
        for p in Path(dialect_core.__file__).resolve().parents:
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except (TypeError, OSError):
        pass
    for p in Path(__file__).resolve().parents:
        if p.name == "gen":
            dirs.append(p)
        if (p / "gen").is_dir():
            dirs.append(p / "gen")
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


_MT = None


def _mt():
    global _MT
    if _MT is not None:
        return _MT
    for value in list(vars(dialect_core).values()):
        if _is_mt(value):
            _MT = value
            return _MT
    existing = sys.modules.get("manifest_types")
    if _is_mt(existing):
        _MT = existing
        return _MT
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        path = base / "manifest_types.py"
        if not path.is_file():
            path = base / "manifest_types" / "__init__.py"
        if path.is_file():
            _MT = load_module(str(path), "manifest_types")
            return _MT
    for mod in list(sys.modules.values()):
        if _is_mt(mod):
            _MT = mod
            return _MT
    raise RuntimeError("manifest_types could not be located")


def _norm(value):
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items()}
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
    "drop_constraint": True, "max_identifier_length": 63,
}


def _customer():
    mt = _mt()
    return mt.Node(
        unique_id="entity.shop.customer", resource_type="entity", package="shop",
        name="customer", schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
    )


def _orders(amount_description="", foreign_keys=None):
    mt = _mt()
    return mt.Node(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", schema="core", description="",
        columns=[
            mt.Column(name="customer_id", type="bigint"),
            mt.Column(name="amount", type="decimal(18,2)", description=amount_description),
        ],
        foreign_keys=list(foreign_keys or []),
    )


def _manifest():
    mt = _mt()
    return mt.Manifest(
        metadata={}, project_name="shop", target_name="dev", adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": _customer(), "entity.shop.orders": _orders()},
    )


def _fk(on_delete="set_null", on_update="cascade", name="fk_o_c", enforcement="auto"):
    mt = _mt()
    return mt.ForeignKey(
        name=name, columns=["customer_id"], ref_unique_id="entity.shop.customer",
        referenced_columns=["id"], on_delete=on_delete, on_update=on_update,
        enforcement=enforcement,
    )


def _dialect():
    d = dialect_core.BaseDialect()
    bound = d.bind(_manifest())
    assert bound is d
    return d


def test_capabilities_defaults():
    caps = dialect_core.Capabilities()
    for name, expected in EXPECTED_CAPS.items():
        assert _norm(field(caps, name)) == expected, name
    d = _dialect()
    assert d.capabilities == dialect_core.Capabilities()


def test_constraint_body_foreign_key():
    d = _dialect()
    fk = _fk()
    fk0 = _fk(on_delete="no_action", on_update="no_action")
    plain = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
    assert d.constraint_body("foreign_key", fk, mode="native") == (
        "FOREIGN KEY (customer_id) REFERENCES core.customer (id) "
        "ON DELETE SET NULL ON UPDATE CASCADE"
    )
    assert d.constraint_body("foreign_key", fk, mode="informational") == plain
    assert d.constraint_body("foreign_key", fk0) == plain


def test_constraint_body_without_fk_actions():
    no_actions = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActions(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return no_actions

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
    d = _dialect()
    node = _orders(amount_description="")
    amount = next(c for c in node.columns if c.name == "amount")
    assert list(d.comment_column(node, amount)) == []
    node2 = _orders(amount_description="Net")
    amount2 = next(c for c in node2.columns if c.name == "amount")
    assert list(d.comment_column(node2, amount2)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    base = dialect_core.Capabilities()
    modes = dict(_norm(field(base, "modes")))
    modes["foreign_key"] = ["informational"]
    defaults = dict(_norm(field(base, "defaults")))
    defaults["foreign_key"] = "informational"
    caps = dataclasses.replace(base, modes=modes, defaults=defaults)
    node = _orders(foreign_keys=[_fk(name="fk_b", enforcement="native")])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors