# hotdocs-criterion: sha256:e518d8cfab19d4c5a0031214722e4fb6b9bc00dbaea9524ef804f96e228a6dd8
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_core


EXPECTED_CAPABILITIES = {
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

PLAIN = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def norm(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        value = dataclasses.asdict(value)
    if isinstance(value, dict):
        return {k: norm(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [norm(v) for v in value]
    return value


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    starts.append(Path.cwd().resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _find_manifest_types_path():
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        if flat.is_file():
            return flat
        pkg = base / "manifest_types" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_MT_CACHE = {}


def get_mt():
    if "mt" in _MT_CACHE:
        return _MT_CACHE["mt"]
    path = _find_manifest_types_path()
    if path is None:
        pytest.fail("manifest-types module not found under any gen directory")
    existing = sys.modules.get("manifest_types")
    mod = None
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            mod = existing
    if mod is None:
        mod = load_module(str(path), "manifest_types")
    _MT_CACHE["mt"] = mod
    return mod


def make_column(name, type_text, description=""):
    mt = get_mt()
    return mt.Column(name=name, type=type_text, nullable=True, default=None,
                     identity=False, description=description, classification=None,
                     tags=[], accepted_values=None, meta={}, renamed_from=None)


def make_node(name, columns, foreign_keys=None, description=""):
    mt = get_mt()
    return mt.Node(
        unique_id="entity.shop." + name, resource_type="entity", package="shop",
        name=name, database=None, schema="core", source_name=None,
        description=description, subject_area=None, tags=[], owner=None, meta={},
        columns=columns, primary_key=None, unique_keys=[],
        foreign_keys=list(foreign_keys or []), checks=[], indexes=[], physical={},
        grants=[], renamed_from=None, original_file_path="models/" + name + ".yml",
    )


def make_fk(name, on_delete, on_update, enforcement="auto"):
    mt = get_mt()
    return mt.ForeignKey(
        name=name, columns=["customer_id"], ref_unique_id="entity.shop.customer",
        referenced_columns=["id"], on_delete=on_delete, on_update=on_update,
        cardinality="many_to_one", optional=False, enforcement=enforcement,
    )


def make_manifest():
    mt = get_mt()
    customer = make_node("customer", [make_column("id", "bigint")])
    orders = make_node("orders", [make_column("customer_id", "bigint")])
    return mt.Manifest(
        metadata=mt.new_metadata(), project_name="shop", target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def bound_dialect(cls=None):
    cls = cls or dialect_core.BaseDialect
    d = cls()
    result = d.bind(make_manifest())
    assert result is d
    return d


def test_capabilities_defaults_match_document():
    caps = dialect_core.Capabilities()
    for key, expected in EXPECTED_CAPABILITIES.items():
        assert norm(field(caps, key)) == expected, key
    assert field(caps, "dialect") == "ansi"
    assert field(caps, "index_blocks_alter") is False
    assert field(caps, "max_identifier_length") == 63
    for key in ("fk_actions", "transactional_ddl", "indexes", "identity", "comments",
                "grants", "rename_column", "rename_table", "alter_type",
                "constraint_names", "drop_constraint"):
        assert field(caps, key) is True, key
    d = bound_dialect()
    assert d.capabilities == dialect_core.Capabilities()


def test_foreign_key_body_actions_only_native():
    d = bound_dialect()
    fk = make_fk("fk_o_c", "set_null", "cascade")
    fk0 = make_fk("fk_o_c", "no_action", "no_action")
    assert d.constraint_body("foreign_key", fk, mode="native") == (
        "FOREIGN KEY (customer_id) REFERENCES core.customer (id) "
        "ON DELETE SET NULL ON UPDATE CASCADE"
    )
    assert d.constraint_body("foreign_key", fk, mode="informational") == PLAIN
    assert d.constraint_body("foreign_key", fk0) == PLAIN


def test_foreign_key_body_without_fk_actions_capability():
    no_actions = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActionsDialect(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return no_actions

        @capabilities.setter
        def capabilities(self, value):
            pass

    d = bound_dialect(NoActionsDialect)
    assert field(d.capabilities, "fk_actions") is False
    fk = make_fk("fk_o_c", "set_null", "cascade")
    assert d.constraint_body("foreign_key", fk, mode="native") == PLAIN


def test_comment_column_empty_and_described():
    d = bound_dialect()
    empty_col = make_column("amount", "decimal(18,2)", description="")
    node = make_node("orders", [make_column("customer_id", "bigint"), empty_col])
    assert list(d.comment_column(node, empty_col)) == []

    net_col = make_column("amount", "decimal(18,2)", description="Net")
    node2 = make_node("orders", [make_column("customer_id", "bigint"), net_col])
    assert list(d.comment_column(node2, net_col)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    base = dialect_core.Capabilities()
    modes = dict(norm(field(base, "modes")))
    modes["foreign_key"] = ["informational"]
    caps = dataclasses.replace(base, modes=modes)
    mt = get_mt()
    fk_b = mt.ForeignKey(
        name="fk_b", columns=["customer_id"], ref_unique_id="entity.shop.customer",
        referenced_columns=["id"], on_delete="no_action", on_update="no_action",
        cardinality="many_to_one", optional=False, enforcement="native",
    )
    node = make_node("orders", [make_column("customer_id", "bigint")], foreign_keys=[fk_b])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors