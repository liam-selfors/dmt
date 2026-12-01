# hotdocs-criterion: sha256:cb6ef66492bf27647e47d7b4bddedb932ee42a93bdd808f8f2419ec263d18d75
import os

import pytest

import docs_task


DMT_PROJECT = "name: shop\nconfig-version: 1\n"

PROFILES = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: dev.duckdb\n"
    "      schema: main\n"
)

MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "      - name: email\n"
    "        type: string\n"
    "    primary_key: [customer_id]\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "    primary_key: [order_id]\n"
    "    foreign_keys:\n"
    "      - name: fk_orders_customer\n"
    "        columns: [customer_id]\n"
    "        references: \"ref('customer')\"\n"
)


def _write_project(root):
    project = root / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(DMT_PROJECT)
    (project / "profiles.yml").write_text(PROFILES)
    (project / "models" / "shop.yml").write_text(MODEL)
    return str(project)


def _parse_mermaid(text):
    """Return (blocks, relationship_lines): blocks maps entity name to list of column names."""
    blocks = {}
    rels = []
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line == "erDiagram":
            continue
        if current is None and line.endswith("{"):
            current = line[:-1].strip()
            blocks[current] = []
            continue
        if current is not None:
            if line == "}":
                current = None
                continue
            tokens = line.split()
            assert len(tokens) >= 2, "unexpected column line: " + repr(raw)
            blocks[current].append(tokens[1])
            continue
        rels.append(line)
    return blocks, rels


def _run(capsys, argv):
    capsys.readouterr()
    rc = docs_task.main(argv)
    out = capsys.readouterr().out
    assert rc == 0, "exit code " + repr(rc) + " for " + repr(argv) + "; output: " + repr(out)
    return out


def test_ac_doct_005_column_modes(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _write_project(tmp_path)
    monkeypatch.chdir(project_dir)

    base = ["erd", "export", "--project-dir", project_dir, "--format", "mermaid"]

    out_all = _run(capsys, list(base))
    out_keys = _run(capsys, base + ["--column-mode", "keys"])
    out_none = _run(capsys, base + ["--column-mode", "none"])

    # First output: all columns.
    blocks, rels = _parse_mermaid(out_all)
    assert "customer" in blocks and "orders" in blocks, out_all
    all_cols = blocks["customer"] + blocks["orders"]
    assert "customer_id" in blocks["customer"], out_all
    assert "email" in blocks["customer"], out_all
    assert "order_id" in blocks["orders"], out_all
    assert "customer_id" in all_cols and "email" in all_cols and "order_id" in all_cols

    # Second output: keys only.
    blocks, rels = _parse_mermaid(out_keys)
    assert "customer" in blocks and "orders" in blocks, out_keys
    key_cols = blocks["customer"] + blocks["orders"]
    assert "customer_id" in key_cols, out_keys
    assert "order_id" in key_cols, out_keys
    assert "email" not in key_cols, out_keys
    for line in out_keys.splitlines():
        tokens = line.split()
        assert not (len(tokens) >= 2 and tokens[1] == "email"), out_keys

    # Third output: no columns, blocks and relationship kept.
    blocks, rels = _parse_mermaid(out_none)
    assert "customer" in blocks and "orders" in blocks, out_none
    assert blocks["customer"] == [], out_none
    assert blocks["orders"] == [], out_none
    assert any(
        '"fk_orders_customer"' in r and "--" in r and "customer" in r and "orders" in r
        for r in rels
    ), out_none