# hotdocs-criterion: sha256:d283e6ffc50093f8e1d8ebe7c54522d3bb8d8e14d0e4854bd2be23960e9fb63c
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


def _gen_candidates():
    cands = []
    try:
        for p in Path(dialect_core.__file__).resolve().parents:
            if p.name == "gen":
                cands.append(p)
                break
    except Exception:
        pass
    here = Path(__file__).resolve()
    for p in here.parents:
        g = p / "gen"
        if g.is_dir():
            cands.append(g)
    return cands


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    raise FileNotFoundError("cannot locate dependency " + slug)


def _load_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), module_name)


_MT = []


def mt():
    if not _MT:
        _MT.append(_load_dep("manifest-types"))
    return _MT[0]


def make_node(unique_id, name, columns, foreign_keys=None, description=""):
    return mt().Node(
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
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=foreign_keys or [],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def make_column(name, type_, description=""):
    return mt().Column(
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


def make_fk(name, on_delete, on_update, enforcement="auto"):
    return mt().ForeignKey(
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


def make_manifest(nodes):
    return mt().Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "x",
        },
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def customer_node():
    return make_node("entity.shop.customer", "customer", [make_column("id", "bigint")])


def orders_node(foreign_keys=None, amount_description=None):
    cols = [make_column("customer_id", "bigint")]
    if amount_description is not None:
        cols.append(make_column("amount", "decimal(18,2)", amount_description))
    return make_node("entity.shop.orders", "orders", cols, foreign_keys=foreign_keys)


def bound_dialect(cls=None):
    cls = cls or dialect_core.BaseDialect
    d = cls()
    manifest = make_manifest([customer_node(), orders_node()])
    result = d.bind(manifest)
    assert result is d
    return d


FK_PLAIN = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
FK_FULL = FK_PLAIN + " ON DELETE SET NULL ON UPDATE CASCADE"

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


def _norm(v):
    if isinstance(v, dict):
        return {k: _norm(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, frozenset, set)) and not isinstance(v, str):
        return [_norm(x) for x in v]
    return v


def test_capabilities_defaults_and_dialect_capabilities():
    caps = dialect_core.Capabilities()
    for name, expected in EXPECTED_CAPS.items():
        actual = field(caps, name)
        assert _norm(actual) == expected, name
        if isinstance(expected, bool):
            assert actual is expected, name
    d = bound_dialect()
    assert d.capabilities == dialect_core.Capabilities()


def test_constraint_body_foreign_key_modes_and_actions():
    d = bound_dialect()
    fk = make_fk("fk_o_c", "set_null", "cascade")
    fk0 = make_fk("fk_o_c", "no_action", "no_action")
    assert d.constraint_body("foreign_key", fk, mode="native") == FK_FULL
    assert d.constraint_body("foreign_key", fk, mode="informational") == FK_PLAIN
    assert d.constraint_body("foreign_key", fk0) == FK_PLAIN


def test_constraint_body_without_fk_actions_capability():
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
    assert d.constraint_body("foreign_key", fk, mode="native") == FK_PLAIN


def test_comment_column_empty_and_described():
    d = bound_dialect()
    node_empty = orders_node(amount_description="")
    col_empty = node_empty.columns[1]
    assert list(d.comment_column(node_empty, col_empty)) == []
    node_net = orders_node(amount_description="Net")
    col_net = node_net.columns[1]
    assert list(d.comment_column(node_net, col_net)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    base = dialect_core.Capabilities()
    modes = {k: list(v) for k, v in dict(field(base, "modes")).items()}
    modes["foreign_key"] = ["informational"]
    defaults = dict(field(base, "defaults"))
    defaults["foreign_key"] = "informational"
    caps = dataclasses.replace(base, modes=modes, defaults=defaults)
    node = orders_node(foreign_keys=[make_fk("fk_b", "no_action", "no_action", enforcement="native")])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors