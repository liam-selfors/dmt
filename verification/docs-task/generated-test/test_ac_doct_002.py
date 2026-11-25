# hotdocs-criterion: sha256:0d7e98c4a29803eb575eb4236ee2f101792ff74371e807cbc8971e0e6defbfe0
import json
from pathlib import Path

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(root):
    _write(root / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    db_path = str(root / "dev.duckdb")
    _write(
        root / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        root / "models" / "shop.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: name\n"
        "        type: varchar(100)\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: ref('customer')\n"
        "  - name: order_item\n"
        "    columns:\n"
        "      - name: order_item_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: ref('orders')\n",
    )


def test_docs_generate_writes_site_and_with_plan_requires_plan(tmp_path, capsys):
    project = tmp_path / "shop"
    project.mkdir()
    _make_project(project)
    d = str(project)

    rc = docs_task.main(["docs", "generate", "--project-dir", d, "--profiles-dir", d])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    docs_dir = project / "target" / "docs"
    assert (docs_dir / "index.html").is_file()
    graph_path = docs_dir / "graph.json"
    assert graph_path.is_file()
    data = json.loads(graph_path.read_text(encoding="utf-8"))
    graph = data["graph"]
    assert len(graph["nodes"]) == 3
    assert len(graph["edges"]) == 2
    positions = data["layouts"]["keys"]["positions"]
    for node in graph["nodes"]:
        assert node["id"] in positions
    assert "Docs written to" in out.out

    assert not (project / "target" / "plan.json").exists()
    rc2 = docs_task.main(
        ["docs", "generate", "--project-dir", d, "--profiles-dir", d, "--with-plan"]
    )
    out2 = capsys.readouterr()
    assert rc2 == 1
    assert "no plan found: run dmt plan" in (out2.out + out2.err)