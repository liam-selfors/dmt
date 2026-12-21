# hotdocs-criterion: sha256:262b0913b75033ba72d37ac5a4033cb509f14fafa02aecb2adde3849296b0cee
"""CS-MAC-001: dmt compile resolves ref('customer') into a foreign key in target/manifest.json."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_compile_writes_manifest_with_entities_and_foreign_key(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    project_dir = tmp_path / "shop"
    _write(str(project_dir / "dmt_project.yml"), PROJECT_YML)
    _write(str(project_dir / "profiles.yml"), PROFILES_YML)
    _write(str(project_dir / "models" / "shop.yml"), MODEL_YML)
    monkeypatch.chdir(str(project_dir))

    code = compile_task.main(
        [
            "compile",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    assert code == 0

    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file(), "target/manifest.json was not written"

    with open(str(manifest_path), encoding="utf-8") as fh:
        manifest = json.load(fh)

    nodes = field(manifest, "nodes")
    customer_id = "entity.shop.customer"
    orders_id = "entity.shop.orders"
    assert customer_id in nodes, sorted(nodes)
    assert orders_id in nodes, sorted(nodes)

    customer = nodes[customer_id]
    orders = nodes[orders_id]
    assert field(customer, "name") == "customer"
    assert field(orders, "name") == "orders"
    assert field(customer, "resource_type") == "entity"
    assert field(orders, "resource_type") == "entity"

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