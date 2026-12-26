# hotdocs-criterion: sha256:21c9c3ae11773f983e9a31fe03f19d8d612f99f5df7a013c22bddb1db7080efd
import json
import os
from pathlib import Path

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
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('customer')\"\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_project(root):
    project = Path(root) / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(DMT_PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "shop.yml").write_text(MODEL_YML)
    return project


def test_cs_mac_001_compile_resolves_ref_to_foreign_key(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _make_project(tmp_path)
    monkeypatch.chdir(project)

    code = compile_task.main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    assert code == 0

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file()
    data = json.loads(manifest_path.read_text())

    nodes = data["nodes"]
    customer_id = "entity.shop.customer"
    orders_id = "entity.shop.orders"
    assert customer_id in nodes
    assert orders_id in nodes

    customer = nodes[customer_id]
    orders = nodes[orders_id]
    assert customer["name"] == "customer"
    assert orders["name"] == "orders"
    assert customer["resource_type"] == "entity"
    assert orders["resource_type"] == "entity"

    pk = customer["primary_key"]
    assert pk is not None
    assert pk["columns"] == ["customer_id"]

    fks = orders["foreign_keys"]
    matching = [
        fk
        for fk in fks
        if fk["columns"] == ["customer_id"]
        and fk["ref_unique_id"] == customer_id
        and fk["referenced_columns"] == ["customer_id"]
    ]
    assert len(matching) == 1, fks