# hotdocs-criterion: sha256:bf4db6812d9ded3eaab32122a57cd6e33b0976fe6640f59d4045459110e43eb1
"""CS-MAC-001: compiling a project with customer and orders entities, where
orders.customer_id references ref('customer'), exits 0 and writes a manifest
holding both entities and the foreign key orders.customer_id ->
customer.customer_id."""

import json
import os

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = "name: shop\n" + "config-version: 1\n"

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
    "      - name: amount\n"
    "        type: decimal(12,2)\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_cs_mac_001_compile_writes_manifest_with_entities_and_fk(tmp_path, monkeypatch):
    project = tmp_path / "shop"
    project.mkdir()
    _write(str(project / "dmt_project.yml"), PROJECT_YML)
    _write(str(project / "profiles.yml"), PROFILES_YML)
    _write(str(project / "models" / "shop.yml"), MODEL_YML)

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(project))

    code = compile_task.main(
        ["compile", "--profiles-dir", str(project), "--target", "dev"]
    )
    assert code == 0

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file()
    with open(str(manifest_path), "r", encoding="utf-8") as fh:
        manifest = json.load(fh)

    nodes = field(manifest, "nodes")
    assert "entity.shop.customer" in nodes
    assert "entity.shop.orders" in nodes

    customer = nodes["entity.shop.customer"]
    orders = nodes["entity.shop.orders"]
    assert field(customer, "resource_type") == "entity"
    assert field(customer, "name") == "customer"
    assert field(orders, "resource_type") == "entity"
    assert field(orders, "name") == "orders"

    pk = field(customer, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["customer_id"]

    fks = field(orders, "foreign_keys")
    matching = [
        fk
        for fk in fks
        if list(field(fk, "columns")) == ["customer_id"]
        and field(fk, "ref_unique_id") == "entity.shop.customer"
        and list(field(fk, "referenced_columns")) == ["customer_id"]
    ]
    assert len(matching) == 1, fks