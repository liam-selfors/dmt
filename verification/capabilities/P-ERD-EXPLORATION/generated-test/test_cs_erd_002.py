# hotdocs-criterion: sha256:af732bcc0c054a4374ae42e859714322864680060d9aedd6a8f14517a6ab0f26
import re

import dbt_importer
import docs_server
import docs_site
import docs_task
import erd_exporters
import erd_graph
import erd_layout
import erd_viewer_interact
import erd_viewer_render


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customers\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: name\n"
        + "        type: string\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('customers')\"\n"
        + "  - name: order_items\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('orders')\"\n"
        + "      - name: amount\n"
        + "        type: \"decimal(12,2)\"\n",
        encoding="utf-8",
    )


def test_cs_erd_002_mermaid_export(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)

    argv = [
        "erd",
        "export",
        "--format",
        "mermaid",
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = docs_task.main(argv)
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    assert code == 0, output

    lines = output.splitlines()
    assert any(line.strip() == "erDiagram" for line in lines), output

    block_re = re.compile(r"^\s*([A-Za-z0-9_.]+) \{\s*$")
    blocks = [m.group(1) for m in (block_re.match(l) for l in lines) if m]
    assert sorted(blocks) == ["customers", "order_items", "orders"], output

    rel_re = re.compile(
        r"^\s*([A-Za-z0-9_.]+) \|\|--(o\{|\|\{|o\||\|\|) ([A-Za-z0-9_.]+) : \"([^\"]*)\"\s*$"
    )
    rels = [m for m in (rel_re.match(l) for l in lines) if m]
    assert len(rels) == 2, output
    pairs = sorted((m.group(1), m.group(3)) for m in rels)
    assert pairs == [("customers", "orders"), ("orders", "order_items")], output
    for m in rels:
        assert m.group(4) != ""