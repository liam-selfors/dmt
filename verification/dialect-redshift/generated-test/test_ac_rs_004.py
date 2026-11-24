# hotdocs-criterion: sha256:f6c97cf409fd3ee6df9d9d0f06e749832e7ff6bfb0a41232936e08bb8dfcaea7
import importlib.util
import sys
from pathlib import Path

import dialect_redshift


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


PHYSICAL = {
    "redshift": {
        "diststyle": "key",
        "distkey": "id",
        "sortkey": ["d", "id"],
        "backup": False,
    }
}


def _node():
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
        "columns": [
            {"name": "id", "type": "bigint", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "d", "type": "date", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": PHYSICAL,
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/t.yml",
    }
    manifest = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "redshift",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": node},
    }
    m = mt.manifest_from_dict(manifest)
    return m, field(m, "nodes")["entity.shop.t"]


def test_create_table_renders_physical_options():
    m, n = _node()
    d = dialect_redshift.dialect()
    d.bind(m)
    stmts = d.create_table(n, {})
    assert stmts
    first = stmts[0]
    assert first.startswith("CREATE TABLE core.t (")
    assert first.endswith(") DISTSTYLE KEY DISTKEY (id) COMPOUND SORTKEY (d, id) BACKUP NO")


def test_valid_physical_has_no_messages():
    d = dialect_redshift.dialect()
    assert list(d.validate_physical(PHYSICAL["redshift"])) == []


def test_distkey_with_other_diststyle():
    d = dialect_redshift.dialect()
    msgs = list(d.validate_physical({"diststyle": "even", "distkey": "id"}))
    assert len(msgs) == 1
    assert msgs[0] == "distkey requires diststyle key"


def test_invalid_sortkey_style():
    d = dialect_redshift.dialect()
    msgs = list(d.validate_physical({"sortkey_style": "zigzag"}))
    assert len(msgs) == 1
    assert msgs[0].startswith("sortkey_style must be ")


def test_unknown_option():
    d = dialect_redshift.dialect()
    msgs = list(d.validate_physical({"colour": 1}))
    assert msgs == ["unknown physical option colour"]