# hotdocs-criterion: sha256:4f324d510ec51fa36c9013c8671916200529b117694727d4a5a447f221598e54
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


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_cs_mac_001_compile_writes_manifest_with_entities_and_fk(tmp_path, monkeypatch):
    project = tmp_path / "shop"
    profiles = tmp_path / "profiles"
    _write(str(project / "dmt_project.yml"), PROJECT_YML)
    _write(str(project / "models" / "shop.yml"), MODEL_YML)
    _write(str(profiles / "profiles.yml"), PROFILES_YML)

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(project))

    rc = compile_task.main(
        [
            "compile",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(profiles),
        ]
    )
    assert rc == 0

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), "target/manifest.json was not written"
    with open(str(manifest_path), encoding="utf-8") as fh:
        manifest = json.load(fh)

    nodes = manifest["nodes"]
    assert isinstance(nodes, dict)

    by_name = {}
    for uid, node in nodes.items():
        if node.get("resource_type") == "entity":
            by_name[node["name"].lower()] = (uid, node)

    assert "customer" in by_name, "manifest lacks entity customer"
    assert "orders" in by_name, "manifest lacks entity orders"

    customer_uid, customer = by_name["customer"]
    orders_uid, orders = by_name["orders"]
    assert customer["unique_id"] == customer_uid
    assert orders["unique_id"] == orders_uid

    pk = customer["primary_key"]
    assert pk is not None
    assert [c.lower() for c in pk["columns"]] == ["customer_id"]

    fks = orders["foreign_keys"]
    matching = [
        fk
        for fk in fks
        if [c.lower() for c in fk["columns"]] == ["customer_id"]
        and fk["ref_unique_id"] == customer_uid
        and [c.lower() for c in fk["referenced_columns"]] == ["customer_id"]
    ]
    assert len(matching) == 1, (
        "expected one foreign key orders.customer_id -> customer.customer_id, got "
        + repr(fks)
    )