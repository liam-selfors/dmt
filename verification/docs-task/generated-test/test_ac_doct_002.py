# hotdocs-criterion: sha256:77318df365876602e0fd1bfdef2ddeb4c6eb00c0378796da6506808f8ca71e8e
"""AC-DOCT-002: `dmt docs generate` writes the site; `--with-plan` without a plan fails."""

import json
from pathlib import Path

import docs_task


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: varchar(200)\n"
    "  - name: product\n"
    "    columns:\n"
    "      - name: product_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: title\n"
    "        type: varchar(200)\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        nullable: false\n"
    "        references: ref('customer')\n"
    "      - name: product_id\n"
    "        type: integer\n"
    "        nullable: false\n"
    "        references: ref('product')\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "models").mkdir()
    (project / "models" / "shop.yml").write_text(MODEL_YAML)
    db_path = str(tmp_path / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + json.dumps(db_path) + "\n"
    )
    (project / "profiles.yml").write_text(profiles)
    return project


def test_docs_generate_and_with_plan_without_plan(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _make_project(tmp_path)
    d = str(project)

    rc = docs_task.main(["docs", "generate", "--project-dir", d, "--profiles-dir", d])
    out1 = capsys.readouterr()
    assert rc == 0, out1.out + out1.err

    docs_dir = project / "target" / "docs"
    assert (docs_dir / "index.html").is_file()
    graph_path = docs_dir / "graph.json"
    assert graph_path.is_file()
    data = json.loads(graph_path.read_text())

    graph = data["graph"]
    nodes = graph["nodes"]
    edges = graph["edges"]
    assert len(nodes) == 3
    assert len(edges) == 2

    keys_layout = data["layouts"]["keys"]
    positions = keys_layout["positions"]
    for node in nodes:
        assert node["id"] in positions, node["id"]

    assert "Docs written to" in out1.out

    assert not (project / "target" / "plan.json").exists()
    rc2 = docs_task.main(
        ["docs", "generate", "--project-dir", d, "--profiles-dir", d, "--with-plan"]
    )
    out2 = capsys.readouterr()
    assert rc2 == 1
    assert "no plan found: run dmt plan" in (out2.out + out2.err)