# hotdocs-criterion: sha256:c1514beec7c4cc61cd0caf43fed425bc694b413d4ae46e762020843a954a33dc
"""AC-DCORE-020: a default with default_sql true renders as its text exactly
(R-DCORE-012), in column_definition (via create_table and add_column) and in
alter_column_default; a column with default_sql false renders through
render_default as before."""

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


def _gen_dirs():
    dirs = []
    for p in Path(dialect_core.__file__).resolve().parents:
        if p.name == "gen":
            dirs.append(p)
    return dirs


def _load_manifest_types():
    module_name = "manifest_types"
    for gen in _gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else pkg if pkg.is_file() else None
        if path is None:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and Path(existing_file).resolve() == path.resolve():
                return existing
        return load_module(str(path), module_name)
    raise RuntimeError("manifest-types not found under any gen directory")


def _as_text(statements):
    assert isinstance(statements, list)
    for s in statements:
        assert isinstance(s, str)
    return "\n".join(statements)


def _build_table():
    mt = _load_manifest_types()
    col_a = mt.Column(name="a", type="boolean", default="true", default_sql=True)
    col_b = mt.Column(
        name="b", type="timestamp_tz", default="current_timestamp", default_sql=True
    )
    col_c = mt.Column(name="c", type="boolean", default="true", default_sql=False)
    node = mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        schema="core",
        columns=[col_a, col_b, col_c],
    )
    return node, col_a, col_b, col_c


def test_ac_dcore_020_default_sql_renders_text_exactly():
    node, col_a, col_b, col_c = _build_table()
    dialect = dialect_core.BaseDialect()
    manifest = None
    try:
        mt = _load_manifest_types()
        manifest = mt.Manifest(
            metadata=mt.new_metadata(),
            project_name="p",
            target_name="dev",
            adapter_type="duckdb",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={"entity.p.t": node},
        )
    except Exception:
        manifest = None
    if manifest is not None:
        bound = dialect.bind(manifest)
        if bound is not None:
            dialect = bound

    create_stmts = dialect.create_table(node, {})
    assert isinstance(create_stmts, list) and create_stmts
    create_sql = next(
        (s for s in create_stmts if s.startswith("CREATE TABLE")), None
    )
    assert create_sql is not None, create_stmts

    b_type = dialect.render_type("timestamp_tz")
    assert "a BOOLEAN DEFAULT true" in create_sql, create_sql
    assert "b " + b_type + " DEFAULT current_timestamp" in create_sql, create_sql
    assert "c BOOLEAN DEFAULT TRUE" in create_sql, create_sql

    add_sql = _as_text(dialect.add_column(node, col_a))
    assert "DEFAULT true" in add_sql, add_sql

    alter_sql = _as_text(dialect.alter_column_default(node, col_b))
    assert "SET DEFAULT current_timestamp" in alter_sql, alter_sql