# hotdocs-criterion: sha256:d0a53f3ab49601804035424f38769fbff4af682809029c3ba74be2c55787c485
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

import dbt_exporter


# ---------------------------------------------------------------------------
# Dependency loading (real dependencies, by file path)
# ---------------------------------------------------------------------------

def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Minimal YAML reader (no third-party packages)
# ---------------------------------------------------------------------------

def _scalar(text):
    t = text.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?\d+", t):
        return int(t)
    if re.fullmatch(r"[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?", t):
        try:
            return float(t)
        except ValueError:
            pass
    return t


class _Flow:
    def __init__(self, text):
        self.t = text
        self.i = 0

    def ws(self):
        while self.i < len(self.t) and self.t[self.i] in " \t\r\n":
            self.i += 1

    def value(self, flow):
        self.ws()
        c = self.t[self.i]
        if c == "[":
            return self.seq()
        if c == "{":
            return self.map()
        if c == '"':
            return self.dq()
        if c == "'":
            return self.sq()
        return self.plain(flow)

    def seq(self):
        self.i += 1
        items = []
        while True:
            self.ws()
            if self.t[self.i] == "]":
                self.i += 1
                return items
            items.append(self.value(True))
            self.ws()
            if self.t[self.i] == ",":
                self.i += 1
            elif self.t[self.i] != "]":
                raise ValueError("bad flow sequence: " + self.t)

    def map(self):
        self.i += 1
        d = {}
        while True:
            self.ws()
            if self.t[self.i] == "}":
                self.i += 1
                return d
            k = self.value(True)
            self.ws()
            if self.t[self.i] != ":":
                raise ValueError("bad flow mapping: " + self.t)
            self.i += 1
            self.ws()
            if self.t[self.i] in ",}":
                v = None
            else:
                v = self.value(True)
            d[k] = v
            self.ws()
            if self.t[self.i] == ",":
                self.i += 1
            elif self.t[self.i] != "}":
                raise ValueError("bad flow mapping: " + self.t)

    def dq(self):
        start = self.i
        self.i += 1
        while self.t[self.i] != '"':
            if self.t[self.i] == "\\":
                self.i += 1
            self.i += 1
        self.i += 1
        return json.loads(self.t[start:self.i])

    def sq(self):
        self.i += 1
        out = []
        while True:
            c = self.t[self.i]
            if c == "'":
                if self.i + 1 < len(self.t) and self.t[self.i + 1] == "'":
                    out.append("'")
                    self.i += 2
                    continue
                self.i += 1
                return "".join(out)
            out.append(c)
            self.i += 1

    def plain(self, flow):
        start = self.i
        n = len(self.t)
        if not flow:
            self.i = n
            return _scalar(self.t[start:])
        while self.i < n:
            c = self.t[self.i]
            if c in ",]}":
                break
            if c == ":" and (self.i + 1 == n or self.t[self.i + 1] in " ,]}"):
                break
            self.i += 1
        return _scalar(self.t[start:self.i])


def _parse_inline(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{\"'":
        return _Flow(t).value(True)
    return _scalar(t)


def _strip_comment(line):
    quote = None
    i = 0
    while i < len(line):
        c = line[i]
        if quote:
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
        i += 1
    return line.rstrip()


def _find_colon(content):
    quote = None
    depth = 0
    i = 0
    while i < len(content):
        c = content[i]
        if quote:
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        elif c == ":" and depth == 0 and (i + 1 == len(content) or content[i + 1] == " "):
            return i
        i += 1
    return None


def _balance(text):
    quote = None
    depth = 0
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        i += 1
    return depth


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _parse_block(lines, i, ind):
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, ind)
    return _parse_map(lines, i, ind)


def _parse_seq(lines, i, ind):
    items = []
    n = len(lines)
    while i < n and lines[i][0] == ind and _is_seq_item(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip()
        if not rest:
            if i + 1 < n and lines[i + 1][0] > ind:
                val, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                val, i = None, i + 1
            items.append(val)
            continue
        offset = len(content) - len(rest)
        if _is_seq_item(rest) or (rest[0] not in "[{" and _find_colon(rest) is not None):
            lines[i] = [ind + offset, rest]
            val, i = _parse_block(lines, i, ind + offset)
            items.append(val)
            continue
        text, i = _gather_flow(lines, i, rest)
        items.append(_parse_inline(text))
    return items, i


def _gather_flow(lines, i, text):
    i += 1
    if text and text[0] in "[{":
        while _balance(text) > 0 and i < len(lines):
            text = text + " " + lines[i][1]
            i += 1
    return text, i


def _parse_map(lines, i, ind):
    d = {}
    n = len(lines)
    while i < n and lines[i][0] == ind and not _is_seq_item(lines[i][1]):
        content = lines[i][1]
        idx = _find_colon(content)
        if idx is None:
            raise ValueError("cannot parse YAML line: " + content)
        key = _parse_inline(content[:idx])
        v = content[idx + 1:].strip()
        if v == "":
            if i + 1 < n and (lines[i + 1][0] > ind or (lines[i + 1][0] == ind and _is_seq_item(lines[i + 1][1]))):
                val, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                val, i = None, i + 1
        elif v[0] in "|>":
            i += 1
            parts = []
            while i < n and lines[i][0] > ind:
                parts.append(lines[i][1])
                i += 1
            val = ("\n" if v[0] == "|" else " ").join(parts)
        else:
            text, i = _gather_flow(lines, i, v)
            val = _parse_inline(text)
        d[key] = val
    return d, i


def parse_yaml(text):
    stripped = text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        return _Flow(stripped).value(True)
    lines = []
    for raw in text.splitlines():
        line = _strip_comment(raw)
        if not line.strip() or line.strip() == "---":
            continue
        lines.append([len(line) - len(line.lstrip(" ")), line.strip()])
    if not lines:
        return None
    val, _ = _parse_block(lines, 0, lines[0][0])
    return val


# ---------------------------------------------------------------------------
# Fixture manifest
# ---------------------------------------------------------------------------

def _col(name, type_, nullable=True, accepted_values=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": accepted_values, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, pk_cols, foreign_keys=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns,
        "primary_key": {"name": "pk_" + name, "columns": list(pk_cols), "enforcement": "auto"},
        "unique_keys": [], "foreign_keys": foreign_keys or [],
        "checks": [], "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    customer = _node("customer", [_col("id", "bigint", nullable=False), _col("name", "string")], ["id"])
    orders = _node(
        "orders",
        [
            _col("id", "bigint", nullable=False),
            _col("customer_id", "bigint", nullable=False),
            _col("status", "string", accepted_values=["new", "paid"]),
        ],
        ["id"],
        foreign_keys=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
    )
    line = _node(
        "line",
        [
            _col("order_id", "bigint", nullable=False),
            _col("line_no", "integer", nullable=False),
            _col("qty", "integer"),
        ],
        ["order_id", "line_no"],
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "entity.shop.line": line,
        },
    }
    manifest = manifest_types.manifest_from_dict(d)
    dialect = dialect_core.BaseDialect()
    dialect.bind(manifest)
    return manifest, dialect


def _tables(files):
    assert "sources/core.yml" in files, sorted(files)
    doc = parse_yaml(files["sources/core.yml"])
    sources = [s for s in doc["sources"] if s["name"] == "core"]
    assert len(sources) == 1
    return {t["name"]: t for t in sources[0]["tables"]}


def _column(table, name):
    matches = [c for c in table["columns"] if c["name"] == name]
    assert len(matches) == 1, name
    return matches[0]


UCC = {
    "dbt_utils.unique_combination_of_columns": {
        "arguments": {"combination_of_columns": ["order_id", "line_no"]}
    }
}


def _check_column_tests(tables):
    orders = tables["orders"]
    assert _column(orders, "customer_id").get("data_tests") == [
        "not_null",
        {"relationships": {"arguments": {"to": "source('core', 'customer')", "field": "id"}}},
    ]
    status_tests = _column(orders, "status").get("data_tests") or []
    accepted = [t for t in status_tests if isinstance(t, dict) and "accepted_values" in t]
    assert len(accepted) == 1, status_tests
    assert accepted[0]["accepted_values"]["arguments"]["values"] == ["new", "paid"]


def test_column_and_table_tests_with_dbt_utils():
    manifest, dialect = _build()
    files = dbt_exporter.export(manifest, dialect)
    tables = _tables(files)
    _check_column_tests(tables)
    line_tests = tables["line"].get("data_tests") or []
    assert UCC in line_tests, line_tests


def test_no_table_tests_without_dbt_utils():
    manifest, dialect = _build()
    files = dbt_exporter.export(manifest, dialect, dbt_utils=False)
    tables = _tables(files)
    _check_column_tests(tables)
    assert not tables["line"].get("data_tests"), tables["line"].get("data_tests")