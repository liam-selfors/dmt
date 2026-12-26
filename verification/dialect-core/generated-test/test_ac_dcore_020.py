# hotdocs-criterion: sha256:fe67de45629e9d2171f2ca20381e6ee4b12cf98fd558e17f0e6cde290fe40e99
import importlib.util
import os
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


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _build_table():
    mt = _manifest_types()
    col_a = mt.Column(name="a", type="boolean", default="true", default_sql=True)
    col_b = mt.Column(
        name="b", type="timestamp_tz", default="current_timestamp", default_sql=True
    )
    col_c = mt.Column(name="c", type="boolean", default="true", default_sql=False)
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[col_a, col_b, col_c],
        primary_key=None,
        original_file_path=None,
    )
    return node, col_a, col_b, col_c


def test_ac_dcore_020_default_sql_rendered_verbatim():
    node, col_a, col_b, col_c = _build_table()
    dialect = dialect_core.BaseDialect()

    statements = dialect.create_table(node, {})
    create = [s for s in statements if s.startswith("CREATE TABLE")]
    assert len(create) == 1, statements
    create_sql = create[0]

    b_type = dialect.render_type("timestamp_tz")

    assert "a BOOLEAN DEFAULT true" in create_sql, create_sql
    assert "b " + b_type + " DEFAULT current_timestamp" in create_sql, create_sql
    assert "c BOOLEAN DEFAULT TRUE" in create_sql, create_sql

    add_sql = "\n".join(dialect.add_column(node, col_a))
    assert "DEFAULT true" in add_sql, add_sql

    alter_sql = "\n".join(dialect.alter_column_default(node, col_b))
    assert "SET DEFAULT current_timestamp" in alter_sql, alter_sql