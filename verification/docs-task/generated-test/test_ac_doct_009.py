# hotdocs-criterion: sha256:9d8a60f27e6040cec9ec423858986bc28cced1796f98dcb2a3244ff89121b3db
import copy
import os
import sys

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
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
    return project


def _loaded_exporters():
    found = []
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        path = os.path.realpath(f)
        parts = path.replace("\\", "/").split("/")
        is_flat = parts[-1] == "erd_exporters.py"
        is_pkg = parts[-1] == "__init__.py" and len(parts) >= 2 and parts[-2] == "erd_exporters"
        if (is_flat or is_pkg) and callable(getattr(mod, "export", None)):
            found.append(mod)
    return found


def _node_ids(graph):
    return [field(n, "id") for n in field(graph, "nodes")]


def test_erd_export_restricts_graph_to_selection(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    d = str(project)

    rc = docs_task.main(["erd", "export", "--project-dir", d, "--format", "dot"])
    assert rc == 0

    modules = _loaded_exporters()
    assert modules, "erd_exporters module was not loaded by the first run"

    recorded = []

    def fake_export(graph, fmt, *, column_mode="all", layout=None, repo_root=None):
        recorded.append(copy.deepcopy(graph))
        return ""

    for mod in modules:
        monkeypatch.setattr(mod, "export", fake_export)

    rc1 = docs_task.main(["erd", "export", "--project-dir", d, "--format", "dot", "-s", "orders"])
    rc2 = docs_task.main(["erd", "export", "--project-dir", d, "--format", "dot", "-s", "+orders"])
    rc3 = docs_task.main(["erd", "export", "--project-dir", d, "--format", "dot"])
    assert (rc1, rc2, rc3) == (0, 0, 0)
    assert len(recorded) == 3

    g1, g2, g3 = recorded

    assert _node_ids(g1) == ["entity.shop.orders"]
    assert list(field(g1, "edges")) == []

    for g in (g2, g3):
        assert sorted(_node_ids(g)) == ["entity.shop.customer", "entity.shop.orders"]
        edges = list(field(g, "edges"))
        assert len(edges) == 1
        e = edges[0]
        assert field(e, "source") == "entity.shop.orders"
        assert field(e, "target") == "entity.shop.customer"
        assert field(e, "name") == "fk_orders_customer"