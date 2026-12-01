# hotdocs-criterion: sha256:9f16b6c19931d74ccbb268ca5287e1d9da97edfd20200139eff28a7080632608
"""CS-DBT-001: dmt dbt export writes sources YAML with key-derived tests.

Given a compiled project where orders references customer
When "dmt dbt export --out <dir>" runs
Then <dir> holds a sources YAML whose orders.customer_id column has a
  relationships test to customer.customer_id and whose customer.customer_id
  column has unique and not_null tests
"""

import json
from pathlib import Path

import dbt_exporter
import dbt_importer
import deploy_task
import docs_task
import interop_task
import project_config


# ---------------------------------------------------------------------------
# A small YAML-subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars), so the test never imports a YAML package.
# ---------------------------------------------------------------------------

def _lines(text):
    out = []
    for raw in text.splitlines():
        s = raw.rstrip()
        stripped = s.lstrip(" ")
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        out.append([len(s) - len(stripped), stripped])
    return out


def _is_seq(text):
    return text == "-" or text.startswith("- ")


def _ws(text, j):
    while j < len(text) and text[j] in " \t":
        j += 1
    return j


def _quoted(text, pos):
    q = text[pos]
    out = []
    j = pos + 1
    escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}
    while j < len(text):
        c = text[j]
        if q == "'" and c == "'":
            if j + 1 < len(text) and text[j + 1] == "'":
                out.append("'")
                j += 2
                continue
            return "".join(out), j + 1
        if q == '"' and c == "\\" and j + 1 < len(text):
            nxt = text[j + 1]
            out.append(escapes.get(nxt, nxt))
            j += 2
            continue
        if q == '"' and c == '"':
            return "".join(out), j + 1
        out.append(c)
        j += 1
    return "".join(out), j


def _plain(s):
    s = s.strip()
    if s in ("", "null", "Null", "NULL", "~"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    try:
        return int(s)
    except ValueError:
        return s


def _flow_scalar(text, j, key=False):
    j = _ws(text, j)
    if text[j] in "\"'":
        return _quoted(text, j)
    start = j
    while j < len(text) and text[j] not in ",]}":
        if key and text[j] == ":" and (j + 1 == len(text) or text[j + 1] in " ,]}"):
            break
        j += 1
    return _plain(text[start:j]), j


def _flow(text, j):
    j = _ws(text, j)
    c = text[j]
    if c == "[":
        items = []
        j += 1
        while True:
            j = _ws(text, j)
            if text[j] == "]":
                return items, j + 1
            v, j = _flow(text, j)
            items.append(v)
            j = _ws(text, j)
            if text[j] == ",":
                j += 1
    if c == "{":
        d = {}
        j += 1
        while True:
            j = _ws(text, j)
            if text[j] == "}":
                return d, j + 1
            k, j = _flow_scalar(text, j, key=True)
            j = _ws(text, j)
            if j < len(text) and text[j] == ":":
                v, j = _flow(text, j + 1)
            else:
                v = None
            d[k] = v
            j = _ws(text, j)
            if text[j] == ",":
                j += 1
    return _flow_scalar(text, j)


def _scalar(text):
    text = text.strip()
    if not text:
        return None
    if text[0] in "[{":
        v, _ = _flow(text, 0)
        return v
    if text[0] in "\"'":
        v, _ = _quoted(text, 0)
        return v
    return _plain(text)


def _split_key(text):
    if text[0] in "[{":
        return None
    if text[0] in "\"'":
        val, end = _quoted(text, 0)
        rest = text[end:].lstrip(" ")
        if rest.startswith(":") and (len(rest) == 1 or rest[1] == " "):
            return val, rest[1:].strip()
        return None
    j = 0
    while True:
        j = text.find(":", j)
        if j < 0:
            return None
        if j + 1 == len(text) or text[j + 1] == " ":
            return text[:j].rstrip(), text[j + 1:].strip()
        j += 1


def _parse_node(lines, i, indent):
    text = lines[i][1]
    if _is_seq(text):
        return _parse_seq(lines, i, indent)
    if _split_key(text) is None:
        parts = [text]
        i += 1
        while i < len(lines) and lines[i][0] > indent:
            parts.append(lines[i][1])
            i += 1
        return _scalar(" ".join(parts)), i
    return _parse_map(lines, i, indent)


def _parse_seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq(lines[i][1]):
        text = lines[i][1]
        rest = text[1:].lstrip(" ")
        if not rest:
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                v, i = _parse_node(lines, i + 1, lines[i + 1][0])
            else:
                v, i = None, i + 1
        else:
            lines[i] = [indent + (len(text) - len(rest)), rest]
            v, i = _parse_node(lines, i, lines[i][0])
        items.append(v)
    return items, i


def _parse_map(lines, i, indent):
    result = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq(lines[i][1]):
        kv = _split_key(lines[i][1])
        if kv is None:
            break
        key, val = kv
        i += 1
        if val == "":
            if i < len(lines) and (
                lines[i][0] > indent
                or (lines[i][0] == indent and _is_seq(lines[i][1]))
            ):
                value, i = _parse_node(lines, i, lines[i][0])
            else:
                value = None
        elif val[0] in "|>":
            parts = []
            while i < len(lines) and lines[i][0] > indent:
                parts.append(lines[i][1])
                i += 1
            value = "\n".join(parts)
        else:
            parts = [val]
            while i < len(lines) and lines[i][0] > indent:
                parts.append(lines[i][1])
                i += 1
            value = _scalar(" ".join(parts))
        result[key] = value
    return result, i


def parse_yaml(text):
    lines = _lines(text)
    if not lines:
        return None
    value, _ = _parse_node(lines, 0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# Test project
# ---------------------------------------------------------------------------

def _write_project(project):
    project.mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str((project / "dev.duckdb").resolve())
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('customer')\"\n"
    )


def _column(table, name):
    for c in table.get("columns") or []:
        if isinstance(c, dict) and c.get("name") == name:
            return c
    return None


def _tests(column):
    tests = column.get("data_tests")
    if tests is None:
        tests = column.get("tests")
    return tests or []


def _test_names(tests):
    names = set()
    for t in tests:
        if isinstance(t, str):
            names.add(t)
        elif isinstance(t, dict):
            names.update(t.keys())
    return names


def _norm(text):
    return str(text).replace(" ", "").replace('"', "'")


def test_cs_dbt_001_sources_yaml_has_key_tests(tmp_path, capsys):
    project = tmp_path / "proj"
    _write_project(project)
    out_dir = tmp_path / "dbt_out"

    argv = [
        "dbt", "export", "--out", str(out_dir),
        "--project-dir", str(project), "--profiles-dir", str(project),
    ]
    code = interop_task.main(argv)
    captured = capsys.readouterr()
    assert code == 0, "dmt dbt export failed (" + repr(code) + "):\n" + captured.out + captured.err

    assert out_dir.is_dir(), "export did not create the output directory"
    yaml_files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert yaml_files, "no YAML files under " + str(out_dir)

    tables = {}
    for path in yaml_files:
        doc = parse_yaml(path.read_text())
        if not isinstance(doc, dict) or not isinstance(doc.get("sources"), list):
            continue
        for src in doc["sources"]:
            if not isinstance(src, dict):
                continue
            for table in src.get("tables") or []:
                if isinstance(table, dict):
                    tables[table.get("name")] = (src, table)

    assert "orders" in tables, "no sources YAML declares table orders: " + repr(sorted(tables, key=str))
    assert "customer" in tables, "no sources YAML declares table customer: " + repr(sorted(tables, key=str))

    customer_src, customer_table = tables["customer"]
    _, orders_table = tables["orders"]

    # orders.customer_id: relationships test to customer.customer_id
    orders_cust = _column(orders_table, "customer_id")
    assert orders_cust is not None, "orders has no customer_id column"
    rels = [
        t["relationships"] for t in _tests(orders_cust)
        if isinstance(t, dict) and "relationships" in t
    ]
    assert rels, "orders.customer_id has no relationships test: " + repr(_tests(orders_cust))
    rel = rels[0]
    args = rel.get("arguments", rel) if isinstance(rel, dict) else {}
    assert isinstance(args, dict), "relationships test has no arguments: " + repr(rel)
    expected_to = "source('" + str(customer_src.get("name")) + "','customer')"
    assert _norm(args.get("to")) == expected_to, (
        "relationships.to is " + repr(args.get("to")) + ", expected " + repr(expected_to)
    )
    assert args.get("field") == "customer_id", (
        "relationships.field is " + repr(args.get("field"))
    )

    # customer.customer_id: unique and not_null tests
    cust_id = _column(customer_table, "customer_id")
    assert cust_id is not None, "customer has no customer_id column"
    names = _test_names(_tests(cust_id))
    assert "not_null" in names, "customer.customer_id lacks not_null: " + repr(_tests(cust_id))
    assert "unique" in names, "customer.customer_id lacks unique: " + repr(_tests(cust_id))