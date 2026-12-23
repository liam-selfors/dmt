# hotdocs-criterion: sha256:9b84cc6ebc698fbd3e39d6fb2fdfcd56477c097bca143b55c1cac5e0d807f1d5
"""CS-REV-002: dmt import ddl writes model files declaring customer and orders,
with orders declaring a foreign key on customer_id to ref('customer')."""

import re
from pathlib import Path

import interop_task


DDL_TEXT = (
    "CREATE TABLE customer (\n"
    "    id BIGINT PRIMARY KEY,\n"
    "    name VARCHAR(100) NOT NULL\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    id BIGINT PRIMARY KEY,\n"
    "    customer_id BIGINT NOT NULL,\n"
    "    amount NUMERIC(12,2),\n"
    "    CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id) REFERENCES customer (id)\n"
    ");\n"
)

REF_CUSTOMER = re.compile(
    r"ref\(\s*\\?(?:''|\"|')customer\\?(?:''|\"|')\s*\)"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir: Path) -> None:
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


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _key_indent(line: str) -> int:
    """Indentation of the first key on a line, skipping a leading '- '."""
    stripped = line.lstrip(" ")
    ind = _indent(line)
    while stripped.startswith("- "):
        stripped = stripped[2:]
        ind += 2
        while stripped.startswith(" "):
            stripped = stripped[1:]
            ind += 1
    return ind


def _column_item_blocks(text: str, column: str):
    lines = text.splitlines()
    name_re = re.compile(
        r"\bname:\s*['\"]?" + re.escape(column) + r"['\"]?(?=\s*(?:,|\}|$))"
    )
    blocks = []
    for i, line in enumerate(lines):
        if not name_re.search(line):
            continue
        # Flow-style single-line item: the line itself is the item.
        if "{" in line:
            blocks.append(line)
            continue
        kind = _key_indent(line) if line.lstrip().startswith("-") else _indent(line)
        chunk = [line]
        # Backwards: earlier keys of the same item.
        if not line.lstrip().startswith("-"):
            j = i - 1
            while j >= 0:
                prev = lines[j]
                if not prev.strip():
                    j -= 1
                    continue
                if prev.lstrip().startswith("-") and _key_indent(prev) == kind:
                    chunk.insert(0, prev)
                    break
                if _indent(prev) < kind:
                    break
                chunk.insert(0, prev)
                j -= 1
        # Forwards: later keys of the same item.
        k = i + 1
        while k < len(lines):
            nxt = lines[k]
            if nxt.strip() and _indent(nxt) < kind:
                break
            chunk.append(nxt)
            k += 1
        blocks.append("\n".join(chunk))
    return blocks


def _foreign_key_blocks(text: str):
    lines = text.splitlines()
    blocks = []
    for i, line in enumerate(lines):
        if not re.search(r"\bforeign_keys\s*:", line):
            continue
        base = _indent(line)
        if line.lstrip().startswith("-"):
            base = _key_indent(line)
        chunk = [line[line.index("foreign_keys"):]]
        k = i + 1
        while k < len(lines):
            nxt = lines[k]
            if nxt.strip():
                if _indent(nxt) < base:
                    break
                if _indent(nxt) == base and not nxt.lstrip().startswith("-"):
                    break
            chunk.append(nxt)
            k += 1
        blocks.append("\n".join(chunk))
    return blocks


def _declares_entity(text: str, name: str) -> bool:
    return re.search(
        r"\bname:\s*['\"]?" + re.escape(name) + r"['\"]?(?=\s*(?:,|\}|$))",
        text,
        re.MULTILINE,
    ) is not None


def test_cs_rev_002_import_ddl_declares_entities_and_foreign_key(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)

    ddl_file = project_dir / "schema.sql"
    ddl_file.write_text(DDL_TEXT, encoding="utf-8")

    argv = [
        "import",
        "ddl",
        "--dialect",
        "postgres",
        str(ddl_file),
        "--out",
        "models/imported",
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = interop_task.main(argv)
    captured = capsys.readouterr()
    assert code == 0, (
        "import ddl exited " + repr(code)
        + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    out_dir = project_dir / "models" / "imported"
    assert out_dir.is_dir(), "no output directory " + str(out_dir)
    files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert files, "import wrote no model files under " + str(out_dir)

    texts = {p: p.read_text(encoding="utf-8") for p in files}
    for p, t in texts.items():
        assert re.search(r"^version:\s*1\s*$", t, re.MULTILINE), (
            "model file lacks version: 1: " + str(p) + "\n" + t
        )
        assert re.search(r"^entities\s*:", t, re.MULTILINE), (
            "model file lacks entities: " + str(p) + "\n" + t
        )

    all_text = "\n".join(texts.values())
    assert _declares_entity(all_text, "customer"), (
        "no model file declares entity customer:\n" + all_text
    )
    assert _declares_entity(all_text, "orders"), (
        "no model file declares entity orders:\n" + all_text
    )

    orders_texts = [
        t for p, t in texts.items()
        if p.stem == "orders" or _declares_entity(t, "orders")
    ]
    assert orders_texts, "no model file for orders:\n" + all_text

    found = False
    for t in orders_texts:
        # Inline form: references on the customer_id column.
        for block in _column_item_blocks(t, "customer_id"):
            if re.search(r"\breferences\s*:", block) and REF_CUSTOMER.search(block):
                found = True
        # Entity-level form: an entry of foreign_keys.
        for block in _foreign_key_blocks(t):
            if (
                re.search(r"\bcustomer_id\b", block)
                and re.search(r"\breferences\s*:", block)
                and REF_CUSTOMER.search(block)
            ):
                found = True
    assert found, (
        "orders declares no foreign key on customer_id referencing "
        "ref('customer'):\n" + "\n---\n".join(orders_texts)
    )