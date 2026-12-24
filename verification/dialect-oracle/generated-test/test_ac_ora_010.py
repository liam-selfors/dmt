# hotdocs-criterion: sha256:bc0b9a5c33a1fad92484db2d897f2c63ccd07c808c56ec605a89850920a692ab
"""AC-ORA-010: a raw-SQL default (default_sql true) renders verbatim in the
oracle dialect's column_definition (via create_table) and alter_column_default,
while a non-raw boolean default goes through render_default (true -> 1)."""

import importlib.util
import os
import sys
from pathlib import Path

import dialect_oracle


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_oracle.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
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
    col_a = mt.Column(
        name="a", type="boolean", nullable=True, default="true", default_sql=True
    )
    col_b = mt.Column(
        name="b", type="boolean", nullable=True, default="true", default_sql=False
    )
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[col_a, col_b],
        original_file_path="models/t.yml",
    )
    return node, col_a, col_b


def _column_line(create_sql, col_name):
    candidates = []
    for line in create_sql.split("\n"):
        stripped = line.strip()
        if (
            stripped.startswith(col_name + " ")
            or stripped.startswith('"' + col_name + '" ')
            or stripped.startswith('"' + col_name.upper() + '" ')
            or stripped.startswith(col_name.upper() + " ")
        ):
            candidates.append(stripped)
    assert len(candidates) == 1, (col_name, create_sql)
    return candidates[0]


def test_ac_ora_010_default_sql_rendered_verbatim():
    node, col_a, _col_b = _build_table()
    d = dialect_oracle.dialect()

    statements = d.create_table(node, {})
    assert isinstance(statements, list)
    creates = [s for s in statements if s.startswith("CREATE TABLE")]
    assert len(creates) == 1, statements
    create_sql = creates[0]

    line_a = _column_line(create_sql, "a")
    line_b = _column_line(create_sql, "b")

    assert "DEFAULT true" in line_a, line_a
    assert "DEFAULT 1" in line_b, line_b
    assert "DEFAULT true" not in line_b, line_b

    alter_statements = d.alter_column_default(node, col_a)
    assert isinstance(alter_statements, list)
    assert alter_statements, alter_statements
    assert any("DEFAULT true" in s for s in alter_statements), alter_statements