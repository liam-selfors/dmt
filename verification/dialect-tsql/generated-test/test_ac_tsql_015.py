# hotdocs-criterion: sha256:a3c44d83e9557f6108c40a0169d3a7d6f136eb4b9920f51d6d5fe42b71d8a64e
import importlib.util
import sys
from pathlib import Path

import dialect_tsql


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, default_sql):
    d = {
        "name": name,
        "type": "boolean",
        "nullable": True,
        "default": "true",
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }
    if default_sql:
        d["default_sql"] = True
    return d


def _build():
    mt = _manifest_types()
    node = {
        "unique_id": "entity.shop.t",
        "resource_type": "entity",
        "package": "shop",
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("a", True), _column("b", False)],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/t.yml",
    }
    manifest_dict = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "sqlserver",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": node},
    }
    manifest = mt.manifest_from_dict(manifest_dict)
    n = field(manifest, "nodes")["entity.shop.t"]
    return manifest, n


def _column_line(create_sql, name):
    for line in create_sql.split("\n"):
        s = line.strip().rstrip(",").strip()
        if s.startswith(name + " ") or s.startswith("[" + name + "] "):
            return s
    raise AssertionError("no line for column " + repr(name) + " in " + repr(create_sql))


def test_ac_tsql_015_raw_sql_default_rendered_verbatim():
    manifest, n = _build()
    d = dialect_tsql.dialect()
    d.bind(manifest)

    stmts = d.create_table(n, {})
    create = next(s for s in stmts if s.startswith("CREATE TABLE"))

    a_line = _column_line(create, "a")
    b_line = _column_line(create, "b")
    assert "DEFAULT true" in a_line, a_line
    assert "DEFAULT 1" in b_line, b_line
    assert "DEFAULT true" not in b_line, b_line

    cols = field(n, "columns")
    col_a = next(c for c in cols if field(c, "name") == "a")
    alter = d.alter_column_default(n, col_a)
    assert isinstance(alter, list)
    assert any("DEFAULT true" in s for s in alter), alter