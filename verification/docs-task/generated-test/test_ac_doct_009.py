# hotdocs-criterion: sha256:d559a807833a6c39e68c42492e9631f7447309d9143b535a54eea468ad92fe57
import os
import sys

import pytest

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = "name: shop\nconfig-version: 1\n"

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "      - name: email\n"
    "        type: string\n"
    "    primary_key: [customer_id]\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "    primary_key: [order_id]\n"
    "    foreign_keys:\n"
    "      - name: fk_orders_customer\n"
    "        columns: [customer_id]\n"
    "        references: \"ref('customer')\"\n"
)


def profiles_yml(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: main\n"
    )


@pytest.fixture
def project(tmp_path, monkeypatch):
    proj = tmp_path / "shop"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text(PROJECT_YML)
    (proj / "models").mkdir()
    (proj / "models" / "shop.yml").write_text(MODEL_YML)
    db_path = tmp_path / "dev.duckdb"
    prof = profiles_yml(db_path)
    (proj / "profiles.yml").write_text(prof)

    home = tmp_path / "home"
    for sub in (".dmt", ".dbt"):
        d = home / sub
        d.mkdir(parents=True)
        (d / "profiles.yml").write_text(prof)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("DMT_PROFILES_DIR", str(proj))
    monkeypatch.setenv("DBT_PROFILES_DIR", str(proj))
    monkeypatch.chdir(proj)
    return str(proj)


def node_ids(graph):
    return [field(n, "id") for n in field(graph, "nodes")]


def test_erd_export_restricts_graph_to_selection(project, monkeypatch, capsys):
    rc = docs_task.main(
        ["erd", "export", "--project-dir", project, "--format", "dot"]
    )
    assert rc == 0
    capsys.readouterr()

    assert "erd_exporters" in sys.modules
    exporters = sys.modules["erd_exporters"]

    recorded = []

    def fake_export(graph, fmt, *, column_mode="all", layout=None, repo_root=None):
        recorded.append(graph)
        return ""

    monkeypatch.setattr(exporters, "export", fake_export)

    rc1 = docs_task.main(
        ["erd", "export", "--project-dir", project, "--format", "dot", "-s", "orders"]
    )
    assert rc1 == 0
    rc2 = docs_task.main(
        ["erd", "export", "--project-dir", project, "--format", "dot", "-s", "+orders"]
    )
    assert rc2 == 0
    rc3 = docs_task.main(
        ["erd", "export", "--project-dir", project, "--format", "dot"]
    )
    assert rc3 == 0

    assert len(recorded) == 3
    g1, g2, g3 = recorded

    # Only orders selected: one node, no edges.
    assert node_ids(g1) == ["entity.shop.orders"]
    assert list(field(g1, "edges")) == []

    # +orders: both nodes, exactly the one FK edge.
    for g in (g2, g3):
        assert sorted(node_ids(g)) == ["entity.shop.customer", "entity.shop.orders"]
        edges = list(field(g, "edges"))
        assert len(edges) == 1
        edge = edges[0]
        assert field(edge, "source") == "entity.shop.orders"
        assert field(edge, "target") == "entity.shop.customer"
        assert field(edge, "name") == "fk_orders_customer"