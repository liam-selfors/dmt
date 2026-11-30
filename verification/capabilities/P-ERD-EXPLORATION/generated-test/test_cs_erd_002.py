# hotdocs-criterion: sha256:7cefcb35e3b3d60adf85db4def598927b2933757b8d364329d74b3b230bd2503
import re
from pathlib import Path

import docs_task


def _write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n",
        encoding="utf-8",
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
    (project_dir / "models" / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: \"ref('customer')\"\n"
        "  - name: order_line\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        references: \"ref('orders')\"\n",
        encoding="utf-8",
    )
    return project_dir


def test_cs_erd_002_mermaid_export_blocks_and_relationships(tmp_path, capfd):
    project_dir = _write_project(tmp_path / "project")
    capfd.readouterr()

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
    captured = capfd.readouterr()
    assert code == 0, captured.out + captured.err

    lines = captured.out.splitlines()
    non_empty = [line for line in lines if line.strip()]
    assert "erDiagram" in [line.strip() for line in non_empty], captured.out

    block_re = re.compile(r"^  (\S+) \{$")
    blocks = [m.group(1) for m in (block_re.match(line) for line in lines) if m]
    assert sorted(blocks) == ["customer", "order_line", "orders"], captured.out

    closes = [line for line in lines if line == "  }"]
    assert len(closes) == 3, captured.out

    rel_re = re.compile(r'^  (\S+) (\S+)--(\S+) (\S+) : "([^"]*)"$')
    rels = [m for m in (rel_re.match(line) for line in lines) if m]
    assert len(rels) == 2, captured.out
    pairs = sorted((m.group(1), m.group(4)) for m in rels)
    assert pairs == [("customer", "orders"), ("orders", "order_line")], captured.out
    for m in rels:
        assert m.group(2) == "||", captured.out
        assert m.group(3) in ("o{", "|{", "o|", "||"), captured.out
        assert m.group(5) != "", captured.out