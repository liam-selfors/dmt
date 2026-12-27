# hotdocs-criterion: sha256:cc691e3f24bb5d8de8f9280cf8a387551720dd92bb6aec425feaf9f46a54041a
import importlib.util
import sys
from pathlib import Path

import yaml

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, default, printed):
    return {
        "name": name,
        "type": "string",
        "nullable": True,
        "default": default,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
        "default_printed": printed,
    }


def _catalog(mt):
    node = {
        "unique_id": "table.core.t",
        "resource_type": "table",
        "package": None,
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
            _column("a", "'new'", "'new'::text"),
            _column("b", "'it''s'", "'it''s'::text"),
            _column("c", "current_timestamp", "('now'::text)::date"),
            _column("d", "'say \"hi\"'", "'say \"hi\"'::text"),
            _column("e", "'x'", None),
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.t": node},
    }
    return mt.manifest_from_dict(d)


def test_ac_rev_018_single_quote_defaults_double_quoted():
    mt = _manifest_types()
    catalog = _catalog(mt)

    files = reverse_engineer.to_model_files(catalog)
    assert "core/t.yml" in files
    text = files["core/t.yml"]

    lines = [line.lstrip(" ") for line in text.splitlines()]
    assert "default: \"'new'\"" in lines
    assert "default: \"'it''s'\"" in lines
    assert "sql: \"('now'::text)::date\"" in lines
    assert "default: \"'x'\"" in lines
    for line in text.splitlines():
        assert "'''" not in line, line

    data = yaml.safe_load(text)
    entities = data["entities"]
    assert len(entities) == 1
    cols = {c["name"]: c for c in entities[0]["columns"]}
    assert cols["a"]["default"] == "'new'"
    assert cols["b"]["default"] == "'it''s'"
    assert cols["c"]["default"] == {"sql": "('now'::text)::date"}
    assert cols["d"]["default"] == "'say \"hi\"'"
    assert cols["e"]["default"] == "'x'"