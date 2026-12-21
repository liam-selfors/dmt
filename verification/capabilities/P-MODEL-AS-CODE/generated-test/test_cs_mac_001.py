# hotdocs-criterion: sha256:c55ed4c42df3e3a8b248f30a9f40a73ef8d0f21ace60f19c639bff61e19fdd8a
"""CS-MAC-001: dmt compile resolves ref('customer') into a foreign key in target/manifest.json."""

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


def _build_project(root):
    project = root / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "shop.yml").write_text(MODEL_YML)
    return project


def _find_entity(nodes, name):
    matches = [
        n for n in nodes.values()
        if n.get("name") == name and n.get("resource_type") == "entity"
    ]
    assert len(matches) == 1, "expected exactly one entity named " + repr(name)
    return matches[0]


def test_compile_writes_manifest_with_entities_and_foreign_key(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _build_project(tmp_path)
    monkeypatch.chdir(project)

    code = compile_task.main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    assert code == 0

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file()
    with open(manifest_path, encoding="utf-8") as fh:
        manifest = json.load(fh)

    nodes = manifest["nodes"]
    assert isinstance(nodes, dict)

    customer = _find_entity(nodes, "customer")
    orders = _find_entity(nodes, "orders")

    assert customer["unique_id"] in nodes
    assert orders["unique_id"] in nodes
    assert customer["unique_id"] == "entity.shop.customer"
    assert orders["unique_id"] == "entity.shop.orders"

    pk = customer["primary_key"]
    assert pk is not None
    assert list(pk["columns"]) == ["customer_id"]

    fks = orders["foreign_keys"]
    matching = [
        fk for fk in fks
        if list(fk["columns"]) == ["customer_id"]
        and fk["ref_unique_id"] == customer["unique_id"]
        and list(fk["referenced_columns"]) == ["customer_id"]
    ]
    assert len(matching) == 1, "foreign keys found: " + repr(fks)