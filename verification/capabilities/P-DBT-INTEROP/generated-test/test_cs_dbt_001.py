# hotdocs-criterion: sha256:1a79738fb076d66972b21c5f9e427d12c89826cceda41b2bf98adf750158a3fb
"""CS-DBT-001: `dmt dbt export --out <dir>` writes a sources YAML whose
orders.customer_id column has a relationships test to customer.customer_id
and whose customer.customer_id column has unique and not_null tests."""

import re
from pathlib import Path

import dbt_exporter  # noqa: F401
import dbt_importer  # noqa: F401
import deploy_task  # noqa: F401
import docs_task  # noqa: F401
import interop_task
import project_config  # noqa: F401


# ---------------------------------------------------------------------------
# A small YAML-subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars), enough for the exported dbt YAML files.
# ---------------------------------------------------------------------------

def _strip_comment(text):
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif c == "\\" and quote == '"':
                i += 2
                continue
        else:
            if c in "'\"" and (i == 0 or text[i - 1] in " [{,:-"):
                quote = c
            elif c == "#" and (i == 0 or text[i - 1] in " \t"):
                return text[:i].rstrip()
        i += 1
    return text


def _plain(text):
    t = text.strip()
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if t in ("null", "Null", "NULL", "~", ""):
        return None
    return t


class _Flow:
    def __init__(self, text):
        self.s = text
        self.pos = 0

    def ws(self):
        while self.pos < len(self.s) and self.s[self.pos] in " \t\r\n":
            self.pos += 1

    def quoted(self):
        q = self.s[self.pos]
        self.pos += 1
        out = []
        while self.pos < len(self.s):
            c = self.s[self.pos]
            if q == "'" and c == "'":
                if self.pos + 1 < len(self.s) and self.s[self.pos + 1] == "'":
                    out.append("'")
                    self.pos += 2
                    continue
                self.pos += 1
                return "".join(out)
            if q == '"' and c == "\\" and self.pos + 1 < len(self.s):
                n = self.s[self.pos + 1]
                out.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"', "/": "/"}.get(n, n))
                self.pos += 2
                continue
            if q == '"' and c == '"':
                self.pos += 1
                return "".join(out)
            out.append(c)
            self.pos += 1
        return "".join(out)

    def plain(self, stops):
        start = self.pos
        while self.pos < len(self.s) and self.s[self.pos] not in stops:
            self.pos += 1
        return _plain(self.s[start:self.pos])

    def parse(self, stops=",]}"):
        self.ws()
        if self.pos >= len(self.s):
            return None
        c = self.s[self.pos]
        if c == "[":
            self.pos += 1
            items = []
            while True:
                self.ws()
                if self.pos >= len(self.s):
                    return items
                if self.s[self.pos] == "]":
                    self.pos += 1
                    return items
                items.append(self.parse())
                self.ws()
                if self.pos < len(self.s) and self.s[self.pos] == ",":
                    self.pos += 1
        if c == "{":
            self.pos += 1
            mapping = {}
            while True:
                self.ws()
                if self.pos >= len(self.s):
                    return mapping
                if self.s[self.pos] == "}":
                    self.pos += 1
                    return mapping
                if self.s[self.pos] in "'\"":
                    key = self.quoted()
                else:
                    key = self.plain(":,}")
                self.ws()
                value = None
                if self.pos < len(self.s) and self.s[self.pos] == ":":
                    self.pos += 1
                    self.ws()
                    if self.pos < len(self.s) and self.s[self.pos] not in ",}":
                        value = self.parse()
                mapping[key] = value
                self.ws()
                if self.pos < len(self.s) and self.s[self.pos] == ",":
                    self.pos += 1
        if c in "'\"":
            return self.quoted()
        return self.plain(stops)


def _value(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{'\"":
        return _Flow(t).parse(stops="")
    return _plain(t)


def _is_seq(text):
    return text == "-" or text.startswith("- ")


def _split_key(text):
    if not text or text[0] in "[{":
        return None
    if text[0] in "'\"":
        f = _Flow(text)
        key = f.quoted()
        rest = text[f.pos:].lstrip()
        if not rest.startswith(":"):
            return None
        return key, rest[1:].strip()
    idx = text.find(": ")
    if idx >= 0:
        return text[:idx].strip(), text[idx + 2:].strip()
    if text.endswith(":"):
        return text[:-1].strip(), ""
    return None


class _Block:
    def __init__(self, text):
        self.lines = []
        for raw in text.splitlines():
            stripped = raw.strip()
            if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
                continue
            indent = len(raw) - len(raw.lstrip(" "))
            content = _strip_comment(stripped).rstrip()
            if content:
                self.lines.append([indent, content])
        self.n = len(self.lines)

    def parse(self):
        if not self.lines:
            return None
        value, _ = self.block(0, self.lines[0][0])
        return value

    def block(self, i, ind):
        if i >= self.n:
            return None, i
        text = self.lines[i][1]
        if _is_seq(text):
            return self.seq(i, ind)
        if _split_key(text) is None:
            return self.scalar(i, ind)
        return self.mapping(i, ind)

    def scalar(self, i, ind):
        text = self.lines[i][1]
        j = i + 1
        while j < self.n and self.lines[j][0] > ind:
            text += " " + self.lines[j][1]
            j += 1
        return _value(text), j

    def seq(self, i, ind):
        out = []
        while i < self.n and self.lines[i][0] == ind and _is_seq(self.lines[i][1]):
            text = self.lines[i][1]
            rest = text[1:].lstrip(" ")
            if rest == "":
                if i + 1 < self.n and self.lines[i + 1][0] > ind:
                    value, i = self.block(i + 1, self.lines[i + 1][0])
                else:
                    value, i = None, i + 1
            else:
                newind = ind + len(text) - len(rest)
                self.lines[i] = [newind, rest]
                value, i = self.block(i, newind)
            out.append(value)
        return out, i

    def mapping(self, i, ind):
        out = {}
        while i < self.n and self.lines[i][0] == ind:
            text = self.lines[i][1]
            if _is_seq(text):
                break
            kv = _split_key(text)
            assert kv is not None, "unparseable YAML line: " + repr(text)
            key, rest = kv
            if rest == "":
                if i + 1 < self.n and self.lines[i + 1][0] > ind:
                    value, i = self.block(i + 1, self.lines[i + 1][0])
                elif i + 1 < self.n and self.lines[i + 1][0] == ind and _is_seq(self.lines[i + 1][1]):
                    value, i = self.seq(i + 1, ind)
                else:
                    value, i = None, i + 1
            else:
                j = i + 1
                while j < self.n and self.lines[j][0] > ind:
                    rest += " " + self.lines[j][1]
                    j += 1
                value = _value(rest)
                i = j
            out[key] = value
        return out, i


def parse_yaml(text):
    return _Block(text).parse()


# ---------------------------------------------------------------------------
# Project fixture
# ---------------------------------------------------------------------------

def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "        nullable: false\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "        nullable: false\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: " + repr("ref('customer')") + "\n"
    )


def _test_names(tests):
    names = []
    for t in tests or []:
        if isinstance(t, str):
            names.append(t)
        elif isinstance(t, dict):
            names.extend(t.keys())
    return names


def _column(table, name):
    for col in table.get("columns") or []:
        if isinstance(col, dict) and col.get("name") == name:
            return col
    raise AssertionError("column " + repr(name) + " missing from table " + repr(table.get("name")))


def test_dbt_export_writes_relationship_and_key_tests(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    _write_project(project_dir)
    out_dir = tmp_path / "dbt_out"

    code = interop_task.main([
        "dbt", "export", "--out", str(out_dir),
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ])
    captured = capsys.readouterr()
    assert code == 0, "exit " + repr(code) + "\n" + captured.out + captured.err

    source_files = sorted((out_dir / "sources").glob("*.yml"))
    assert source_files, "no sources YAML under " + str(out_dir / "sources") + "; found " + repr(
        sorted(str(p.relative_to(out_dir)) for p in out_dir.rglob("*") if p.is_file())
        if out_dir.exists() else [])

    tables = {}
    for path in source_files:
        doc = parse_yaml(path.read_text())
        assert isinstance(doc, dict), "unparsed sources file " + str(path)
        for source in doc.get("sources") or []:
            for table in source.get("tables") or []:
                tables[table.get("name")] = (source.get("name"), table)

    assert "customer" in tables, "customer missing from sources: " + repr(sorted(tables))
    assert "orders" in tables, "orders missing from sources: " + repr(sorted(tables))

    customer_source, customer = tables["customer"]
    _, orders = tables["orders"]

    # customer.customer_id carries unique and not_null tests
    cust_col = _column(customer, "customer_id")
    cust_tests = _test_names(cust_col.get("data_tests"))
    assert "unique" in cust_tests, repr(cust_col)
    assert "not_null" in cust_tests, repr(cust_col)

    # orders.customer_id carries a relationships test to customer.customer_id
    ord_col = _column(orders, "customer_id")
    rels = [t["relationships"] for t in (ord_col.get("data_tests") or [])
            if isinstance(t, dict) and "relationships" in t]
    assert rels, "no relationships test on orders.customer_id: " + repr(ord_col)

    pattern = re.compile(r"source\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)")
    matched = False
    for rel in rels:
        args = rel.get("arguments", rel) if isinstance(rel, dict) else {}
        if not isinstance(args, dict):
            continue
        to = args.get("to")
        m = pattern.search(to) if isinstance(to, str) else None
        if (m and m.group(2) == "customer" and m.group(1) == customer_source
                and args.get("field") == "customer_id"):
            matched = True
    assert matched, "relationships test does not point to customer.customer_id: " + repr(rels)