# hotdocs-criterion: sha256:5b36ed20723b714d39dd0822afe3d2c4ec25c8e7aea91e435da996b39dacc03b
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import constraint_fixtures


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(constraint_fixtures.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _column(name, type_text):
    return {
        "name": name, "type": type_text, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _entity(package, schema, name, columns):
    return {
        "unique_id": "entity." + package + "." + name,
        "resource_type": "entity", "package": package, "name": name,
        "database": None, "schema": schema, "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": columns, "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": [], "indexes": [], "physical": {},
        "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest(nodes):
    mt = _manifest_types()
    d = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }
    return mt.manifest_from_dict(d)


def _ac001_manifest():
    orders = _entity("shop", "core", "orders",
                     [_column("id", "bigint"), _column("amount", "integer")])
    return _manifest([orders])


def _ac002_manifest():
    crm_customer = _entity("crm_pkg", "crm", "customer", [_column("id", "bigint")])
    shop_customer = _entity("shop", "core", "customer", [_column("id", "bigint")])
    orders = _entity("shop", "core", "orders",
                     [_column("id", "bigint"), _column("amount", "integer")])
    return _manifest([crm_customer, shop_customer, orders])


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_insert_resolution_problems(tmp_path):
    project = str(tmp_path / "proj")
    _write(os.path.join(project, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    text = (
        "version: 1\n"
        "fixtures:\n"
        "  - name: f4\n"
        "    insert:\n"
        "      customer:\n"
        "        - {id: 1}\n"
        "    expect: accepted\n"
        "  - name: f5\n"
        "    insert:\n"
        "      nowhere:\n"
        "        - {id: 1}\n"
        "      orders:\n"
        "        - {id: 1, colour: red, amount: [1, 2]}\n"
        "    expect: rejected\n"
    )
    _write(os.path.join(project, "fixtures", "b.yml"), text)

    with pytest.raises(constraint_fixtures.FixtureError) as info:
        constraint_fixtures.load_fixtures(project, ["fixtures"], _ac002_manifest())

    messages = list(info.value.messages)
    assert "fixtures/b.yml: f4: ambiguous entity customer: entity.crm_pkg.customer, entity.shop.customer" in messages
    assert "fixtures/b.yml: f5: unknown entity nowhere" in messages
    assert "fixtures/b.yml: f5: unknown column colour of orders" in messages
    assert "fixtures/b.yml: f5: value of amount must be a scalar or null" in messages
    assert str(info.value) == "\n".join(messages)


def test_insert_keys_resolve_case_insensitively(tmp_path):
    project = str(tmp_path / "proj")
    _write(os.path.join(project, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    text = (
        "version: 1\n"
        "fixtures:\n"
        "  - name: k1\n"
        "    insert:\n"
        "      CORE.ORDERS:\n"
        "        - {AMOUNT: 2, Id: 7}\n"
        "    expect: accepted\n"
    )
    _write(os.path.join(project, "fixtures", "ok.yml"), text)

    fixtures = constraint_fixtures.load_fixtures(project, ["fixtures"], _ac001_manifest())
    k1 = [f for f in fixtures if field(f, "name") == "k1"]
    assert len(k1) == 1
    inserts = field(k1[0], "inserts")
    normalized = [
        {"unique_id": field(i, "unique_id"), "rows": [dict(r) for r in field(i, "rows")]}
        for i in inserts
    ]
    assert normalized == [{"unique_id": "entity.shop.orders", "rows": [{"amount": 2, "id": 7}]}]
    assert list(normalized[0]["rows"][0].keys()) == ["amount", "id"]