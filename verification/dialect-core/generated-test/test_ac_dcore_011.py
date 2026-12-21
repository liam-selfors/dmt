# hotdocs-criterion: sha256:c5856d2229420bd772c6c203e031fcaa3d8d046db9695a4735c7cac76e94400f
import dataclasses
import importlib.util
import os
import sys
import types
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


def _looks_like_manifest_types(mod):
    return all(hasattr(mod, n) for n in ("Manifest", "Node", "Column", "ForeignKey"))


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    roots = []
    try:
        here = Path(dialect_core.__file__).resolve()
    except Exception:
        here = None
    if here is not None:
        for p in here.parents:
            if p.name == "gen":
                roots.append(p)
                break
        for p in here.parents:
            g = p / "gen"
            if g.is_dir() and g not in roots:
                roots.append(g)
    try:
        cwd_gen = Path(os.getcwd()).resolve() / "gen"
        if cwd_gen.is_dir() and cwd_gen not in roots:
            roots.append(cwd_gen)
    except Exception:
        pass
    out = []
    for gen in roots:
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            out.append(flat)
        elif pkg.is_file():
            out.append(pkg)
    return out


_MT_CACHE = {}


def _manifest_types():
    if "mt" in _MT_CACHE:
        return _MT_CACHE["mt"]
    mt = None
    try:
        for value in list(vars(dialect_core).values()):
            if isinstance(value, types.ModuleType) and _looks_like_manifest_types(value):
                mt = value
                break
    except Exception:
        mt = None
    if mt is None:
        existing = sys.modules.get("manifest_types")
        if existing is not None and _looks_like_manifest_types(existing):
            mt = existing
    if mt is None:
        for path in _candidate_paths("manifest-types"):
            try:
                mod = load_module(str(path), "manifest_types")
            except Exception:
                continue
            if _looks_like_manifest_types(mod):
                mt = mod
                break
    _MT_CACHE["mt"] = mt
    return mt


def _build(cls_name, **kwargs):
    mt = _manifest_types()
    if mt is not None and hasattr(mt, cls_name):
        try:
            return getattr(mt, cls_name)(**kwargs)
        except Exception:
            pass
    return types.SimpleNamespace(**kwargs)


def _metadata():
    mt = _manifest_types()
    if mt is not None and hasattr(mt, "new_metadata"):
        try:
            return mt.new_metadata()
        except Exception:
            pass
    return {"dmt_schema_version": 1, "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"}


def make_column(name, type_="bigint", description="", nullable=True):
    return _build(
        "Column",
        name=name,
        type=type_,
        nullable=nullable,
        default=None,
        identity=False,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def make_node(unique_id, name, columns, foreign_keys=None, description=""):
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


def make_fk(name, on_delete, on_update, enforcement="auto"):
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


def make_manifest():
    customer = make_node("entity.shop.customer", "customer", [make_column("id")])
    orders = make_node("entity.shop.orders", "orders", [make_column("customer_id")])
    return _build(
        "Manifest",
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )


FK_PLAIN = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
FK_FULL = FK_PLAIN + " ON DELETE SET NULL ON UPDATE CASCADE"

CAPABILITIES_JSON = {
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


def _normalize(value):
    if isinstance(value, (list, tuple)):
        return [_normalize(v) for v in value]
    if isinstance(value, dict):
        return {k: _normalize(v) for k, v in value.items()}
    return value


def test_capabilities_defaults_match_document():
    caps = dialect_core.Capabilities()
    for key, expected in CAPABILITIES_JSON.items():
        assert _normalize(field(caps, key)) == expected, key
    for key in ("fk_actions", "transactional_ddl", "indexes", "identity", "comments",
                "grants", "rename_column", "rename_table", "alter_type",
                "constraint_names", "drop_constraint"):
        assert field(caps, key) is True, key
    assert field(caps, "index_blocks_alter") is False
    assert field(caps, "max_identifier_length") == 63
    assert field(caps, "dialect") == "ansi"

    d = dialect_core.BaseDialect()
    d.bind(make_manifest())
    assert d.capabilities == dialect_core.Capabilities()


def test_foreign_key_body_actions_only_native():
    d = dialect_core.BaseDialect()
    bound = d.bind(make_manifest())
    assert bound is d
    fk = make_fk("fk_o_c", "set_null", "cascade")
    fk0 = make_fk("fk_o_c", "no_action", "no_action")
    assert d.constraint_body("foreign_key", fk, "native") == FK_FULL
    assert d.constraint_body("foreign_key", fk, "informational") == FK_PLAIN
    assert d.constraint_body("foreign_key", fk0) == FK_PLAIN


def test_foreign_key_body_without_fk_actions_capability():
    no_actions = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActionsDialect(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return no_actions

        @capabilities.setter
        def capabilities(self, value):
            pass

    d = NoActionsDialect()
    d.bind(make_manifest())
    assert field(d.capabilities, "fk_actions") is False
    fk = make_fk("fk_o_c", "set_null", "cascade")
    assert d.constraint_body("foreign_key", fk, "native") == FK_PLAIN


def test_comment_column_empty_and_described():
    d = dialect_core.BaseDialect()
    d.bind(make_manifest())
    empty_col = make_column("amount", "decimal(18,2)", description="")
    node = make_node("entity.shop.orders", "orders",
                     [make_column("customer_id"), empty_col], description="")
    assert list(d.comment_column(node, empty_col)) == []

    net_col = make_column("amount", "decimal(18,2)", description="Net")
    node2 = make_node("entity.shop.orders", "orders",
                      [make_column("customer_id"), net_col], description="")
    assert list(d.comment_column(node2, net_col)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    fk_b = make_fk("fk_b", "no_action", "no_action", enforcement="native")
    node = make_node("entity.shop.orders", "orders", [make_column("customer_id")],
                     foreign_keys=[fk_b])
    base = dialect_core.Capabilities()
    modes = {k: list(v) for k, v in dict(field(base, "modes")).items()}
    modes["foreign_key"] = ["informational"]
    caps = dataclasses.replace(base, modes=modes)

    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors