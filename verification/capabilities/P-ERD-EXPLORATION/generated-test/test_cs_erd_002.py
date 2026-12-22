# hotdocs-criterion: sha256:f5e3e6a188f256c9c67f8edbef9263318c4792110ac283b9d1856110064cdfb2
"""CS-ERD-002: "dmt erd export --format mermaid" prints an erDiagram with one
block per entity and one relationship line per foreign key."""

import re

import docs_task


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + str(project_dir / "dev.duckdb") + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "      - {name: email, type: string(320)}\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "      - {name: customer_id, type: bigint, nullable: false, references: \"ref('customer')\"}\n"
        "      - {name: total, type: \"decimal(12,2)\"}\n"
        "  - name: order_item\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "      - {name: order_id, type: bigint, nullable: false, references: \"ref('orders')\"}\n"
        "      - {name: quantity, type: integer}\n",
        encoding="utf-8",
    )


BLOCK_START = re.compile(r"^  ([A-Za-z0-9_]+) \{$")
RELATIONSHIP = re.compile(
    r'^  ([A-Za-z0-9_]+) (\|\||\|o)--(o\{|o\|) ([A-Za-z0-9_]+) : "[^"]*"$'
)


def test_cs_erd_002_mermaid_export(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)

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
    stripped = [line.strip() for line in lines]
    assert "erDiagram" in stripped, output
    start = stripped.index("erDiagram")
    body = lines[start + 1:]

    blocks = []
    relationships = []
    in_block = None
    for line in body:
        if in_block is not None:
            if line.rstrip() == "  }":
                in_block = None
            continue
        m = BLOCK_START.match(line.rstrip())
        if m:
            blocks.append(m.group(1))
            in_block = m.group(1)
            continue
        r = RELATIONSHIP.match(line.rstrip())
        if r:
            relationships.append((r.group(1), r.group(4)))

    assert in_block is None, output
    assert sorted(blocks) == ["customer", "order_item", "orders"], output
    assert len(blocks) == 3, output

    assert len(relationships) == 2, output
    assert sorted(relationships) == [
        ("customer", "orders"),
        ("orders", "order_item"),
    ], output