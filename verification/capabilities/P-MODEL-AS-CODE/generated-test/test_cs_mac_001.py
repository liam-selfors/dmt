# hotdocs-criterion: sha256:afd510435c45c6b5ed7e3bde9f6d3b9ac4bd2be17aa6661a2ebe4164774264ed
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


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _find_entity(nodes, name):
    matches = [
        n for n in nodes.values()
        if n.get("name") == name and n.get("resource_type") == "entity"
    ]
    assert len(matches) == 1, "expected exactly one entity named " + repr(name) + ", got " + repr(matches)
    return matches[0]


def test_cs_mac_001_compile_resolves_ref_into_foreign_key(tmp_path, monkeypatch):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write(str(project_dir / "dmt_project.yml"), PROJECT_YML)
    _write(str(project_dir / "profiles.yml"), PROFILES_YML)
    _write(str(project_dir / "models" / "shop.yml"), MODEL_YML)

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(project_dir))

    code = compile_task.main([
        "compile",
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ])
    assert code == 0

    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file()
    with open(str(manifest_path), "r", encoding="utf-8") as fh:
        manifest = json.load(fh)

    nodes = manifest["nodes"]
    customer = _find_entity(nodes, "customer")
    orders = _find_entity(nodes, "orders")

    assert customer["unique_id"] == "entity.shop.customer"
    assert orders["unique_id"] == "entity.shop.orders"
    assert "entity.shop.customer" in nodes
    assert "entity.shop.orders" in nodes

    assert customer["primary_key"] is not None
    assert customer["primary_key"]["columns"] == ["customer_id"]

    fks = [
        fk for fk in orders["foreign_keys"]
        if fk["columns"] == ["customer_id"]
        and fk["ref_unique_id"] == customer["unique_id"]
        and fk["referenced_columns"] == ["customer_id"]
    ]
    assert len(fks) == 1, "foreign key from orders.customer_id to customer.customer_id missing: " + repr(orders["foreign_keys"])