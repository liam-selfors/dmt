# hotdocs-criterion: sha256:3bb35c4fdc75aec7b24b643db29c5fb01a011411b5c5ba3ceab30705d6e7a0a3
import importlib.util
import sys
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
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
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable=True, default=None, identity=False, description=""):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _catalog(mt):
    node = {
        "unique_id": "table.core.customer",
        "resource_type": "table",
        "package": None,
        "name": "customer",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "Customers",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint", nullable=False, identity=True),
            _column("email", "string(320)", nullable=False),
            _column("note", "string", nullable=True, default="'x'", description="n"),
        ],
        "primary_key": {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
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
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }
    return mt.manifest_from_dict(d)


def test_ac_rev_001_table_becomes_model_file():
    import yaml

    mt = _load_manifest_types()
    catalog = _catalog(mt)

    result = reverse_engineer.to_model_files(catalog)

    assert isinstance(result, dict)
    assert "core/customer.yml" in result
    loaded = yaml.safe_load(result["core/customer.yml"])

    expected = {
        "version": 1,
        "entities": [
            {
                "name": "customer",
                "schema": "core",
                "description": "Customers",
                "columns": [
                    {"name": "id", "type": "bigint", "identity": True},
                    {"name": "email", "type": "string(320)", "nullable": False},
                    {"name": "note", "type": "string", "default": "'x'", "description": "n"},
                ],
                "primary_key": {"columns": ["id"], "name": "pk_customer"},
            }
        ],
    }
    assert loaded == expected

    entity = loaded["entities"][0]
    assert list(entity.keys()) == ["name", "schema", "description", "columns", "primary_key"]
    assert [list(c.keys()) for c in entity["columns"]] == [
        ["name", "type", "identity"],
        ["name", "type", "nullable"],
        ["name", "type", "default", "description"],
    ]