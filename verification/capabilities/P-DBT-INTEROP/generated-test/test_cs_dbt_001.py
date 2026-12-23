# hotdocs-criterion: sha256:9d2b4408f916541b0b08770e46fa74518d835b713e408eee5c70da0b86ccdd12
"""CS-DBT-001: dbt export writes relationships, unique and not_null tests.

Given a compiled project where orders references customer
When "dmt dbt export --out <dir>" runs
Then <dir> holds a sources YAML whose orders.customer_id column has a
  relationships test to customer.customer_id and whose customer.customer_id
  column has unique and not_null tests
"""

import importlib.util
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
# quoted and plain scalars, block scalars). Third-party YAML libraries are
# deliberately not used.
# ---------------------------------------------------------------------------


def _strip_comment(text):
    if text.lstrip().startswith("#"):
        return ""
    quote = None
    for idx, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "#" and (idx == 0 or text[idx - 1] in (" ", "\t")):
            return text[:idx].rstrip()
    return text.rstrip()


def _plain_scalar(text):
    text = text.strip()
    low = text.lower()
    if low in ("null", "~", ""):
        return None
    if low == "true":
        return True
    if low == "false":
        return False
    if re.fullmatch(r"[-+]?[0-9]+", text):
        return int(text)
    if re.fullmatch(r"[-+]?[0-9]*\.[0-9]+", text):
        return float(text)
    return text


class _Flow:
    def __init__(self, text):
        self.s = text
        self.pos = 0

    def ws(self):
        while self.pos < len(self.s) and self.s[self.pos] in " \t":
            self.pos += 1

    def value(self, in_flow, is_key=False):
        self.ws()
        if self.pos >= len(self.s):
            return None
        ch = self.s[self.pos]
        if ch == "[":
            return self.seq()
        if ch == "{":
            return self.mapping()
        if ch == '"':
            return self.dquoted()
        if ch == "'":
            return self.squoted()
        return self.plain(in_flow, is_key)

    def plain(self, in_flow, is_key):
        start = self.pos
        while self.pos < len(self.s):
            ch = self.s[self.pos]
            if in_flow and ch in ",]}":
                break
            if is_key and ch == ":" and (
                self.pos + 1 >= len(self.s) or self.s[self.pos + 1] in " \t,]}"
            ):
                break
            self.pos += 1
        return _plain_scalar(self.s[start:self.pos])

    def dquoted(self):
        self.pos += 1
        out = []
        escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "0": "\0", " ": " "}
        while self.pos < len(self.s):
            ch = self.s[self.pos]
            if ch == "\\" and self.pos + 1 < len(self.s):
                nxt = self.s[self.pos + 1]
                out.append(escapes.get(nxt, nxt))
                self.pos += 2
                continue
            if ch == '"':
                self.pos += 1
                return "".join(out)
            out.append(ch)
            self.pos += 1
        raise ValueError("unterminated double-quoted scalar: " + repr(self.s))

    def squoted(self):
        self.pos += 1
        out = []
        while self.pos < len(self.s):
            ch = self.s[self.pos]
            if ch == "'":
                if self.pos + 1 < len(self.s) and self.s[self.pos + 1] == "'":
                    out.append("'")
                    self.pos += 2
                    continue
                self.pos += 1
                return "".join(out)
            out.append(ch)
            self.pos += 1
        raise ValueError("unterminated single-quoted scalar: " + repr(self.s))

    def seq(self):
        self.pos += 1
        items = []
        while True:
            self.ws()
            if self.pos >= len(self.s):
                raise ValueError("unterminated flow sequence: " + repr(self.s))
            if self.s[self.pos] == "]":
                self.pos += 1
                return items
            items.append(self.value(True))
            self.ws()
            if self.pos < len(self.s) and self.s[self.pos] == ",":
                self.pos += 1

    def mapping(self):
        self.pos += 1
        result = {}
        while True:
            self.ws()
            if self.pos >= len(self.s):
                raise ValueError("unterminated flow mapping: " + repr(self.s))
            if self.s[self.pos] == "}":
                self.pos += 1
                return result
            key = self.value(True, is_key=True)
            self.ws()
            val = None
            if self.pos < len(self.s) and self.s[self.pos] == ":":
                self.pos += 1
                self.ws()
                if self.pos < len(self.s) and self.s[self.pos] not in ",}":
                    val = self.value(True)
            result[key] = val
            self.ws()
            if self.pos < len(self.s) and self.s[self.pos] == ",":
                self.pos += 1


def _flow_value(text):
    text = text.strip()
    if not text:
        return None
    if text[0] in "[{\"'":
        return _Flow(text).value(False)
    return _plain_scalar(text)


def _find_colon(text):
    quote = None
    depth = 0
    for idx, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == ":" and depth == 0 and (idx + 1 == len(text) or text[idx + 1] in " \t"):
            return idx
    return None


def _is_seq_line(text):
    return text == "-" or text.startswith("- ")


class _Block:
    def __init__(self, text):
        self.lines = []
        for raw in text.splitlines():
            if raw.startswith("%"):
                continue
            stripped = _strip_comment(raw)
            if stripped.strip() in ("", "---", "..."):
                continue
            indent = len(stripped) - len(stripped.lstrip(" "))
            self.lines.append([indent, stripped.strip()])

    def parse(self):
        if not self.lines:
            return None
        value, _ = self.node(0, self.lines[0][0])
        return value

    def node(self, i, indent):
        if i >= len(self.lines):
            return None, i
        text = self.lines[i][1]
        if _is_seq_line(text):
            return self.seq(i, indent)
        if text[0] not in "[{\"'" and _find_colon(text) is not None:
            return self.mapping(i, indent)
        if text[0] in "\"'" and _find_colon(text) is not None:
            # quoted key
            return self.mapping(i, indent)
        parts = [text]
        i += 1
        while i < len(self.lines) and self.lines[i][0] >= indent:
            parts.append(self.lines[i][1])
            i += 1
        return _flow_value(" ".join(parts)), i

    def seq(self, i, indent):
        items = []
        while i < len(self.lines) and self.lines[i][0] == indent and _is_seq_line(self.lines[i][1]):
            rest = self.lines[i][1][1:]
            stripped = rest.lstrip(" ")
            if stripped == "":
                i += 1
                if i < len(self.lines) and self.lines[i][0] > indent:
                    val, i = self.node(i, self.lines[i][0])
                else:
                    val = None
            else:
                new_indent = indent + 1 + (len(rest) - len(stripped))
                self.lines[i] = [new_indent, stripped]
                val, i = self.node(i, new_indent)
            items.append(val)
        return items, i

    def mapping(self, i, indent):
        result = {}
        while i < len(self.lines) and self.lines[i][0] == indent:
            text = self.lines[i][1]
            if _is_seq_line(text):
                break
            pos = _find_colon(text)
            if pos is None:
                raise ValueError("expected a mapping key: " + repr(text))
            key = _flow_value(text[:pos])
            rest = text[pos + 1:].strip()
            i += 1
            if rest == "":
                if i < len(self.lines) and self.lines[i][0] > indent:
                    val, i = self.node(i, self.lines[i][0])
                elif i < len(self.lines) and self.lines[i][0] == indent and _is_seq_line(self.lines[i][1]):
                    val, i = self.seq(i, indent)
                else:
                    val = None
            elif rest[0] in "|>":
                block = []
                base = None
                while i < len(self.lines) and self.lines[i][0] > indent:
                    if base is None:
                        base = self.lines[i][0]
                    block.append(" " * (self.lines[i][0] - base) + self.lines[i][1])
                    i += 1
                if rest[0] == "|":
                    val = "\n".join(block)
                else:
                    val = " ".join(block)
                if not rest.endswith("-") and block:
                    val += "\n"
            else:
                parts = [rest]
                while i < len(self.lines) and self.lines[i][0] > indent:
                    parts.append(self.lines[i][1])
                    i += 1
                val = _flow_value(" ".join(parts))
            result[key] = val
        return result, i


def parse_yaml(text):
    return _Block(text).parse()


# ---------------------------------------------------------------------------
# Project fixture
# ---------------------------------------------------------------------------


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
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
        + "        nullable: false\n"
        + "        references: " + repr("ref('customer')") + "\n",
        encoding="utf-8",
    )


def _common(project_dir):
    return ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]


def _find_tables(out_dir):
    tables = {}
    files = sorted(list(out_dir.rglob("*.yml")) + list(out_dir.rglob("*.yaml")))
    for path in files:
        doc = parse_yaml(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or not doc.get("sources"):
            continue
        for source in doc["sources"]:
            for table in source.get("tables") or []:
                tables[table["name"]] = (source, table, path)
    return tables


def _column(table, name):
    for col in table.get("columns") or []:
        if col.get("name") == name:
            return col
    raise AssertionError("column " + repr(name) + " not found in table " + repr(table.get("name")))


def _tests(column):
    tests = column.get("data_tests")
    if tests is None:
        tests = column.get("tests")
    return tests or []


def _test_names(tests):
    names = []
    for entry in tests:
        if isinstance(entry, str):
            names.append(entry)
        elif isinstance(entry, dict):
            names.extend(entry.keys())
    return names


SOURCE_RE = re.compile(r"""source\(\s*['"]([^'"]+)['"]\s*,\s*['"]([^'"]+)['"]\s*\)""")


def test_cs_dbt_001_export_has_relationships_unique_and_not_null(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    _write_project(project_dir)

    # Given a compiled project (compile first when the compile verb's owner is importable).
    if importlib.util.find_spec("compile_task") is not None:
        import compile_task

        rc = compile_task.main(["compile"] + _common(project_dir))
        captured = capsys.readouterr()
        assert rc == 0, "compile failed: " + captured.out + captured.err

    out_dir = tmp_path / "dbt_out"

    # When "dmt dbt export --out <dir>" runs
    rc = interop_task.main(["dbt", "export", "--out", str(out_dir)] + _common(project_dir))
    captured = capsys.readouterr()
    assert rc == 0, "dbt export failed: " + captured.out + captured.err

    # Then <dir> holds a sources YAML ...
    assert out_dir.is_dir(), "export did not create the output directory"
    tables = _find_tables(out_dir)
    assert "orders" in tables, "no sources YAML table for orders; found " + repr(sorted(tables))
    assert "customer" in tables, "no sources YAML table for customer; found " + repr(sorted(tables))

    customer_source, customer_table, _ = tables["customer"]
    _, orders_table, _ = tables["orders"]

    # ... whose orders.customer_id column has a relationships test to customer.customer_id
    orders_fk = _column(orders_table, "customer_id")
    relationships = [
        entry["relationships"]
        for entry in _tests(orders_fk)
        if isinstance(entry, dict) and "relationships" in entry
    ]
    assert relationships, "orders.customer_id has no relationships test: " + repr(_tests(orders_fk))
    matched = False
    for cfg in relationships:
        args = cfg.get("arguments", cfg) if isinstance(cfg, dict) else {}
        if not isinstance(args, dict):
            continue
        to = args.get("to")
        fld = args.get("field")
        match = SOURCE_RE.search(to) if isinstance(to, str) else None
        if (
            match
            and match.group(2) == "customer"
            and match.group(1) == customer_source.get("name")
            and fld == "customer_id"
        ):
            matched = True
    assert matched, "no relationships test to customer.customer_id: " + repr(relationships)

    # ... and whose customer.customer_id column has unique and not_null tests
    customer_pk = _column(customer_table, "customer_id")
    names = _test_names(_tests(customer_pk))
    assert "unique" in names, "customer.customer_id lacks a unique test: " + repr(names)
    assert "not_null" in names, "customer.customer_id lacks a not_null test: " + repr(names)