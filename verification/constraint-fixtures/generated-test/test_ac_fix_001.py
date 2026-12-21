# hotdocs-criterion: sha256:f8ce94894315a7448b161adb48b8f18383cb4ffc58eb16f6afd628c3b758f66e
import importlib.util
import os
import sys
from pathlib import Path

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


def _column(name, type_text):
    return {
        "name": name,
        "type": type_text,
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


def _node(name, columns):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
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


def _manifest():
    mt = _manifest_types()
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": _node(
                "customer", [_column("id", "integer"), _column("email", "string")]
            ),
            "entity.shop.orders": _node(
                "orders",
                [
                    _column("id", "integer"),
                    _column("customer_id", "integer"),
                    _column("amount", "decimal(12,2)"),
                ],
            ),
        },
    }
    return mt.manifest_from_dict(d)


Z_YML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: z1\n"
    "    insert:\n"
    "      customer:\n"
    "        - {id: 1, email: \"a@b.c\"}\n"
    "    expect: accepted\n"
)

A_YAML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: a1\n"
    "    setup: [z1]\n"
    "    insert:\n"
    "      core.Orders:\n"
    "        - {ID: 1, customer_id: 99, amount: 5}\n"
    "        - {id: 2, customer_id: null, amount: 1.5}\n"
    "    expect: caught\n"
    "    constraint: fk_orders_customer\n"
    "    description: Orphan\n"
)


def test_ac_fix_001_loads_fixtures_in_path_order(tmp_path):
    project = tmp_path / "project"
    (project / "fixtures" / "sub").mkdir(parents=True)
    (project / "fixtures" / "z.yml").write_text(Z_YML, encoding="utf-8")
    (project / "fixtures" / "sub" / "a.yaml").write_text(A_YAML, encoding="utf-8")
    (project / "fixtures" / "notes.txt").write_text("not yaml: [", encoding="utf-8")

    manifest = _manifest()
    fixtures = constraint_fixtures.load_fixtures(
        str(project), ["fixtures", "missing"], manifest
    )

    assert len(fixtures) == 2
    a1, z1 = fixtures
    assert field(a1, "name") == "a1"
    assert field(z1, "name") == "z1"

    assert field(a1, "path") == "fixtures/sub/a.yaml"
    assert field(a1, "description") == "Orphan"
    assert list(field(a1, "setup")) == ["z1"]
    inserts = field(a1, "inserts")
    assert len(inserts) == 1
    assert field(inserts[0], "unique_id") == "entity.shop.orders"
    rows = field(inserts[0], "rows")
    expected_rows = [
        {"id": 1, "customer_id": 99, "amount": 5},
        {"id": 2, "customer_id": None, "amount": 1.5},
    ]
    assert [dict(r) for r in rows] == expected_rows
    assert list(rows[0].keys()) == ["id", "customer_id", "amount"]
    assert list(rows[1].keys()) == ["id", "customer_id", "amount"]
    assert field(a1, "expect") == "caught"
    assert field(a1, "constraint") == "fk_orders_customer"

    assert field(z1, "path") == "fixtures/z.yml"
    assert field(z1, "description") == ""
    assert list(field(z1, "setup")) == []
    assert field(z1, "constraint") is None
    assert field(z1, "expect") == "accepted"
    z_inserts = field(z1, "inserts")
    assert len(z_inserts) == 1
    assert field(z_inserts[0], "unique_id") == "entity.shop.customer"
    assert [dict(r) for r in field(z_inserts[0], "rows")] == [
        {"id": 1, "email": "a@b.c"}
    ]


def test_ac_fix_001_empty_project_returns_empty_list(tmp_path):
    project = tmp_path / "empty"
    project.mkdir()
    manifest = _manifest()
    result = constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)
    assert result == []
    assert os.listdir(str(project)) == []