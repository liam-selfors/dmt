# hotdocs-criterion: sha256:c0c72cdbda3693460dc0140d4cb60d7be7900b6cfe2abb35dca7b425e5a7e4cb
"""CS-MAC-001: dmt compile resolves ref('customer') into a foreign key in target/manifest.json."""

import json
from pathlib import Path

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


def make_project(root):
    project = Path(root) / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "shop.yml").write_text(MODEL_YML)
    return project


def test_compile_writes_manifest_with_entities_and_foreign_key(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = make_project(tmp_path)
    monkeypatch.chdir(project)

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
    manifest = json.loads(manifest_path.read_text())

    nodes = field(manifest, "nodes")
    assert "entity.shop.customer" in nodes
    assert "entity.shop.orders" in nodes

    customer = nodes["entity.shop.customer"]
    orders = nodes["entity.shop.orders"]
    assert field(customer, "name") == "customer"
    assert field(orders, "name") == "orders"

    customer_pk = field(customer, "primary_key")
    assert customer_pk is not None
    assert list(field(customer_pk, "columns")) == ["customer_id"]

    fks = field(orders, "foreign_keys")
    matching = [
        fk
        for fk in fks
        if list(field(fk, "columns")) == ["customer_id"]
        and field(fk, "ref_unique_id") == "entity.shop.customer"
        and list(field(fk, "referenced_columns")) == ["customer_id"]
    ]
    assert len(matching) == 1, fks