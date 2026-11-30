# hotdocs-criterion: sha256:45e8312d9f25377d5d5361dcebf984bf9a4b2b1942ab9ae6fe8027c329c1a68e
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
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir / "dev.duckdb")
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
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    description: \"A customer\"\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string(320)\n"
        + "        nullable: false\n"
        + "        unique: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "        references: \"ref('customer')\"\n"
        + "      - name: ordered_on\n"
        + "        type: date\n"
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
    return project_dir


BLOCK_OPEN = re.compile(r"^  (\S+) \{$")
REL_LINE = re.compile(r'^  (\S+) \|\|--(o\{|\|\{|o\||\|\|) (\S+) : "([^"]*)"$')


def test_cs_erd_002_mermaid_export(tmp_path, capfd):
    project = write_project(tmp_path / "shop")
    d = str(project)

    rc = docs_task.main(
        ["erd", "export", "--format", "mermaid", "--project-dir", d, "--profiles-dir", d]
    )
    out, err = capfd.readouterr()
    assert rc == 0, out + err

    lines = out.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == "erDiagram"]
    assert starts, "no erDiagram header in output:\n" + out
    body = lines[starts[0] + 1:]

    blocks = []
    rels = []
    i = 0
    while i < len(body):
        line = body[i]
        m = BLOCK_OPEN.match(line)
        if m:
            name = m.group(1)
            j = i + 1
            while j < len(body) and body[j] != "  }":
                assert body[j].startswith("    "), (
                    "unexpected line inside block " + repr(name) + ": " + repr(body[j])
                )
                j += 1
            assert j < len(body), "block " + repr(name) + " is not closed"
            blocks.append(name)
            i = j + 1
            continue
        r = REL_LINE.match(line)
        if r:
            rels.append((r.group(1), r.group(3), r.group(4)))
        i += 1

    assert sorted(blocks) == ["customer", "order_items", "orders"], out
    assert len(rels) == 2, out
    pairs = sorted((target, source) for target, source, _ in rels)
    assert pairs == [("customer", "orders"), ("orders", "order_items")], out
    for _, _, fk_name in rels:
        assert fk_name != ""