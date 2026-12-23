# hotdocs-criterion: sha256:6134ada6b1402b9726007929e26ca20da965bb0abd803e9fe1abd911bb7700b0
"""CS-MAC-001: `dmt compile` resolves ref('customer') into a foreign key in target/manifest.json."""

import json
import os

import compile_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: shop.duckdb\n"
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
    "        type: string\n"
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root):
    project_dir = os.path.join(str(root), "shop")
    _write(os.path.join(project_dir, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(project_dir, "profiles.yml"), PROFILES_YML)
    _write(os.path.join(project_dir, "models", "shop.yml"), MODEL_YML)
    return project_dir


def test_cs_mac_001_compile_writes_manifest_with_fk(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _build_project(tmp_path)
    monkeypatch.chdir(project_dir)

    code = compile_task.main(
        ["compile", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    assert code == 0

    manifest_path = os.path.join(project_dir, "target", "manifest.json")
    assert os.path.isfile(manifest_path)
    with open(manifest_path, "r", encoding="utf-8") as fh:
        manifest = json.load(fh)

    nodes = field(manifest, "nodes")
    assert "entity.shop.customer" in nodes
    assert "entity.shop.orders" in nodes

    customer = nodes["entity.shop.customer"]
    orders = nodes["entity.shop.orders"]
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
        and field(fk, "ref_unique_id") == "entity.shop.customer"
        and list(field(fk, "referenced_columns")) == ["customer_id"]
    ]
    assert len(matching) == 1, fks