# hotdocs-criterion: sha256:ab4ba60a48335be1c91235f7ee5a6c24c496b5bf8a9a56623cfd831be7c15d59
import importlib.util
import sys
from pathlib import Path

import dbt_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_dialect_core():
    gen = next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")
    base = gen / "dialect-core"
    flat = base / "dialect_core.py"
    path = flat if flat.is_file() else base / "dialect_core" / "__init__.py"
    existing = sys.modules.get("dialect_core")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "dialect_core")


def _node(unique_id, resource_type, name, schema, database, source_name, columns,
          primary_key=None, unique_keys=None, foreign_keys=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "shop",
        "name": name,
        "database": database,
        "schema": schema,
        "source_name": source_name,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _column(name, type_text, nullable=None):
    c = {
        "name": name,
        "type": type_text,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }
    if nullable is not None:
        c["nullable"] = nullable
    return c


def _manifest():
    customer = _node(
        "entity.shop.customer", "entity", "customer", "core", "wh", None,
        [_column("id", "bigint", False), _column("email", "string(320)")],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        unique_keys=[
            {"name": "uk_customer_email", "columns": ["email"], "enforcement": "auto"},
            {"name": "uk_customer_id_email", "columns": ["id", "email"], "enforcement": "auto"},
        ],
    )
    orders = _node(
        "entity.shop.orders", "entity", "orders", "core", "wh", None,
        [_column("id", "bigint", False), _column("region_id", "bigint", False)],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_region",
            "columns": ["region_id"],
            "ref_unique_id": "source.shop.erp.regions",
            "referenced_columns": ["region_id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
    )
    regions = _node(
        "source.shop.erp.regions", "source", "regions", "erp", None, "erp",
        [_column("region_id", "bigint", False)],
    )
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "source.shop.erp.regions": regions,
        },
    }


EXPECTED_LINES = [
    "version: 2",
    "sources:",
    "- name: core",
    "  schema: core",
    "  database: wh",
    "  tables:",
    "  - name: customer",
    "    meta:",
    "      dmt:",
    "        unique_id: entity.shop.customer",
    "    data_tests:",
    "    - dbt_utils.unique_combination_of_columns:",
    "        arguments:",
    "          combination_of_columns:",
    "          - id",
    "          - email",
    "    columns:",
    "    - name: id",
    "      data_type: BIGINT",
    "      data_tests:",
    "      - not_null",
    "      - unique",
    "    - name: email",
    "      data_type: VARCHAR(320)",
    "      data_tests:",
    "      - unique",
    "  - name: orders",
    "    meta:",
    "      dmt:",
    "        unique_id: entity.shop.orders",
    "    columns:",
    "    - name: id",
    "      data_type: BIGINT",
    "      data_tests:",
    "      - not_null",
    "      - unique",
    "    - name: region_id",
    "      data_type: BIGINT",
    "      data_tests:",
    "      - not_null",
]


def test_ac_dbtx_005_sources_file_exact_text():
    dialect_core = _load_dialect_core()
    dialect = dialect_core.BaseDialect()
    result = dbt_exporter.export(_manifest(), dialect)
    assert isinstance(result, dict)
    assert sorted(result.keys()) == ["sources/core.yml"]
    expected = "\n".join(EXPECTED_LINES) + "\n"
    assert result["sources/core.yml"] == expected