# hotdocs-criterion: sha256:c9ded6c464e3868d5b0f7454d817122e59a5de0f3614595d68cf68d20f1d2788
"""CS-REV-002: `dmt import ddl --dialect postgres <file> --out models/imported`
writes model files declaring customer and orders, with orders carrying a
foreign key on customer_id that references ref('customer')."""

import json
import re
from pathlib import Path

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


DDL = (
    "CREATE TABLE customer (\n"
    "    customer_id bigint NOT NULL,\n"
    "    email varchar(320) NOT NULL,\n"
    "    CONSTRAINT customer_pkey PRIMARY KEY (customer_id)\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    order_id bigint NOT NULL,\n"
    "    customer_id bigint NOT NULL,\n"
    "    amount numeric(12,2),\n"
    "    CONSTRAINT orders_pkey PRIMARY KEY (order_id),\n"
    "    CONSTRAINT orders_customer_id_fkey FOREIGN KEY (customer_id)\n"
    "        REFERENCES customer (customer_id)\n"
    ");\n"
)

REF_CUSTOMER = re.compile(r"""ref\(\s*['"]customer['"]\s*\)""")
CUSTOMER_ID = re.compile(r"\bcustomer_id\b")


def _make_project(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (root / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(str(root / "dev.duckdb")) + "\n"
        "      schema: main\n"
    )
    (root / "models").mkdir(exist_ok=True)
    return root


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _is_blank(line):
    s = line.strip()
    return s == "" or s.startswith("#")


def _is_dash(line):
    s = line.lstrip(" ")
    return s == "-" or s.startswith("- ")


def _item_block(lines, idx):
    """Return (start, text) of the YAML list item enclosing line idx."""
    line = lines[idx]
    if _is_dash(line):
        start = idx
        dash = _indent(line)
    else:
        limit = _indent(line)
        start = None
        dash = 0
        j = idx - 1
        while j >= 0:
            lj = lines[j]
            if not _is_blank(lj):
                ind = _indent(lj)
                if _is_dash(lj) and ind < limit:
                    start = j
                    dash = ind
                    break
                if not _is_dash(lj) and ind < limit:
                    limit = ind
            j -= 1
        if start is None:
            return 0, "\n".join(lines)
    end = start + 1
    while end < len(lines) and (_is_blank(lines[end]) or _indent(lines[end]) > dash):
        end += 1
    return start, "\n".join(lines[start:end])


def _entity_block(text, name):
    lines = text.splitlines()
    pat = re.compile(r"""^\s*(-\s+)?name:\s*['"]?""" + re.escape(name) + r"""['"]?\s*$""")
    for i, line in enumerate(lines):
        if pat.match(line):
            _, block = _item_block(lines, i)
            if "columns" in block:
                return block
    return None


def _has_fk_on_customer_id(block):
    lines = block.splitlines()
    for i, line in enumerate(lines):
        if not REF_CUSTOMER.search(line):
            continue
        if CUSTOMER_ID.search(line):
            return True
        start, sub = _item_block(lines, i)
        if start == 0:
            # Enclosing item is the entity itself; only the line counts.
            continue
        if CUSTOMER_ID.search(sub):
            return True
    return False


def test_cs_rev_002_import_ddl_declares_entities_and_fk(tmp_path, capsys):
    project = _make_project(tmp_path / "project")
    ddl_file = tmp_path / "schema.sql"
    ddl_file.write_text(DDL)

    code = interop_task.main([
        "import", "ddl",
        "--dialect", "postgres",
        str(ddl_file),
        "--out", "models/imported",
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ])
    out = capsys.readouterr()
    assert code == 0, "exit " + repr(code) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    out_dir = project / "models" / "imported"
    assert out_dir.is_dir(), "no output directory written"
    files = sorted(list(out_dir.rglob("*.yml")) + list(out_dir.rglob("*.yaml")))
    assert files, "no model files written under models/imported"

    customer_block = None
    orders_block = None
    for f in files:
        text = f.read_text()
        if customer_block is None:
            customer_block = _entity_block(text, "customer")
        if orders_block is None:
            orders_block = _entity_block(text, "orders")

    all_text = "\n".join(f.read_text() for f in files)
    assert customer_block is not None, "entity customer not declared:\n" + all_text
    assert orders_block is not None, "entity orders not declared:\n" + all_text

    assert _has_fk_on_customer_id(orders_block), (
        "orders declares no foreign key on customer_id referencing ref('customer'):\n"
        + orders_block
    )