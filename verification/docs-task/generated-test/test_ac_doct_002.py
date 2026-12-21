# hotdocs-criterion: sha256:456fab538ac21e9609bb9bbfca185d6655c180e9f5f0a8d51bcb3bc7f1ea2a04
import json
import os

import docs_task


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: varchar(200)\n"
    "  - name: product\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: title\n"
    "        type: varchar(200)\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        nullable: false\n"
    "      - name: product_id\n"
    "        type: integer\n"
    "        nullable: false\n"
    "    foreign_keys:\n"
    "      - columns: [customer_id]\n"
    "        references: ref('customer')\n"
    "      - columns: [product_id]\n"
    "        references: ref('product')\n"
)


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YAML, encoding="utf-8")
    return project


def test_docs_generate_writes_site_and_with_plan_requires_plan(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)
    project = _make_project(tmp_path)
    d = str(project)

    rc = docs_task.main(
        ["docs", "generate", "--project-dir", d, "--profiles-dir", d]
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err

    docs_dir = project / "target" / "docs"
    assert (docs_dir / "index.html").is_file()
    assert "Docs written to" in captured.out

    data = json.loads((docs_dir / "graph.json").read_text(encoding="utf-8"))
    graph = data["graph"]
    assert len(graph["nodes"]) == 3
    assert len(graph["edges"]) == 2
    positions = data["layouts"]["keys"]["positions"]
    for node in graph["nodes"]:
        assert node["id"] in positions
        pos = positions[node["id"]]
        for key in ("x", "y", "w", "h"):
            assert key in pos

    assert not (project / "target" / "plan.json").exists()

    rc2 = docs_task.main(
        ["docs", "generate", "--project-dir", d, "--profiles-dir", d, "--with-plan"]
    )
    captured2 = capsys.readouterr()
    assert rc2 == 1
    assert "no plan found: run dmt plan" in (captured2.out + captured2.err)