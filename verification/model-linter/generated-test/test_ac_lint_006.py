# hotdocs-criterion: sha256:b0725ee9c4bbac3eefd8b97eeb4fe389a76149614461bd21c9b1536a84ed4c8f
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import model_linter


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), "manifest_types")


def _column(name, type_):
    return {
        "name": name,
        "type": type_,
        "nullable": False,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, name, description, columns, primary_key, unique_keys,
          foreign_keys, checks):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": unique_keys,
        "foreign_keys": foreign_keys,
        "checks": checks,
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest():
    mt = _manifest_types()
    customer = _node(
        "entity.shop.customer",
        "customer",
        "Customers of the shop.",
        [_column("id", "bigint")],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
        [],
        [],
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        "Orders placed in the shop.",
        [
            _column("id", "bigint"),
            _column("number", "string"),
            _column("customer_id", "bigint"),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [{"name": "uq_orders_number", "columns": ["number"], "enforcement": "auto"}],
        [{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        [{"name": "ck_orders_1", "expression": "id >= 0", "enforcement": "auto"}],
    )
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": mt.dmt_version(),
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return mt.manifest_from_dict(d)


def _fixtures():
    return [
        SimpleNamespace(constraint="FK_ORDERS_CUSTOMER"),
        SimpleNamespace(constraint=None),
        SimpleNamespace(constraint="ck_orders_1"),
    ]


def _fixture_findings(findings):
    return [f for f in findings if field(f, "rule") == "require-fixture"]


def _summary(f):
    return (
        field(f, "severity"),
        field(f, "node"),
        field(f, "column"),
        field(f, "message"),
    )


def test_ac_lint_006_require_fixture():
    manifest = _build_manifest()
    fixtures = _fixtures()

    # Default config: require-fixture is off.
    findings = model_linter.lint(manifest, None, fixtures)
    assert _fixture_findings(findings) == []

    # warn
    findings = model_linter.lint(
        manifest, {"rules": {"require-fixture": "warn"}}, fixtures
    )
    got = [_summary(f) for f in _fixture_findings(findings)]
    assert got == [
        ("warn", "entity.shop.customer", None,
         "constraint pk_customer of entity customer has no fixture"),
        ("warn", "entity.shop.orders", None,
         "constraint pk_orders of entity orders has no fixture"),
        ("warn", "entity.shop.orders", None,
         "constraint uq_orders_number of entity orders has no fixture"),
    ]

    # error with fixtures None
    findings = model_linter.lint(
        manifest, {"rules": {"require-fixture": "error"}}, None
    )
    orders = [
        f for f in _fixture_findings(findings)
        if field(f, "node") == "entity.shop.orders"
    ]
    assert len(orders) == 4
    for f in orders:
        assert field(f, "severity") == "error"
        assert field(f, "column") is None
    assert [field(f, "message") for f in orders] == [
        "constraint pk_orders of entity orders has no fixture",
        "constraint uq_orders_number of entity orders has no fixture",
        "constraint fk_orders_customer of entity orders has no fixture",
        "constraint ck_orders_1 of entity orders has no fixture",
    ]

    # rules() ends with require-owner, require-fixture
    rules = model_linter.rules()
    assert len(rules) >= 2
    assert [tuple(r) for r in rules[-2:]] == [
        ("require-owner", "off"),
        ("require-fixture", "off"),
    ]