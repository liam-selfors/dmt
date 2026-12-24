# hotdocs-criterion: sha256:072cf139752b3169ce1852d34008f59af6fbc41ff58cfd5b3ba0c4864799339e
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


def _column(mt, name, type_text, default, default_sql):
    return mt.Column(
        name=name,
        type=type_text,
        nullable=True,
        default=default,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
        default_sql=default_sql,
    )


def _build():
    mt = _manifest_types()
    a = _column(mt, "a", "boolean", "true", True)
    b = _column(mt, "b", "timestamp_tz", "current_timestamp", True)
    c = _column(mt, "c", "boolean", "true", False)
    t = mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[a, b, c],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )
    return t, a, b, c


def test_ac_dcore_020_default_sql_renders_verbatim():
    t, a, b, c = _build()
    d = dialect_core.BaseDialect()
    d.bind(dialect_core_manifest(t)) if False else None

    stmts = d.create_table(t, {})
    assert isinstance(stmts, list)
    create = next(s for s in stmts if s.startswith("CREATE TABLE"))

    assert "a BOOLEAN DEFAULT true" in create, create
    assert "c BOOLEAN DEFAULT TRUE" in create, create

    b_lines = [
        line.strip()
        for line in create.split("\n")
        if line.strip().startswith("b ")
    ]
    assert b_lines, create
    b_line = b_lines[0]
    idx = b_line.find(" DEFAULT current_timestamp")
    assert idx > len("b "), b_line
    type_part = b_line[len("b "):idx]
    assert type_part.strip() != "", b_line

    add = "\n".join(d.add_column(t, a))
    assert "DEFAULT true" in add, add

    alter = "\n".join(d.alter_column_default(t, b))
    assert "SET DEFAULT current_timestamp" in alter, alter


def dialect_core_manifest(t):
    return None