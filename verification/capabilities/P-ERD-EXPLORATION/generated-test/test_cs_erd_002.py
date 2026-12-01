# hotdocs-criterion: sha256:668f55316cea6146a490bfacafb033fba949ae3f8ac61de786a9182c21c299db
import re
from pathlib import Path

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
    project_dir = Path(project_dir)
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: \"ref('customer')\"\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n"
        "  - name: order_item\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        references: \"ref('orders')\"\n"
        "      - name: quantity\n"
        "        type: integer\n",
        encoding="utf-8",
    )
    return project_dir


BLOCK_OPEN = re.compile(r"^\s+([A-Za-z0-9_]+) \{$")
BLOCK_CLOSE = re.compile(r"^\s+\}$")
REL_LINE = re.compile(
    r'^\s+([A-Za-z0-9_]+) (\|o|\|\|)--(o\{|o\|) ([A-Za-z0-9_]+) : "([^"]*)"$'
)


def test_cs_erd_002_mermaid_export_has_block_per_entity_and_line_per_fk(tmp_path, capsys):
    project_dir = write_project(tmp_path / "project")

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

    lines = captured.out.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == "erDiagram"]
    assert starts, "no erDiagram line in output:\n" + output
    diagram = lines[starts[0]:]
    assert diagram[0] == "erDiagram"

    blocks = []
    relationships = []
    inside = None
    for line in diagram[1:]:
        if not line.strip():
            continue
        if inside is None:
            m = BLOCK_OPEN.match(line)
            if m:
                inside = m.group(1)
                blocks.append(inside)
                continue
            r = REL_LINE.match(line)
            if r:
                relationships.append(
                    (r.group(1), r.group(2), r.group(3), r.group(4), r.group(5))
                )
                continue
        else:
            if BLOCK_CLOSE.match(line):
                inside = None
                continue
            assert not REL_LINE.match(line), (
                "relationship line inside block " + inside + ": " + line
            )

    assert inside is None, "unterminated block in:\n" + captured.out

    # one block per entity
    assert sorted(blocks) == ["customer", "order_item", "orders"]

    # one relationship line per foreign key, parent on the left, child on the right
    assert len(relationships) == 2, relationships
    pairs = sorted((rel[0], rel[3]) for rel in relationships)
    assert pairs == [("customer", "orders"), ("orders", "order_item")]
    for rel in relationships:
        assert rel[2] == "o{", rel  # many_to_one
        assert rel[4] != "", rel