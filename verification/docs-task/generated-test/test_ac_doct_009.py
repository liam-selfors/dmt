# hotdocs-criterion: sha256:4083a9c2822063355768d7967cdb2b74d7409d8fc471920126f5eec5330f4915
import copy
import sys

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      schema: main\n"
        + "      path: " + repr(db_path) + "\n"
    )
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "      - name: email\n"
        + "        type: string\n"
        + "    primary_key: [customer_id]\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "    primary_key: [order_id]\n"
        + "    foreign_keys:\n"
        + "      - name: fk_orders_customer\n"
        + "        columns: [customer_id]\n"
        + "        references: " + "\"ref('customer')\"" + "\n"
    )
    return project


def _node_ids(graph):
    return [field(n, "id") for n in field(graph, "nodes")]


def _edges(graph):
    return list(field(graph, "edges"))


def test_erd_export_restricts_graph_to_selection(tmp_path, monkeypatch, capsys):
    project = _write_project(tmp_path)
    d = str(project)
    monkeypatch.setenv("DMT_PROFILES_DIR", d)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    rc = docs_task.main(["erd", "export", "--project-dir", d, "--format", "dot"])
    assert rc == 0
    capsys.readouterr()

    exporters = sys.modules.get("erd_exporters")
    assert exporters is not None, "erd_exporters was not loaded into sys.modules"

    recorded = []

    def fake_export(graph, fmt, *, column_mode="all", layout=None, repo_root=None):
        recorded.append(copy.deepcopy(graph))
        return ""

    monkeypatch.setattr(exporters, "export", fake_export)

    rc = docs_task.main(
        ["erd", "export", "--project-dir", d, "--format", "dot", "-s", "orders"]
    )
    assert rc == 0
    rc = docs_task.main(
        ["erd", "export", "--project-dir", d, "--format", "dot", "-s", "+orders"]
    )
    assert rc == 0
    rc = docs_task.main(["erd", "export", "--project-dir", d, "--format", "dot"])
    assert rc == 0
    capsys.readouterr()

    assert len(recorded) == 3

    g1, g2, g3 = recorded

    assert _node_ids(g1) == ["entity.shop.orders"]
    assert _edges(g1) == []

    for g in (g2, g3):
        assert sorted(_node_ids(g)) == ["entity.shop.customer", "entity.shop.orders"]
        edges = _edges(g)
        assert len(edges) == 1
        edge = edges[0]
        assert field(edge, "source") == "entity.shop.orders"
        assert field(edge, "target") == "entity.shop.customer"
        assert field(edge, "name") == "fk_orders_customer"