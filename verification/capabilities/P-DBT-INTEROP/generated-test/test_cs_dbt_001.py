# hotdocs-criterion: sha256:ac2b84b0e885c15ebe513baf3d29b8e2aa0c3f10f56d0c03ac1829879c20eec3
"""CS-DBT-001: `dmt dbt export --out <dir>` writes a sources YAML whose
orders.customer_id column has a relationships test to customer.customer_id
and whose customer.customer_id column has unique and not_null tests."""

import re
from pathlib import Path

import interop_task


# ---------------------------------------------------------------------------
# Minimal YAML reader (block mappings/sequences, flow collections, quoted and
# plain scalars, block scalars). No third-party packages are imported.
# ---------------------------------------------------------------------------

def _strip_comment(text):
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if quote == "'" and c == "'" and i + 1 < len(text) and text[i + 1] == "'":
                i += 2
                continue
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        else:
            if c in ("'", '"') and (i == 0 or text[i - 1] in " :[{,-"):
                quote = c
            elif c == "#" and (i == 0 or text[i - 1] in " \t"):
                return text[:i].rstrip()
        i += 1
    return text.rstrip()


def _preprocess(text):
    lines = []
    for raw in text.splitlines():
        if raw.strip() in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append([indent, raw[indent:], raw])
    return lines


def _plain(value):
    v = value.strip()
    if v in ("null", "~", "Null", "NULL", ""):
        return None
    if v in ("true", "True", "TRUE"):
        return True
    if v in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?\d+", v):
        return int(v)
    return v


class _Flow:
    def __init__(self, text):
        self.s = text
        self.i = 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\r\n":
            self.i += 1

    def value(self, in_flow):
        self.ws()
        if self.i >= len(self.s):
            return None
        c = self.s[self.i]
        if c == "[":
            return self.seq()
        if c == "{":
            return self.map()
        if c in ("'", '"'):
            return self.quoted()
        start = self.i
        if in_flow:
            while self.i < len(self.s) and self.s[self.i] not in ",]}":
                if self.s[self.i] == ":" and (
                    self.i + 1 >= len(self.s) or self.s[self.i + 1] in " ,]}"
                ):
                    break
                self.i += 1
        else:
            self.i = len(self.s)
        return _plain(self.s[start:self.i])

    def quoted(self):
        q = self.s[self.i]
        self.i += 1
        out = []
        while self.i < len(self.s):
            c = self.s[self.i]
            if q == "'" and c == "'":
                if self.i + 1 < len(self.s) and self.s[self.i + 1] == "'":
                    out.append("'")
                    self.i += 2
                    continue
                self.i += 1
                return "".join(out)
            if q == '"' and c == "\\" and self.i + 1 < len(self.s):
                nxt = self.s[self.i + 1]
                out.append({"n": "\n", "t": "\t"}.get(nxt, nxt))
                self.i += 2
                continue
            if q == '"' and c == '"':
                self.i += 1
                return "".join(out)
            out.append(c)
            self.i += 1
        return "".join(out)

    def seq(self):
        self.i += 1
        items = []
        while True:
            self.ws()
            if self.i >= len(self.s):
                return items
            if self.s[self.i] == "]":
                self.i += 1
                return items
            if self.s[self.i] == ",":
                self.i += 1
                continue
            item = self.value(True)
            self.ws()
            if self.i < len(self.s) and self.s[self.i] == ":":
                self.i += 1
                item = {item: self.value(True)}
            items.append(item)

    def map(self):
        self.i += 1
        result = {}
        while True:
            self.ws()
            if self.i >= len(self.s):
                return result
            if self.s[self.i] == "}":
                self.i += 1
                return result
            if self.s[self.i] == ",":
                self.i += 1
                continue
            key = self.value(True)
            self.ws()
            val = None
            if self.i < len(self.s) and self.s[self.i] == ":":
                self.i += 1
                val = self.value(True)
            result[key] = val


def _flow(text):
    return _Flow(text.strip()).value(False)


def _split_key(content):
    if not content or content[0] in "[{":
        return None
    quote = None
    i = 0
    while i < len(content):
        c = content[i]
        if quote:
            if c == quote:
                quote = None
        elif c in ("'", '"') and i == 0:
            quote = c
        elif c == ":" and (i + 1 == len(content) or content[i + 1] in " \t"):
            key = content[:i].strip()
            if key[:1] in ("'", '"'):
                key = _Flow(key).quoted()
            return key, content[i + 1:].strip()
        i += 1
    return None


def _is_dash(content):
    return content == "-" or content.startswith("- ")


def _block_scalar(lines, i, indent, style):
    parts = []
    while i < len(lines) and (lines[i][0] > indent or not lines[i][1]):
        parts.append(lines[i][2])
        i += 1
    while parts and not parts[-1].strip():
        parts.pop()
    nonblank = [p for p in parts if p.strip()]
    cut = min((len(p) - len(p.lstrip(" ")) for p in nonblank), default=0)
    body = [p[cut:] if p.strip() else "" for p in parts]
    sep = "\n" if style.startswith("|") else " "
    return sep.join(body), i


def _skip_blank(lines, i):
    while i < len(lines) and not lines[i][1]:
        i += 1
    return i


def _parse_block(lines, i, indent):
    i = _skip_blank(lines, i)
    if i >= len(lines):
        return None, i
    content = _strip_comment(lines[i][1])
    if _is_dash(content):
        return _parse_seq(lines, i, indent)
    if _split_key(content) is not None:
        return _parse_map(lines, i, indent)
    return _flow(content), i + 1


def _parse_seq(lines, i, indent):
    items = []
    while True:
        i = _skip_blank(lines, i)
        if i >= len(lines) or lines[i][0] != indent:
            break
        content = _strip_comment(lines[i][1])
        if not _is_dash(content):
            break
        rest = content[1:].lstrip()
        if not rest:
            j = _skip_blank(lines, i + 1)
            if j < len(lines) and lines[j][0] > indent:
                value, i = _parse_block(lines, j, lines[j][0])
            else:
                value, i = None, i + 1
        else:
            new_indent = indent + (len(content) - len(rest))
            lines[i] = [new_indent, rest, " " * new_indent + rest]
            value, i = _parse_block(lines, i, new_indent)
        items.append(value)
    return items, i


def _parse_map(lines, i, indent):
    result = {}
    while True:
        i = _skip_blank(lines, i)
        if i >= len(lines) or lines[i][0] != indent:
            break
        content = _strip_comment(lines[i][1])
        if _is_dash(content):
            break
        split = _split_key(content)
        if split is None:
            break
        key, rest = split
        if rest[:1] in ("|", ">"):
            value, i = _block_scalar(lines, i + 1, indent, rest)
        elif rest:
            value = _flow(rest)
            i += 1
        else:
            j = _skip_blank(lines, i + 1)
            if j < len(lines) and (
                lines[j][0] > indent
                or (lines[j][0] == indent and _is_dash(_strip_comment(lines[j][1])))
            ):
                value, i = _parse_block(lines, j, lines[j][0])
            else:
                value, i = None, i + 1
        result[key] = value
    return result, i


def parse_yaml(text):
    lines = _preprocess(text)
    i = _skip_blank(lines, 0)
    if i >= len(lines):
        return None
    value, _ = _parse_block(lines, i, lines[i][0])
    return value


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(root):
    _write(root / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        root / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(root / "dev.duckdb")) + "\n"
        "      schema: main\n",
    )
    _write(
        root / "models" / "shop.yml",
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
        "        references: \"ref('customer')\"\n",
    )


def _dbt_test_name(item):
    if isinstance(item, str):
        return item
    if isinstance(item, dict) and len(item) == 1:
        return next(iter(item))
    return None


def _column_tests(column):
    tests = column.get("data_tests")
    if tests is None:
        tests = column.get("tests")
    return tests or []


_SOURCE_RE = re.compile(
    r"""source\(\s*['"]([^'"]+)['"]\s*,\s*['"]([^'"]+)['"]\s*\)"""
)


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------

def test_cs_dbt_001_sources_yaml_has_relationship_and_key_tests(tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    _make_project(project)
    out_dir = tmp_path / "dbt_out"

    rc = interop_task.main(
        [
            "dbt",
            "export",
            "--out",
            str(out_dir),
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    captured = capsys.readouterr()
    assert rc == 0, "dmt dbt export failed: " + captured.out + captured.err
    assert out_dir.is_dir(), "export did not create the --out directory"

    # Collect every table declared in any sources YAML under <dir>.
    tables = {}
    yaml_files = sorted(
        list(out_dir.rglob("*.yml")) + list(out_dir.rglob("*.yaml"))
    )
    assert yaml_files, "no YAML files written under " + str(out_dir)
    for path in yaml_files:
        doc = parse_yaml(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or not isinstance(doc.get("sources"), list):
            continue
        for source in doc["sources"]:
            if not isinstance(source, dict):
                continue
            for table in source.get("tables") or []:
                if isinstance(table, dict) and "name" in table:
                    tables[table["name"]] = (source.get("name"), table)

    assert "orders" in tables, "no sources YAML declares table orders: " + repr(
        sorted(tables)
    )
    assert "customer" in tables, "no sources YAML declares table customer: " + repr(
        sorted(tables)
    )

    customer_source, customer_table = tables["customer"]
    _, orders_table = tables["orders"]

    def columns_of(table):
        return {
            c["name"]: c
            for c in (table.get("columns") or [])
            if isinstance(c, dict) and "name" in c
        }

    # customer.customer_id has unique and not_null tests.
    customer_cols = columns_of(customer_table)
    assert "customer_id" in customer_cols
    cust_test_names = [
        _dbt_test_name(t) for t in _column_tests(customer_cols["customer_id"])
    ]
    assert "not_null" in cust_test_names, repr(cust_test_names)
    assert "unique" in cust_test_names, repr(cust_test_names)

    # orders.customer_id has a relationships test to customer.customer_id.
    orders_cols = columns_of(orders_table)
    assert "customer_id" in orders_cols
    rel_tests = [
        t
        for t in _column_tests(orders_cols["customer_id"])
        if isinstance(t, dict) and _dbt_test_name(t) == "relationships"
    ]
    assert rel_tests, "orders.customer_id has no relationships test: " + repr(
        _column_tests(orders_cols["customer_id"])
    )

    found = False
    for rel in rel_tests:
        body = rel["relationships"] or {}
        args = body.get("arguments") if isinstance(body.get("arguments"), dict) else body
        to = args.get("to")
        field_name = args.get("field")
        match = _SOURCE_RE.search(to or "")
        if (
            match
            and match.group(2) == "customer"
            and match.group(1) == customer_source
            and field_name == "customer_id"
        ):
            found = True
    assert found, "no relationships test to customer.customer_id: " + repr(rel_tests)