# hotdocs-criterion: sha256:f2b9149e4db3c2fb84a8761bd3e99f18d0862c27eb7d7035746e073029ea5a26
import importlib.util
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
    gen = next(
        p for p in Path(constraint_fixtures.__file__).resolve().parents if p.name == "gen"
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


def _column(name, type_="bigint"):
    return {
        "name": name,
        "type": type_,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _entity(package, name, schema, columns):
    return {
        "unique_id": "entity." + package + "." + name,
        "resource_type": "entity",
        "package": package,
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column(c) for c in columns],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest(nodes):
    mt = _manifest_types()
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }
    return mt.manifest_from_dict(d)


def _write_minimal_project(root):
    (root / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")


def test_ac_fix_005_resolution_problems(tmp_path):
    manifest = _manifest(
        [
            _entity("crm_pkg", "customer", "crm", ["id", "name"]),
            _entity("shop", "customer", "core", ["id", "name"]),
            _entity("shop", "orders", "core", ["id", "customer_id", "amount"]),
        ]
    )
    project = tmp_path / "project"
    (project / "fixtures").mkdir(parents=True)
    _write_minimal_project(project)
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
        "        - {id: 2, colour: red}\n"
        "        - {id: 3, amount: [1, 2]}\n"
        "    expect: rejected\n"
    )
    (project / "fixtures" / "b.yml").write_text(text)

    with pytest.raises(constraint_fixtures.FixtureError) as excinfo:
        constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)

    messages = list(excinfo.value.messages)
    expected = [
        "fixtures/b.yml: f4: ambiguous entity customer: entity.crm_pkg.customer, entity.shop.customer",
        "fixtures/b.yml: f5: unknown entity nowhere",
        "fixtures/b.yml: f5: unknown column colour of orders",
        "fixtures/b.yml: f5: value of amount must be a scalar or null",
    ]
    for message in expected:
        assert message in messages, (message, messages)
    assert str(excinfo.value) == "\n".join(messages)


def test_ac_fix_005_case_insensitive_resolution(tmp_path):
    manifest = _manifest(
        [
            _entity("shop", "customer", "core", ["customer_id", "name"]),
            _entity("shop", "orders", "core", ["id", "customer_id", "amount"]),
        ]
    )
    project = tmp_path / "project"
    (project / "fixtures").mkdir(parents=True)
    _write_minimal_project(project)
    text = (
        "version: 1\n"
        "fixtures:\n"
        "  - name: k1\n"
        "    insert:\n"
        "      CORE.ORDERS:\n"
        "        - {AMOUNT: 2, Id: 7}\n"
        "    expect: accepted\n"
    )
    (project / "fixtures" / "ok.yml").write_text(text)

    fixtures = constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)
    by_name = {field(f, "name"): f for f in fixtures}
    assert "k1" in by_name
    inserts = field(by_name["k1"], "inserts")
    normalized = [
        {"unique_id": field(i, "unique_id"), "rows": [dict(r) for r in field(i, "rows")]}
        for i in inserts
    ]
    assert normalized == [
        {"unique_id": "entity.shop.orders", "rows": [{"amount": 2, "id": 7}]}
    ]
    assert list(normalized[0]["rows"][0].keys()) == ["amount", "id"]