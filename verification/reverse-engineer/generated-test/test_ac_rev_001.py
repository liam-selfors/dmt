# hotdocs-criterion: sha256:6b00d8fe89dc6d8d46078195ed867e250d0705f1239752ecbde649483d38c22f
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
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    if (base / "manifest_types.py").is_file():
        path = base / "manifest_types.py"
    else:
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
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


def _node(schema, name, columns, primary_key=None, description="", checks=None):
    return {
        "unique_id": "table." + schema + "." + name,
        "resource_type": "table",
        "package": None,
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _customer(checks=None):
    return _node(
        "core",
        "customer",
        [
            _column("id", "bigint", nullable=False, identity=True),
            _column("email", "string(320)", nullable=False),
            _column("note", "string", nullable=True, default="'x'", description="n"),
        ],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        description="Customers",
        checks=checks,
    )


def _catalog(nodes):
    mt = _manifest_types()
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "inv-1",
        },
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {field(n, "unique_id"): n for n in nodes},
    }
    return mt.manifest_from_dict(d)


EXPECTED = {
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


def test_ac_rev_001_basic_file():
    files = reverse_engineer.to_model_files(_catalog([_customer()]))
    assert "core/customer.yml" in files
    assert yaml.safe_load(files["core/customer.yml"]) == EXPECTED


def test_ac_rev_001_long_check_on_one_line():
    expression = "id IN (" + ", ".join(str(n) for n in range(1000, 1030)) + ")"
    assert len(expression) > 180
    checks = [{"name": "ck_long", "expression": expression, "enforcement": "auto"}]
    files = reverse_engineer.to_model_files(_catalog([_customer(checks=checks)]))
    text = files["core/customer.yml"]
    assert any(expression in line for line in text.splitlines()), text


def test_ac_rev_001_audit_tables_skipped():
    audit = _node(
        "core",
        "dmt_audit",
        [_column("invocation_id", "string(36)", nullable=False)],
    )
    lock = _node(
        "core",
        "DMT_DEPLOY_LOCK",
        [_column("lock_name", "string(512)", nullable=False)],
    )
    files = reverse_engineer.to_model_files(_catalog([_customer(), audit, lock]))
    assert sorted(files.keys()) == ["core/customer.yml"]