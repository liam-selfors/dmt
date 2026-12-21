# hotdocs-criterion: sha256:c61fde28dd5fcf85f371cf078034403db36a09fd455b5f81d3834ce1e9406661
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


def write_project(project_dir):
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
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string(320)\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "        references: \"ref('customer')\"\n"
        + "  - name: order_item\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "        references: \"ref('orders')\"\n",
        encoding="utf-8",
    )


BLOCK_OPEN = re.compile(r"^  ([A-Za-z0-9_]+) \{$")
BLOCK_CLOSE = re.compile(r"^  \}$")
REL = re.compile(
    r'^  ([A-Za-z0-9_]+) (\|o|\|\|)--(o\{|o\|) ([A-Za-z0-9_]+) : "([^"]*)"$'
)


def test_cs_erd_002_mermaid_export_has_block_per_entity_and_line_per_fk(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    write_project(project_dir)

    code = docs_task.main(
        [
            "erd",
            "export",
            "--format",
            "mermaid",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert code == 0, output

    lines = output.splitlines()
    stripped = [line.strip() for line in lines]
    assert "erDiagram" in stripped, output
    start = stripped.index("erDiagram")
    diagram = lines[start:]

    blocks = []
    closes = 0
    rels = []
    for line in diagram:
        m = BLOCK_OPEN.match(line)
        if m:
            blocks.append(m.group(1))
            continue
        if BLOCK_CLOSE.match(line):
            closes += 1
            continue
        r = REL.match(line)
        if r:
            rels.append((r.group(1), r.group(4)))

    assert sorted(blocks) == ["customer", "order_item", "orders"], output
    assert closes == 3, output
    assert len(rels) == 2, output
    assert sorted(rels) == [("customer", "orders"), ("orders", "order_item")], output