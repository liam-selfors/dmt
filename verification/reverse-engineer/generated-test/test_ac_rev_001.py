# hotdocs-criterion: sha256:3d9659291fc46998522965a29da176ffc9e5323eb5eaa3ec2932d5bc77ff0f33
import copy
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


def _manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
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


def _customer_node(checks=None):
    return _node(
        "core",
        "customer",
        [
            _column("id", "bigint", nullable=False, identity=True),
            _column("email", "string(320)", nullable=False),
            _column("note", "string", default="'x'", description="n"),
        ],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        description="Customers",
        checks=checks,
    )


def _catalog(nodes):
    mt = _manifest_types()
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }
    return mt.manifest_from_dict(copy.deepcopy(d))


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


def test_table_becomes_one_model_file():
    result = reverse_engineer.to_model_files(_catalog([_customer_node()]))
    assert "core/customer.yml" in result
    assert yaml.safe_load(result["core/customer.yml"]) == EXPECTED


def test_long_check_expression_stays_on_one_line():
    expression = "id IN (" + ", ".join(str(i) for i in range(1000, 1030)) + ")"
    assert len(expression) > 150
    check = {"name": "ck_long", "expression": expression, "enforcement": "auto"}
    result = reverse_engineer.to_model_files(_catalog([_customer_node(checks=[check])]))
    text = result["core/customer.yml"]
    assert any(expression in line for line in text.splitlines()), text


def test_dmt_audit_tables_are_skipped():
    audit = _node("core", "dmt_audit", [_column("invocation_id", "string(36)", nullable=False)])
    lock = _node("core", "DMT_DEPLOY_LOCK", [_column("lock_name", "string(512)", nullable=False)])
    result = reverse_engineer.to_model_files(_catalog([_customer_node(), audit, lock]))
    assert list(result.keys()) == ["core/customer.yml"]