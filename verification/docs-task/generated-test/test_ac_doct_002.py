# hotdocs-criterion: sha256:967d3913f37d237024936ec6e2f8f81fd97e4cc2eba31c7d0215f825508d2994
import json
import os

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    project_dir = os.path.join(str(root), "shop")
    os.makedirs(project_dir, exist_ok=True)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: dev.duckdb\n"
        + "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "  - name: product\n"
        + "    columns:\n"
        + "      - name: product_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "        references: ref('customer')\n"
        + "      - name: product_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "        references: ref('product')\n",
    )
    return project_dir


def test_ac_doct_002_docs_generate_and_missing_plan(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _make_project(tmp_path)
    monkeypatch.chdir(project_dir)

    rc = docs_task.main(
        ["docs", "generate", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err
    assert "Docs written to" in captured.out

    docs_dir = os.path.join(project_dir, "target", "docs")
    assert os.path.isfile(os.path.join(docs_dir, "index.html"))

    with open(os.path.join(docs_dir, "graph.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    graph = data["graph"]
    nodes = graph["nodes"]
    edges = graph["edges"]
    assert len(nodes) == 3
    assert len(edges) == 2
    node_ids = {n["id"] for n in nodes}
    keys_layout = data["layouts"]["keys"]
    positions = keys_layout["positions"]
    for node_id in node_ids:
        assert node_id in positions, node_id

    assert not os.path.exists(os.path.join(project_dir, "target", "plan.json"))
    rc2 = docs_task.main(
        [
            "docs",
            "generate",
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
            "--with-plan",
        ]
    )
    captured2 = capsys.readouterr()
    assert rc2 == 1
    assert "no plan found: run dmt plan" in (captured2.out + captured2.err)