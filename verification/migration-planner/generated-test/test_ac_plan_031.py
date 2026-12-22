# hotdocs-criterion: sha256:c296266ad776de3e3de0d36d224c87c7403bad2a02afb14be4b07e648f5747bf
import importlib.util
import json
import os
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _duckdb_dialect():
    errors = []
    try:
        reg = _load_dep("dialect-registry")
        for fname in ("get_dialect", "dialect_for", "load_dialect", "dialect_for_adapter", "make_dialect"):
            fn = getattr(reg, fname, None)
            if fn is None:
                continue
            try:
                d = fn("duckdb")
            except Exception as e:  # try the next form
                errors.append(repr(e))
                continue
            if d is not None and getattr(d, "name", None) == "duckdb":
                return d
    except Exception as e:
        errors.append(repr(e))
    mod = _load_dep("dialect-duckdb")
    for attr in dir(mod):
        obj = getattr(mod, attr)
        if isinstance(obj, type) and getattr(obj, "name", None) == "duckdb":
            try:
                return obj()
            except Exception as e:
                errors.append(repr(e))
    raise AssertionError("could not obtain the duckdb dialect: " + "; ".join(errors))


def _column(name, type_, nullable, identity=False, meta=None):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": identity, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": meta or {}, "renamed_from": None}


def _node(unique_id, resource_type, package, columns, original_file_path):
    return {"unique_id": unique_id, "resource_type": resource_type, "package": package,
            "name": "t", "database": None, "schema": "main", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": columns,
            "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
            "unique_keys": [], "foreign_keys": [], "checks": [], "indexes": [],
            "physical": {}, "grants": [], "renamed_from": None,
            "original_file_path": original_file_path}


def _manifests(seq_nullable):
    mt = _load_dep("manifest-types")
    dialect = _duckdb_dialect()

    def phys(t):
        return dialect.normalize_physical(dialect.render_type(t))

    cat_cols = [
        _column("id", "bigint", False, meta={"physical_type": phys("bigint")}),
        _column("name", "string", True, meta={"physical_type": phys("string")}),
    ]
    catalog = mt.manifest_from_dict({
        "metadata": mt.new_metadata(), "project_name": None, "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.main.t": _node("table.main.t", "table", None, cat_cols, None)},
    })
    want_cols = [
        _column("id", "bigint", False),
        _column("name", "string", True),
        _column("seq", "bigint", seq_nullable, identity=True),
    ]
    manifest = mt.manifest_from_dict({
        "metadata": mt.new_metadata(), "project_name": "shop", "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": _node("entity.shop.t", "entity", "shop", want_cols, "models/t.yml")},
    })
    return manifest, catalog, dialect


def test_ac_plan_031_required_identity_column_is_safe_rebuild():
    manifest, catalog, dialect = _manifests(seq_nullable=False)
    p = migration_planner.plan(manifest, catalog, dialect)
    d = migration_planner.plan_to_dict(p)
    steps = field(p, "steps")

    rebuild_steps = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuild_steps, "expected rebuild_table steps"
    groups = [g for g in migration_planner.group_steps(steps) if field(g, "kind") == "rebuild_table"]
    assert len(groups) == 1, groups
    assert field(groups[0], "classification") == "safe"
    for s in rebuild_steps:
        assert field(s, "relation_key") == "main.t"
        assert field(s, "classification") == "safe"
    for g in groups:
        for s in field(g, "steps"):
            assert field(s, "classification") == "safe"

    rebuild_dicts = [s for s in field(d, "steps") if field(s, "kind") == "rebuild_table"]
    text = json.dumps(rebuild_dicts)
    assert "add_column not supported on duckdb" in text, text

    assert field(d, "has_destructive") is False
    assert field(p, "has_destructive") is False


def test_ac_plan_031_nullable_identity_column_is_add_column():
    manifest, catalog, dialect = _manifests(seq_nullable=True)
    p = migration_planner.plan(manifest, catalog, dialect)
    steps = field(p, "steps")

    assert not [s for s in steps if field(s, "kind") == "rebuild_table"]
    add_steps = [s for s in steps if field(s, "kind") == "add_column"
                 and field(s, "relation_key") == "main.t"]
    assert add_steps, "expected an add_column step for main.t"
    sqls = [field(s, "sql") for s in add_steps]

    node = manifest.nodes["entity.shop.t"]
    col = [c for c in node.columns if c.name == "seq"][0]
    dialect.bind(manifest)
    expected = dialect.add_column(node, col)
    assert sqls == list(expected), (sqls, expected)

    assert len(sqls) == 2, sqls
    assert sqls[0].upper().startswith("CREATE SEQUENCE"), sqls
    assert sqls[1].upper().startswith("ALTER TABLE"), sqls
    assert "ADD COLUMN" in sqls[1].upper(), sqls