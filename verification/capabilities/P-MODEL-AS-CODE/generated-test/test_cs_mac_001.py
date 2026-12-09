# hotdocs-criterion: sha256:79baffbd59338033d06c4ffd61a9e187df24a2c1d279a581ef480211b8c0a09e
"""CS-MAC-001: "dmt compile" resolves ref('customer') into a foreign key in
target/manifest.json.

Given a project whose model files declare an entity "customer" with
  primary key customer_id and an entity "orders" whose customer_id
  column references ref('customer')
When "dmt compile" runs in that project
Then it exits 0 and target/manifest.json contains both entities and a
  foreign key from orders.customer_id to customer.customer_id
"""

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
    "      - name: amount\n"
    "        type: decimal(12,2)\n"
)


def _make_project(root):
    project = Path(root) / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    (project / "profiles.yml").write_text(PROFILES_YML, encoding="utf-8")
    (project / "models" / "shop.yml").write_text(MODEL_YML, encoding="utf-8")
    return project


def _find_node(nodes, name):
    uid = "entity.shop." + name
    if uid in nodes:
        return uid, nodes[uid]
    for key, node in nodes.items():
        if field(node, "name") == name and field(node, "resource_type") == "entity":
            return key, node
    return None, None


def test_cs_mac_001_compile_resolves_ref_into_foreign_key(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _make_project(tmp_path)
    monkeypatch.chdir(project)

    code = compile_task.main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    captured = capsys.readouterr()
    assert code == 0, "dmt compile exited " + repr(code) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), "target/manifest.json was not written"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    nodes = manifest["nodes"]
    assert isinstance(nodes, dict)

    customer_id, customer = _find_node(nodes, "customer")
    orders_id, orders = _find_node(nodes, "orders")
    assert customer is not None, "entity customer missing from manifest: " + repr(sorted(nodes))
    assert orders is not None, "entity orders missing from manifest: " + repr(sorted(nodes))
    assert customer_id == "entity.shop.customer"
    assert orders_id == "entity.shop.orders"
    assert customer["resource_type"] == "entity"
    assert orders["resource_type"] == "entity"

    pk = customer["primary_key"]
    assert pk is not None
    assert pk["columns"] == ["customer_id"]

    order_columns = [c["name"] for c in orders["columns"]]
    assert "customer_id" in order_columns

    fks = orders["foreign_keys"]
    matching = [
        fk
        for fk in fks
        if fk["columns"] == ["customer_id"]
        and fk["ref_unique_id"] == customer_id
        and fk["referenced_columns"] == ["customer_id"]
    ]
    assert len(matching) == 1, "expected one FK orders.customer_id -> customer.customer_id, got " + repr(fks)