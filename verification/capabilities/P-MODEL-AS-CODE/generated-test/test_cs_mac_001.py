# hotdocs-criterion: sha256:49abe7fe755ac2f788fb1bd06c1f6876d7bfd965b5f6e8ea55a3118db25aeac1
import json
import os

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


def test_cs_mac_001_compile_resolves_ref_to_foreign_key(tmp_path, monkeypatch):
    project = tmp_path / "shop"
    project.mkdir()
    _write(str(project / "dmt_project.yml"), PROJECT_YML)
    _write(str(project / "profiles.yml"), PROFILES_YML)
    _write(str(project / "models" / "shop.yml"), MODEL_YML)

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
    monkeypatch.chdir(str(project))

    code = compile_task.main(
        [
            "compile",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    assert code == 0

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file()
    with open(str(manifest_path), encoding="utf-8") as fh:
        manifest = json.load(fh)

    nodes = manifest["nodes"]
    by_name = {}
    for uid, node in nodes.items():
        if node.get("resource_type") == "entity":
            by_name[node["name"]] = (uid, node)

    assert "customer" in by_name
    assert "orders" in by_name

    customer_uid, customer = by_name["customer"]
    orders_uid, orders = by_name["orders"]
    assert customer_uid == "entity.shop.customer"
    assert orders_uid == "entity.shop.orders"

    pk = customer["primary_key"]
    assert pk is not None
    assert pk["columns"] == ["customer_id"]

    fks = orders["foreign_keys"]
    matching = [
        fk
        for fk in fks
        if fk["columns"] == ["customer_id"]
        and fk["ref_unique_id"] == customer_uid
        and fk["referenced_columns"] == ["customer_id"]
    ]
    assert len(matching) == 1, fks