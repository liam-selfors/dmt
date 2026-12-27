# hotdocs-criterion: sha256:0479e38cebdfad9b51ddc7d136beccb075d010f5336f641c08d200757ea2f59c
"""AC-DCORE-020: a column whose default_sql is true renders its default text
exactly (never through render_default) in column_definition and
alter_column_default; a column with default_sql false renders as before."""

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


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Column") and hasattr(existing, "Node"):
        return existing
    for parent in Path(dialect_core.__file__).resolve().parents:
        if parent.name != "gen":
            continue
        base = parent / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), "manifest_types")
        if pkg.is_file():
            return load_module(str(pkg), "manifest_types")
    raise AssertionError("manifest-types could not be located next to dialect_core")


def _as_list(result):
    if isinstance(result, str):
        return [result]
    return list(result)


def _build_table():
    mt = _manifest_types()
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


def test_ac_dcore_020_default_sql_renders_verbatim():
    node, col_a, col_b, col_c = _build_table()
    dialect = dialect_core.BaseDialect()

    statements = _as_list(dialect.create_table(node, {}))
    creates = [s for s in statements if s.startswith("CREATE TABLE")]
    assert len(creates) == 1, statements
    create = creates[0]

    b_type = dialect.render_type("timestamp_tz")
    assert "a BOOLEAN DEFAULT true" in create, create
    assert "b " + b_type + " DEFAULT current_timestamp" in create, create
    assert "c BOOLEAN DEFAULT TRUE" in create, create

    add_sql = "\n".join(_as_list(dialect.add_column(node, col_a)))
    assert "DEFAULT true" in add_sql, add_sql

    alter_sql = "\n".join(_as_list(dialect.alter_column_default(node, col_b)))
    assert "SET DEFAULT current_timestamp" in alter_sql, alter_sql