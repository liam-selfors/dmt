# hotdocs-criterion: sha256:306ed0b5a237ef8fdb9f274106c8ca5b72143e2dc94cd735bd5b39afea65a094
import json
from pathlib import Path

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
)

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: shop.duckdb\n"
    "      schema: main\n"
)

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('customer')\"\n"
)


def _build_project(root):
    (root / "dmt_project.yml").write_text(PROJECT_YML)
    (root / "profiles.yml").write_text(PROFILES_YML)
    models = root / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML)


def test_cs_mac_001_compile_resolves_entities_and_foreign_key(tmp_path, monkeypatch):
    project = tmp_path / "shop"
    project.mkdir()
    _build_project(project)
    monkeypatch.chdir(project)

    rc = compile_task.main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    assert rc == 0

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text())

    nodes = field(manifest, "nodes")
    customer_id = "entity.shop.customer"
    orders_id = "entity.shop.orders"
    assert customer_id in nodes
    assert orders_id in nodes

    customer = nodes[customer_id]
    orders = nodes[orders_id]
    assert field(customer, "name") == "customer"
    assert field(orders, "name") == "orders"

    pk = field(customer, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["customer_id"]

    fks = field(orders, "foreign_keys")
    matching = [
        fk
        for fk in fks
        if list(field(fk, "columns")) == ["customer_id"]
        and field(fk, "ref_unique_id") == customer_id
        and list(field(fk, "referenced_columns")) == ["customer_id"]
    ]
    assert len(matching) == 1, fks