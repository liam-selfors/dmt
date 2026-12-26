# hotdocs-criterion: sha256:8cf93c9ceb422e6e55d0108665c4abc7714921caca6a9a99dd2c590e52c9a7eb
import re
from pathlib import Path

import dbt_exporter
import dbt_importer
import deploy_task
import docs_task
import interop_task
import project_config


def _write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "        nullable: false\n"
        + "      - name: email\n"
        + "        type: string(320)\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "        nullable: false\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('customer')\"\n"
    )


def _indent(line):
    return len(line) - len(line.lstrip(" "))


_NAME_RE = re.compile(r"^(\s*)-\s+name:\s*['\"]?([^'\"\s]+)['\"]?\s*$")


def _item_blocks(lines, name):
    """Return the text blocks of every list item '- name: <name>'."""
    blocks = []
    for i, line in enumerate(lines):
        m = _NAME_RE.match(line)
        if not m or m.group(2) != name:
            continue
        ind = len(m.group(1))
        block = [line]
        for nxt in lines[i + 1:]:
            if nxt.strip() == "":
                block.append(nxt)
                continue
            if _indent(nxt) <= ind:
                break
            block.append(nxt)
        blocks.append(block)
    return blocks


def _table_block(lines, table):
    for block in _item_blocks(lines, table):
        if any(re.match(r"^\s*columns:", l) for l in block[1:]):
            return block
    return None


def _column_block(table_block, column):
    blocks = _item_blocks(table_block, column)
    return "\n".join(blocks[0]) if blocks else None


def test_cs_dbt_001_export_sources_with_key_tests(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)
    out_dir = tmp_path / "dbt_out"

    code = interop_task.main(
        [
            "dbt",
            "export",
            "--out",
            str(out_dir),
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    assert code == 0

    candidates = []
    for base in (out_dir, project_dir / str(out_dir)):
        if base.is_dir():
            candidates.extend(sorted((base / "sources").glob("*.yml")))
    assert candidates, "no sources YAML written under " + str(out_dir)

    found = False
    for path in candidates:
        text = path.read_text().replace("''", "'")
        lines = text.splitlines()
        orders = _table_block(lines, "orders")
        customer = _table_block(lines, "customer")
        if orders is None or customer is None:
            continue
        found = True

        orders_col = _column_block(orders, "customer_id")
        assert orders_col is not None, text
        assert "relationships" in orders_col, orders_col
        assert re.search(
            r"source\(\s*['\"]main['\"]\s*,\s*['\"]customer['\"]\s*\)", orders_col
        ), orders_col
        assert re.search(r"field:\s*['\"]?customer_id['\"]?", orders_col), orders_col

        customer_col = _column_block(customer, "customer_id")
        assert customer_col is not None, text
        assert re.search(r"\bunique\b(?!_)", customer_col), customer_col
        assert re.search(r"\bnot_null\b", customer_col), customer_col

    assert found, "no sources YAML holds both orders and customer tables"