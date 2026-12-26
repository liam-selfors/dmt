# hotdocs-criterion: sha256:b26c69978e14975908ca0dbfdbe2ba4544502f0e670e3206c04ed50584594496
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


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(path, "manifest_types")


def _build():
    mt = _manifest_types()
    a = mt.Column(name="a", type="boolean", default="true", default_sql=True)
    b = mt.Column(name="b", type="timestamp_tz", default="current_timestamp", default_sql=True)
    c = mt.Column(name="c", type="boolean", default="true", default_sql=False)
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=[a, b, c],
        original_file_path=None,
    )
    return node, a, b, c


def _create_table_statement(statements):
    for s in statements:
        if s.startswith("CREATE TABLE"):
            return s
    raise AssertionError("no CREATE TABLE statement in " + repr(statements))


def test_ac_dcore_020_default_sql_rendered_verbatim():
    node, a, b, c = _build()
    dialect = dialect_core.BaseDialect()
    if hasattr(dialect, "bind"):
        pass  # no foreign keys; binding is not needed

    created = dialect.create_table(node, {})
    assert isinstance(created, list)
    create_sql = _create_table_statement(created)

    assert "a BOOLEAN DEFAULT true" in create_sql, create_sql
    b_type = dialect.render_type("timestamp_tz")
    assert "b " + b_type + " DEFAULT current_timestamp" in create_sql, create_sql
    assert "c BOOLEAN DEFAULT TRUE" in create_sql, create_sql

    added = dialect.add_column(node, a)
    assert isinstance(added, list)
    assert any("DEFAULT true" in s for s in added), added

    altered = dialect.alter_column_default(node, b)
    assert isinstance(altered, list)
    assert any("SET DEFAULT current_timestamp" in s for s in altered), altered