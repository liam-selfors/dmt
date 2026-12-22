# hotdocs-criterion: sha256:f1756cc444f9e44c2155e1e5d94b108442bcf1a5c8d4fe6c3f317393901f2c4d
"""CS-MAC-001: dmt compile resolves ref('customer') into a foreign key in target/manifest.json."""

import json
import os
from pathlib import Path

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: shop.duckdb\n"
    "      schema: main\n"
)

CUSTOMER_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
)

ORDERS_YML = (
    "version: 1\n"
    "entities:\n"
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


def _write_project(root):
    (root / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    (root / "profiles.yml").write_text(PROFILES_YML, encoding="utf-8")
    models = root / "models"
    models.mkdir()
    (models / "customer.yml").write_text(CUSTOMER_YML, encoding="utf-8")
    (models / "orders.yml").write_text(ORDERS_YML, encoding="utf-8")


def test_cs_mac_001_compile_writes_entities_and_foreign_key(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    project.mkdir()
    _write_project(project)

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project)

    code = compile_task.main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    assert code == 0

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))

    nodes = data["nodes"]
    assert "entity.shop.customer" in nodes
    assert "entity.shop.orders" in nodes

    customer = nodes["entity.shop.customer"]
    orders = nodes["entity.shop.orders"]
    assert customer["name"] == "customer"
    assert customer["resource_type"] == "entity"
    assert orders["name"] == "orders"
    assert orders["resource_type"] == "entity"

    pk = customer["primary_key"]
    assert pk is not None
    assert pk["columns"] == ["customer_id"]

    fks = orders["foreign_keys"]
    matching = [
        fk
        for fk in fks
        if fk["columns"] == ["customer_id"]
        and fk["ref_unique_id"] == "entity.shop.customer"
        and fk["referenced_columns"] == ["customer_id"]
    ]
    assert len(matching) == 1, fks