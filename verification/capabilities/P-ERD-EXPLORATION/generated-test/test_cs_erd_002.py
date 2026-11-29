# hotdocs-criterion: sha256:e829a49905f4ffad4d4ff3a6c1f6a3174cfa73331f3ab4a0b7ce3f3bef462e38
import re

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    db_path = str(project / "dev.duckdb")
    _write(
        project / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        project / "models" / "shop.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    description: \"A customer\"\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
        "        nullable: false\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('customer')\"\n"
        "      - name: total\n"
        "        type: \"decimal(12,2)\"\n"
        "  - name: order_item\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('orders')\"\n"
        "      - name: quantity\n"
        "        type: integer\n",
    )
    return project


BLOCK_RE = re.compile(r"^\s+([A-Za-z0-9_.]+) \{\s*$")
REL_RE = re.compile(
    r"^\s+([A-Za-z0-9_.]+) \|\|--(o\{|\|\{|o\||\|\|) ([A-Za-z0-9_.]+) : \"[^\"]*\"\s*$"
)


def test_cs_erd_002_mermaid_export_has_block_per_entity_and_line_per_fk(tmp_path, capfd):
    project = _make_project(tmp_path)
    argv = [
        "erd",
        "export",
        "--format",
        "mermaid",
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
    ]
    code = docs_task.main(argv)
    captured = capfd.readouterr()
    output = captured.out + "\n" + captured.err
    assert code == 0, output

    lines = output.splitlines()
    stripped = [line.strip() for line in lines]
    assert "erDiagram" in stripped, output
    start = stripped.index("erDiagram")
    diagram = lines[start + 1:]

    blocks = [m.group(1) for m in (BLOCK_RE.match(line) for line in diagram) if m]
    assert sorted(blocks) == ["customer", "order_item", "orders"], output

    closing = [line for line in diagram if line.strip() == "}"]
    assert len(closing) == 3, output

    rels = [
        (m.group(1), m.group(3))
        for m in (REL_RE.match(line) for line in diagram)
        if m
    ]
    assert len(rels) == 2, output
    assert sorted(rels) == [("customer", "orders"), ("orders", "order_item")], output