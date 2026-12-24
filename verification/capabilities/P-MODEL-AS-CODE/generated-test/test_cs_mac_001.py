# hotdocs-criterion: sha256:6e62efb9136a54dbb399b349e2b9377e63450b64ec78bfa16f5c01b7734722e6
"""CS-MAC-001: "dmt compile" resolves ref('customer') into a foreign key in
target/manifest.json."""

import json
import os

import compile_task


DMT_PROJECT_YML = "name: shop\nconfig-version: 1\n"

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    project_dir = os.path.join(str(root), "shop")
    _write(os.path.join(project_dir, "dmt_project.yml"), DMT_PROJECT_YML)
    _write(os.path.join(project_dir, "profiles.yml"), PROFILES_YML)
    _write(os.path.join(project_dir, "models", "shop.yml"), MODEL_YML)
    return project_dir


def _node_by_name(nodes, name):
    matches = [
        n for n in nodes.values()
        if field(n, "name") == name and field(n, "resource_type") == "entity"
    ]
    assert len(matches) == 1, "expected exactly one entity named " + repr(name)
    return matches[0]


def test_compile_writes_manifest_with_entities_and_foreign_key(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project_dir = _make_project(tmp_path)
    monkeypatch.chdir(project_dir)

    code = compile_task.main(
        ["compile", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    assert code == 0

    manifest_path = os.path.join(project_dir, "target", "manifest.json")
    assert os.path.isfile(manifest_path)
    with open(manifest_path, encoding="utf-8") as fh:
        manifest = json.load(fh)

    nodes = manifest["nodes"]
    customer = _node_by_name(nodes, "customer")
    orders = _node_by_name(nodes, "orders")

    customer_id = field(customer, "unique_id")
    orders_id = field(orders, "unique_id")
    assert customer_id == "entity.shop.customer"
    assert orders_id == "entity.shop.orders"
    assert customer_id in nodes
    assert orders_id in nodes

    pk = field(customer, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["customer_id"]

    fks = [
        fk for fk in field(orders, "foreign_keys")
        if list(field(fk, "columns")) == ["customer_id"]
    ]
    assert len(fks) == 1
    fk = fks[0]
    assert field(fk, "ref_unique_id") == customer_id
    assert list(field(fk, "referenced_columns")) == ["customer_id"]