# hotdocs-criterion: sha256:ddc97290192a1a1b9b8cae4835869acffdd9dfce12a84bcd264cd3a3861f1768
"""CS-REV-002: DDL import declares both entities and the orders -> customer foreign key.

Covers: P-REVERSE-ENGINEER
"""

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
    "    customer_id bigint PRIMARY KEY,\n"
    "    name text NOT NULL\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    order_id bigint PRIMARY KEY,\n"
    "    customer_id bigint NOT NULL,\n"
    "    amount numeric(12,2),\n"
    "    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id)\n"
    "        REFERENCES customer (customer_id)\n"
    ");\n"
)

REF_CUSTOMER = re.compile(
    r"ref\(\s*(?:''|'|\\\"|\")customer(?:''|'|\\\"|\")\s*\)"
)
CUSTOMER_ID = re.compile(r"(?<![A-Za-z0-9_])customer_id(?![A-Za-z0-9_])")


def entity_name_re(name):
    return re.compile(
        r"(?:^|[{,\s-])name:\s*['\"]?" + re.escape(name) + r"['\"]?\s*(?:$|[,}])",
        re.MULTILINE,
    )


def write_project(project):
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    (project / "models").mkdir(exist_ok=True)


def indent_of(line):
    return len(line) - len(line.lstrip(" "))


def content_indent(line):
    """Indent of the first key on a line, past any leading '- ' markers."""
    ind = indent_of(line)
    rest = line[ind:]
    while rest.startswith("- ") or rest == "-":
        rest = rest[2:]
        stripped = rest.lstrip(" ")
        ind += 2 + (len(rest) - len(stripped))
        rest = stripped
    return ind


def enclosing_item(lines, i):
    """Text of the YAML list item enclosing the key on line i."""
    line = lines[i]
    if line.lstrip(" ").startswith("{") or line.lstrip(" ").startswith("- {"):
        return line
    key_ind = content_indent(line)
    start = None
    for j in range(i, -1, -1):
        cand = lines[j]
        if not cand.strip():
            continue
        if cand.lstrip(" ").startswith("-") and content_indent(cand) == key_ind:
            start = j
            break
        if content_indent(cand) < key_ind and not cand.lstrip(" ").startswith("-"):
            break
        if indent_of(cand) < key_ind - 2:
            break
    if start is None:
        return line
    dash_ind = indent_of(lines[start])
    end = start + 1
    while end < len(lines):
        cand = lines[end]
        if not cand.strip():
            end += 1
            continue
        ind = indent_of(cand)
        if ind < key_ind:
            break
        end += 1
    del dash_ind
    return "\n".join(lines[start:end])


def orders_fk_declared(text):
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if "references" not in line or not REF_CUSTOMER.search(line):
            continue
        item = enclosing_item(lines, i)
        if CUSTOMER_ID.search(item):
            return True
    return False


def test_cs_rev_002_ddl_import_declares_entities_and_foreign_key(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    write_project(project)
    ddl_file = tmp_path / "shop.sql"
    ddl_file.write_text(DDL, encoding="utf-8")

    rc = interop_task.main(
        [
            "import",
            "ddl",
            "--dialect",
            "postgres",
            str(ddl_file),
            "--out",
            "models/imported",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    assert rc == 0

    out_dir = project / "models" / "imported"
    assert out_dir.is_dir()
    files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert files, "no model files written"
    texts = {str(p): p.read_text(encoding="utf-8") for p in files}
    combined = "\n".join(texts.values())

    assert re.search(r"^entities:", combined, re.MULTILINE) or "entities:" in combined
    assert entity_name_re("customer").search(combined), combined
    assert entity_name_re("orders").search(combined), combined

    orders_texts = [t for t in texts.values() if entity_name_re("orders").search(t)]
    assert orders_texts
    assert any(orders_fk_declared(t) for t in orders_texts), (
        "orders does not declare a foreign key on customer_id referencing "
        "ref('customer'):\n" + "\n---\n".join(orders_texts)
    )