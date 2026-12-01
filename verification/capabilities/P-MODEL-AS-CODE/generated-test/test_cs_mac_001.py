# hotdocs-criterion: sha256:b8803b63232c843d511c348f620e696e94d5ae9bdac9a555f70ce75000b20a1c
import json
import os

import compile_task
import dependency_graph
import dmt_cli
import dmt_init
import manifest_types
import model_compiler
import model_file_loader
import model_schema
import package_manager
import project_config
import selector_engine
import state_compare
import type_system


PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
    "profile: shop\n"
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


def _run(argv):
    try:
        return compile_task.main(argv)
    except SystemExit as exc:
        code = exc.code
        return 0 if code is None else code


def test_cs_mac_001_compile_resolves_foreign_key(tmp_path, monkeypatch):
    project = tmp_path / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    (project / "profiles.yml").write_text(PROFILES_YML, encoding="utf-8")
    (project / "models" / "shop.yml").write_text(MODEL_YML, encoding="utf-8")

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project)

    code = _run([
        "compile",
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ])
    assert code == 0

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))

    nodes = data["nodes"]
    by_name = {}
    for uid, node in nodes.items():
        if node.get("resource_type") == "entity":
            by_name[node["name"]] = (uid, node)

    assert "customer" in by_name
    assert "orders" in by_name

    customer_uid, customer = by_name["customer"]
    orders_uid, orders = by_name["orders"]

    pk = customer["primary_key"]
    assert pk is not None
    assert pk["columns"] == ["customer_id"]

    matching = [
        fk for fk in orders["foreign_keys"]
        if fk["columns"] == ["customer_id"]
        and fk["ref_unique_id"] == customer_uid
        and fk["referenced_columns"] == ["customer_id"]
    ]
    assert len(matching) == 1, orders["foreign_keys"]