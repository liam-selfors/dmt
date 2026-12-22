# hotdocs-criterion: sha256:3b4654703dad8f81e39b0f6cecde7ca8701124d1a91ae49e0e4ff4ae72fd87b7
"""CS-MAC-001: dmt compile resolves ref('customer') into a foreign key in target/manifest.json."""

import json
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


def _make_project(root: Path) -> Path:
    proj = root / "shop"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    (proj / "profiles.yml").write_text(PROFILES_YML, encoding="utf-8")
    (proj / "models" / "shop.yml").write_text(MODEL_YML, encoding="utf-8")
    return proj


def test_cs_mac_001_compile_writes_manifest_with_foreign_key(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    proj = _make_project(tmp_path)
    monkeypatch.chdir(proj)

    rc = compile_task.main(
        ["compile", "--project-dir", str(proj), "--profiles-dir", str(proj)]
    )
    assert rc == 0

    manifest_path = proj / "target" / "manifest.json"
    assert manifest_path.is_file()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))

    nodes = data["nodes"]
    by_name = {}
    for uid, node in nodes.items():
        if node.get("resource_type") == "entity":
            by_name[node["name"]] = (uid, node)

    assert "customer" in by_name, sorted(nodes)
    assert "orders" in by_name, sorted(nodes)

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