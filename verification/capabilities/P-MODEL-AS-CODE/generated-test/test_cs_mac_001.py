# hotdocs-criterion: sha256:bd6a7a85942613f0bc8c984643bfa207b44f1a67d2790d740bd85ac9b6c781a8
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


def _write_project(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text(PROJECT_YML)
    (root / "profiles.yml").write_text(PROFILES_YML)
    models = root / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML)


def test_cs_mac_001_compile_resolves_ref_into_foreign_key(tmp_path, monkeypatch):
    project = tmp_path / "shop"
    _write_project(project)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project)

    rc = compile_task.main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    assert rc == 0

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

    pk = customer["primary_key"]
    assert pk is not None
    assert list(pk["columns"]) == ["customer_id"]

    fks = orders["foreign_keys"]
    matching = [
        fk
        for fk in fks
        if list(fk["columns"]) == ["customer_id"]
        and fk["ref_unique_id"] == customer_id
        and list(fk["referenced_columns"]) == ["customer_id"]
    ]
    assert len(matching) == 1, fks