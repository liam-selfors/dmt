# hotdocs-criterion: sha256:9303ee4ebc00f7c14f55e4f533726924b67bc98456541ff374d4aed38499c995
"""CS-REV-002: DDL import writes model files declaring customer and orders,
with orders holding a foreign key on customer_id to ref('customer')."""

import re
from pathlib import Path

import interop_task


DDL = (
    "CREATE TABLE customer (\n"
    "    id BIGINT PRIMARY KEY,\n"
    "    email VARCHAR(320)\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    id BIGINT PRIMARY KEY,\n"
    "    customer_id BIGINT NOT NULL,\n"
    "    amount NUMERIC(12,2),\n"
    "    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id)\n"
    "        REFERENCES customer (id)\n"
    ");\n"
)

REF_CUSTOMER = re.compile(r"ref\(\s*\\?['\"]{1,2}customer\\?['\"]{1,2}\s*\)")
NESTED_NAME_ITEM = re.compile(r"^\s*-\s+name\s*:")


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")


def _declares_name(text, name):
    pattern = re.compile(
        r"^\s*(?:-\s+)?name\s*:\s*['\"]?" + re.escape(name) + r"['\"]?\s*$",
        re.MULTILINE,
    )
    return pattern.search(text) is not None


def _indent(line):
    return len(line) - len(line.lstrip())


def _segments(text):
    """Each YAML list item with all lines indented deeper than its dash."""
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)-(\s|$)", line)
        if not m:
            continue
        ind = len(m.group(1))
        seg = [line]
        for nxt in lines[i + 1:]:
            if not nxt.strip():
                continue
            if _indent(nxt) > ind:
                seg.append(nxt)
            else:
                break
        out.append(seg)
    return out


def _columns_include_customer_id(seg):
    for idx, line in enumerate(seg):
        stripped = line.strip()
        if stripped.startswith("- "):
            stripped = stripped[2:].strip()
        m = re.match(r"^columns\s*:\s*(.*)$", stripped)
        if not m:
            continue
        rest = m.group(1).strip()
        if rest.startswith("["):
            if re.search(r"[\[,\s'\"]customer_id['\",\s\]]", rest):
                return True
            continue
        if rest:
            continue
        key_indent = _indent(line)
        if line.strip().startswith("- "):
            key_indent += 2
        for nxt in seg[idx + 1:]:
            nm = re.match(r"^(\s*)-\s+(.*)$", nxt)
            if nm and len(nm.group(1)) >= key_indent:
                value = nm.group(2).strip().strip("'\"")
                if value == "customer_id":
                    return True
                continue
            break
    return False


def _has_fk_on_customer_id(text):
    for seg in _segments(text):
        # Skip items that themselves hold named sub-items (entities).
        if any(NESTED_NAME_ITEM.match(l) for l in seg[1:]):
            continue
        body = "\n".join(seg)
        has_ref = any(
            re.search(r"references\s*:", l) and REF_CUSTOMER.search(l) for l in seg
        )
        if not has_ref:
            continue
        if _declares_name(body, "customer_id"):
            return True
        if _columns_include_customer_id(seg):
            return True
    return False


def test_cs_rev_002_import_ddl_declares_entities_and_foreign_key(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)
    ddl_file = tmp_path / "shop.sql"
    ddl_file.write_text(DDL, encoding="utf-8")

    code = interop_task.main(
        [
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
    )
    captured = capsys.readouterr()
    assert code == 0, "import ddl failed: " + captured.out + captured.err

    out_dir = project_dir / "models" / "imported"
    assert out_dir.is_dir(), "no output directory written"
    files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert files, "no model files written"

    texts = {p: p.read_text(encoding="utf-8") for p in files}
    all_text = "\n".join(texts.values())
    assert re.search(r"^entities\s*:", all_text, re.MULTILINE), all_text

    customer_files = [p for p, t in texts.items() if _declares_name(t, "customer")]
    orders_files = [p for p, t in texts.items() if _declares_name(t, "orders")]
    assert customer_files, "no model file declares entity customer:\n" + all_text
    assert orders_files, "no model file declares entity orders:\n" + all_text

    assert any(_has_fk_on_customer_id(texts[p]) for p in orders_files), (
        "orders does not declare a foreign key on customer_id to "
        "ref('customer'):\n" + "\n".join(texts[p] for p in orders_files)
    )