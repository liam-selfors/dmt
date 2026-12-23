# hotdocs-criterion: sha256:aeb2d6e0f7b78a56a295bb0da285170bb28d5511b7bb0880adddeae87e53f6d1
"""CS-DBT-001: dbt export writes relationships, unique and not_null tests.

Given a compiled project where orders references customer
When "dmt dbt export --out <dir>" runs
Then <dir> holds a sources YAML whose orders.customer_id column has a
  relationships test to customer.customer_id and whose customer.customer_id
  column has unique and not_null tests
"""

import os
import re
from pathlib import Path

import dbt_exporter  # noqa: F401
import dbt_importer  # noqa: F401
import deploy_task  # noqa: F401
import docs_task  # noqa: F401
import interop_task
import project_config  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# A small YAML-subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars), so the test needs no third-party package.
# ---------------------------------------------------------------------------

def _convert_plain(text):
    s = text.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?[0-9]+", s):
        return int(s)
    return s


class _Flow:
    def __init__(self, s):
        self.s = s
        self.i = 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\r\n":
            self.i += 1

    def peek(self):
        return self.s[self.i] if self.i < len(self.s) else ""

    def value(self):
        self.ws()
        c = self.peek()
        if c == "[":
            self.i += 1
            items = []
            while True:
                self.ws()
                c = self.peek()
                if c == "":
                    return items
                if c == "]":
                    self.i += 1
                    return items
                if c == ",":
                    self.i += 1
                    continue
                items.append(self.value())
        if c == "{":
            self.i += 1
            d = {}
            while True:
                self.ws()
                c = self.peek()
                if c == "":
                    return d
                if c == "}":
                    self.i += 1
                    return d
                if c == ",":
                    self.i += 1
                    continue
                key = self.scalar()
                self.ws()
                if self.peek() == ":":
                    self.i += 1
                    val = self.value()
                else:
                    val = None
                d[key] = val
        return self.scalar()

    def quoted(self):
        q = self.s[self.i]
        self.i += 1
        out = []
        while self.i < len(self.s):
            c = self.s[self.i]
            if q == "'":
                if c == "'":
                    if self.s[self.i + 1:self.i + 2] == "'":
                        out.append("'")
                        self.i += 2
                        continue
                    self.i += 1
                    return "".join(out)
                out.append(c)
                self.i += 1
            else:
                if c == "\\":
                    nxt = self.s[self.i + 1:self.i + 2]
                    mapping = {"n": "\n", "t": "\t", "\"": "\"", "\\": "\\", "/": "/", "r": "\r", "0": "\0"}
                    out.append(mapping.get(nxt, nxt))
                    self.i += 2
                    continue
                if c == "\"":
                    self.i += 1
                    return "".join(out)
                out.append(c)
                self.i += 1
        return "".join(out)

    def scalar(self):
        self.ws()
        c = self.peek()
        if c in ("'", "\""):
            return self.quoted()
        start = self.i
        while self.i < len(self.s):
            c = self.s[self.i]
            if c in ",]}":
                break
            if c == ":":
                nxt = self.s[self.i + 1:self.i + 2]
                if nxt in ("", " ", ",", "]", "}", "\t", "\n"):
                    break
            self.i += 1
        return _convert_plain(self.s[start:self.i])


def _strip_comment(text):
    quote = None
    for idx, c in enumerate(text):
        if quote:
            if c == quote:
                quote = None
            continue
        if c in ("'", "\""):
            quote = c
            continue
        if c == "#" and (idx == 0 or text[idx - 1] in " \t"):
            return text[:idx].rstrip()
    return text.rstrip()


def _bracket_depth(text):
    depth = 0
    quote = None
    for c in text:
        if quote:
            if c == quote:
                quote = None
            continue
        if c in ("'", "\""):
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
    return depth


def _is_seq_line(t):
    return t == "-" or t.startswith("- ")


def _is_key_line(t):
    if not t or t[0] in "[{":
        return False
    if t[0] in ("'", "\""):
        p = _Flow(t)
        p.quoted()
        p.ws()
        return p.peek() == ":"
    return ": " in t or t.endswith(":")


def _split_key(t):
    if t[0] in ("'", "\""):
        p = _Flow(t)
        key = p.quoted()
        p.ws()
        rest = t[p.i + 1:]
        return key, rest
    idx = t.find(": ")
    if idx < 0:
        return t[:-1].strip(), ""
    return t[:idx].strip(), t[idx + 2:]


def _inline(text):
    s = text.strip()
    if not s:
        return None
    if s[0] in "[{":
        return _Flow(s).value()
    if s[0] in ("'", "\""):
        return _Flow(s).quoted()
    return _convert_plain(s)


def _parse_block(lines, i, indent):
    if _is_seq_line(lines[i][1]):
        return _parse_seq(lines, i, indent)
    return _parse_map(lines, i, indent)


def _parse_seq(lines, i, indent):
    items = []
    n = len(lines)
    while i < n and lines[i][0] == indent and _is_seq_line(lines[i][1]):
        t = lines[i][1]
        rest = t[1:].lstrip(" ")
        if not rest:
            i += 1
            if i < n and lines[i][0] > indent:
                val, i = _parse_block(lines, i, lines[i][0])
            else:
                val = None
        else:
            new_indent = indent + (len(t) - len(rest))
            if _is_key_line(rest) or _is_seq_line(rest):
                lines[i] = [new_indent, rest]
                val, i = _parse_block(lines, i, new_indent)
            else:
                text = rest
                i += 1
                if text[0] in "[{":
                    while _bracket_depth(text) > 0 and i < n:
                        text = text + " " + lines[i][1]
                        i += 1
                else:
                    while i < n and lines[i][0] > indent and not _is_seq_line(lines[i][1]):
                        text = text + " " + lines[i][1]
                        i += 1
                val = _inline(text)
        items.append(val)
    return items, i


def _parse_map(lines, i, indent):
    d = {}
    n = len(lines)
    while i < n and lines[i][0] == indent:
        t = lines[i][1]
        if _is_seq_line(t):
            break
        key, rest = _split_key(t)
        rest = rest.strip()
        i += 1
        if rest == "":
            if i < n and (lines[i][0] > indent or (lines[i][0] == indent and _is_seq_line(lines[i][1]))):
                val, i = _parse_block(lines, i, lines[i][0])
            else:
                val = None
        elif rest[0] in "[{":
            while _bracket_depth(rest) > 0 and i < n:
                rest = rest + " " + lines[i][1]
                i += 1
            val = _Flow(rest).value()
        elif rest[0] in "|>":
            parts = []
            while i < n and lines[i][0] > indent:
                parts.append(lines[i][1])
                i += 1
            val = ("\n" if rest[0] == "|" else " ").join(parts)
        else:
            while i < n and lines[i][0] > indent:
                rest = rest + " " + lines[i][1]
                i += 1
            val = _inline(rest)
        d[key] = val
    return d, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        t = _strip_comment(stripped)
        if t:
            lines.append([indent, t])
    if not lines:
        return None
    val, _ = _parse_block(lines, 0, lines[0][0])
    return val


# ---------------------------------------------------------------------------
# Helpers over the exported structure
# ---------------------------------------------------------------------------

def _test_name(test):
    if isinstance(test, str):
        return test
    if isinstance(test, dict) and len(test) == 1:
        return next(iter(test))
    return None


def _column_tests(column):
    tests = column.get("data_tests")
    if tests is None:
        tests = column.get("tests")
    return tests or []


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        + "config-version: 1\n"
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
        + "      - name: name\n"
        + "        type: string\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: " + repr("ref('customer')") + "\n"
    )


def test_cs_dbt_001_export_writes_relationship_unique_and_not_null_tests(tmp_path, monkeypatch, capsys):
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET"):
        monkeypatch.delenv(name, raising=False)

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)
    out_dir = tmp_path / "dbt_out"
    monkeypatch.chdir(project_dir)

    rc = interop_task.main([
        "dbt", "export", "--out", str(out_dir),
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ])
    captured = capsys.readouterr()
    assert rc == 0, "dmt dbt export failed: " + captured.out + captured.err

    # The output may be written at <dir> as given or relative to the project.
    candidates = [out_dir]
    assert out_dir.is_dir(), "export did not create " + str(out_dir)

    yaml_files = []
    for base in candidates:
        for root, _dirs, files in os.walk(base):
            for fname in files:
                if fname.endswith((".yml", ".yaml")):
                    yaml_files.append(Path(root) / fname)
    assert yaml_files, "no YAML files written under " + str(out_dir)

    # Collect every source table across all sources YAML files.
    tables = {}  # entity name -> (source name, table dict)
    for path in sorted(yaml_files):
        doc = parse_yaml(path.read_text())
        if not isinstance(doc, dict):
            continue
        for source in doc.get("sources") or []:
            if not isinstance(source, dict):
                continue
            source_name = source.get("name")
            for table in source.get("tables") or []:
                if isinstance(table, dict) and "name" in table:
                    tables[table["name"]] = (source_name, table)

    assert "orders" in tables, "no orders table in sources YAML; found " + repr(sorted(tables))
    assert "customer" in tables, "no customer table in sources YAML; found " + repr(sorted(tables))

    def column(table, name):
        for col in table.get("columns") or []:
            if isinstance(col, dict) and col.get("name") == name:
                return col
        raise AssertionError("column " + name + " missing from table " + repr(table.get("name")))

    # orders.customer_id: relationships test to customer.customer_id
    customer_source, customer_table = tables["customer"]
    _, orders_table = tables["orders"]
    orders_cust = column(orders_table, "customer_id")
    rel_tests = [t for t in _column_tests(orders_cust) if _test_name(t) == "relationships"]
    assert rel_tests, "orders.customer_id has no relationships test: " + repr(_column_tests(orders_cust))

    to_pattern = re.compile(
        r"^\s*source\(\s*['\"]" + re.escape(str(customer_source))
        + r"['\"]\s*,\s*['\"]customer['\"]\s*\)\s*$"
    )
    matched = False
    for t in rel_tests:
        body = t["relationships"] if isinstance(t, dict) else None
        if not isinstance(body, dict):
            continue
        args = body.get("arguments", body)
        if not isinstance(args, dict):
            continue
        to = args.get("to")
        if isinstance(to, str) and to_pattern.match(to) and args.get("field") == "customer_id":
            matched = True
    assert matched, (
        "orders.customer_id relationships test does not point to customer.customer_id: "
        + repr(rel_tests)
    )

    # customer.customer_id: unique and not_null tests
    cust_id = column(customer_table, "customer_id")
    names = [_test_name(t) for t in _column_tests(cust_id)]
    assert "unique" in names, "customer.customer_id lacks a unique test: " + repr(names)
    assert "not_null" in names, "customer.customer_id lacks a not_null test: " + repr(names)