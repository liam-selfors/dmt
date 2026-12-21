# hotdocs-criterion: sha256:47d42550d96389cec91591c2f0da6875cddb16986dced8b10fb13eeb4b40c7ee
import json
from pathlib import Path

import compile_task


DMT_PROJECT_YML = (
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


def _build_project(root):
    proj = Path(root) / "shop"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(DMT_PROJECT_YML)
    (proj / "profiles.yml").write_text(PROFILES_YML)
    (proj / "models" / "shop.yml").write_text(MODEL_YML)
    return proj


def _find_entity(nodes, name):
    matches = [
        (uid, node)
        for uid, node in nodes.items()
        if node.get("name") == name and node.get("resource_type") == "entity"
    ]
    assert len(matches) == 1, "expected exactly one entity named " + repr(name) + ", got " + repr(list(nodes))
    return matches[0]


def test_cs_mac_001_compile_resolves_ref_into_foreign_key(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    proj = _build_project(tmp_path)
    monkeypatch.chdir(proj)

    rc = compile_task.main(
        ["compile", "--project-dir", str(proj), "--profiles-dir", str(proj)]
    )
    assert rc == 0

    manifest_path = proj / "target" / "manifest.json"
    assert manifest_path.is_file()
    data = json.loads(manifest_path.read_text())

    nodes = data["nodes"]
    assert isinstance(nodes, dict)

    customer_uid, customer = _find_entity(nodes, "customer")
    orders_uid, orders = _find_entity(nodes, "orders")
    assert customer_uid == "entity.shop.customer"
    assert orders_uid == "entity.shop.orders"
    assert customer["unique_id"] == customer_uid
    assert orders["unique_id"] == orders_uid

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
    assert len(matching) == 1, "foreign keys of orders: " + repr(fks)