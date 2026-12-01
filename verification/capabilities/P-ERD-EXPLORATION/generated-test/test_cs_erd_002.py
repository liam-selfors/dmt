# hotdocs-criterion: sha256:e46143ed8b33efa1bc7c0935971f98a1ca968500c0c42b6149c975ff9ec2bdda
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


MODEL_YML = (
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
    "      - name: total\n"
    "        type: \"decimal(12,2)\"\n"
    "  - name: payment\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('orders')\"\n"
)


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir / "dev.duckdb")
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
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML, encoding="utf-8")


def test_cs_erd_002_mermaid_export(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)

    capsys.readouterr()
    rc = docs_task.main(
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
    assert rc == 0, captured.out + captured.err

    out = captured.out
    lines = [line for line in out.splitlines() if line.strip() != ""]
    assert lines, "no output"
    assert lines[0].strip() == "erDiagram", out

    block_re = re.compile(r"^  (\S+) \{$")
    blocks = [m.group(1) for m in (block_re.match(l) for l in lines) if m]
    assert sorted(blocks) == ["customer", "orders", "payment"], out

    closes = [l for l in lines if l == "  }"]
    assert len(closes) == 3, out

    rel_re = re.compile(
        r'^  (\S+) \|\|--(o\{|\|\{|o\||\|\|) (\S+) : "[^"]*"$'
    )
    rels = [m for m in (rel_re.match(l) for l in lines) if m]
    assert len(rels) == 2, out
    pairs = sorted((m.group(1), m.group(3)) for m in rels)
    assert pairs == [("customer", "orders"), ("orders", "payment")], out