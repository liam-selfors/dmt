# hotdocs-criterion: sha256:a5854b5f6aa77ffadeef9194d2b8cd20b183e80c5b0f65a57b33d0e552b16745
"""CS-MAC-001: compiling a project with customer and orders entities, where
orders.customer_id references ref('customer'), exits 0 and writes
target/manifest.json holding both entities and a foreign key from
orders.customer_id to customer.customer_id."""

import json
import os
from pathlib import Path

import compile_task


PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
    "profile: shop\n"
)

PROFILES_YML_HEAD = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(root: Path) -> Path:
    project = root / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    db_path = str(project / "shop.duckdb")
    profiles = PROFILES_YML_HEAD + "      path: " + json.dumps(db_path) + "\n"
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project / "models" / "shop.yml").write_text(MODEL_YML, encoding="utf-8")
    return project


def _run(argv):
    try:
        return compile_task.main(argv)
    except SystemExit as exc:  # tolerate argparse-style exits
        code = exc.code
        return 0 if code is None else code


def test_cs_mac_001_compile_resolves_ref_into_foreign_key(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)

    rc = _run([
        "compile",
        "--project-dir", str(project),
        "--profiles-dir", str(project),
        "--target", "dev",
    ])
    assert rc == 0, "dmt compile exited " + repr(rc)

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), "target/manifest.json was not written"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    nodes = manifest["nodes"]
    customer_id = "entity.shop.customer"
    orders_id = "entity.shop.orders"
    assert customer_id in nodes, sorted(nodes)
    assert orders_id in nodes, sorted(nodes)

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
        fk for fk in fks
        if fk["columns"] == ["customer_id"]
        and fk["ref_unique_id"] == customer_id
        and fk["referenced_columns"] == ["customer_id"]
    ]
    assert len(matching) == 1, "no foreign key orders.customer_id -> customer.customer_id in " + repr(fks)

    # customer has no foreign keys of its own
    assert customer["foreign_keys"] == []