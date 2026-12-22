# hotdocs-criterion: sha256:5fa42258b96cdf192a07b7f8dce9a5a5e4eab5b02ae5c71d1d60a88efb48fd16
"""AC-DBTX-002: column and table data tests derived by dbt_exporter.export.

Given the manifest (core.customer, core.orders with a foreign key to
customer and accepted values on status) plus entity core.line with primary
key [order_id, line_no]; when export is called, with dbt_utils true and
with dbt_utils False; then orders.customer_id has data_tests
["not_null", {"relationships": {...}}], orders.status has an
accepted_values test with values ["new", "paid"], line has a table-level
dbt_utils.unique_combination_of_columns test over [order_id, line_no], and
without dbt_utils line has no table tests.
"""

import importlib.util
import re
import sys
from pathlib import Path

import dbt_exporter


# ---------------------------------------------------------------------------
# Dependency loading (same files the component itself resolves)
# ---------------------------------------------------------------------------

def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Minimal YAML reader (block + flow subset), no third-party packages
# ---------------------------------------------------------------------------

def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _scan_state(s, stop_at_colon):
    depth = 0
    quote = None
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if quote:
            if quote == "'" and c == "'":
                if i + 1 < n and s[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\":
                i += 2
                continue
            elif c == quote:
                quote = None
        elif c in "'\"" and (i == 0 or s[i - 1] in " [{,:"):
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        elif (
            stop_at_colon
            and c == ":"
            and depth == 0
            and (i + 1 == n or s[i + 1] == " ")
        ):
            return i, depth, quote
        i += 1
    return -1, depth, quote


def _find_colon(s):
    return _scan_state(s, True)[0]


def _balanced(s):
    _, depth, quote = _scan_state(s, False)
    return depth <= 0 and quote is None


def _plain(text):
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
        return float(t)
    return t


def _quoted(s, i):
    q = s[i]
    i += 1
    out = []
    n = len(s)
    while i < n:
        c = s[i]
        if q == "'":
            if c == "'":
                if i + 1 < n and s[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                return "".join(out), i + 1
            out.append(c)
            i += 1
        else:
            if c == "\\" and i + 1 < n:
                e = s[i + 1]
                if e == "u" and i + 5 < n:
                    out.append(chr(int(s[i + 2:i + 6], 16)))
                    i += 6
                    continue
                out.append({"n": "\n", "t": "\t", "r": "\r", "0": "\0"}.get(e, e))
                i += 2
                continue
            if c == '"':
                return "".join(out), i + 1
            out.append(c)
            i += 1
    return "".join(out), i


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _flow(s, i, key=False):
    i = _skip_ws(s, i)
    if i >= len(s):
        return None, i
    c = s[i]
    if c == "[":
        items = []
        i += 1
        while True:
            i = _skip_ws(s, i)
            if i >= len(s):
                return items, i
            if s[i] == "]":
                return items, i + 1
            v, i = _flow(s, i)
            items.append(v)
            i = _skip_ws(s, i)
            if i < len(s) and s[i] == ",":
                i += 1
            elif i < len(s) and s[i] == "]":
                return items, i + 1
    if c == "{":
        d = {}
        i += 1
        while True:
            i = _skip_ws(s, i)
            if i >= len(s):
                return d, i
            if s[i] == "}":
                return d, i + 1
            k, i = _flow(s, i, key=True)
            i = _skip_ws(s, i)
            v = None
            if i < len(s) and s[i] == ":":
                i = _skip_ws(s, i + 1)
                if i < len(s) and s[i] not in ",}":
                    v, i = _flow(s, i)
            d[k] = v
            i = _skip_ws(s, i)
            if i < len(s) and s[i] == ",":
                i += 1
            elif i < len(s) and s[i] == "}":
                return d, i + 1
    if c in "'\"":
        return _quoted(s, i)
    start = i
    while i < len(s):
        ch = s[i]
        if ch in ",]}":
            break
        if key and ch == ":" and (i + 1 == len(s) or s[i + 1] in " ,]}"):
            break
        i += 1
    return _plain(s[start:i]), i


def _inline(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{'\"":
        return _flow(t, 0)[0]
    return _plain(t)


def _is_seq_line(line, ind):
    content = line[ind:]
    return content == "-" or content.startswith("- ")


def _parse_node(lines, i, ind):
    content = lines[i][ind:]
    if _is_seq_line(lines[i], ind):
        return _parse_seq(lines, i, ind)
    if content[0] in "[{" or _find_colon(content) < 0:
        text = content
        j = i + 1
        while j < len(lines) and not _balanced(text):
            text += " " + lines[j].strip()
            j += 1
        return _inline(text), j
    return _parse_map(lines, i, ind)


def _parse_seq(lines, i, ind):
    items = []
    n = len(lines)
    while i < n and _indent(lines[i]) == ind and _is_seq_line(lines[i], ind):
        rest = lines[i][ind + 1:]
        if rest.strip() == "":
            i += 1
            if i < n and _indent(lines[i]) > ind:
                v, i = _parse_node(lines, i, _indent(lines[i]))
            else:
                v = None
        else:
            new_ind = ind + 1 + (len(rest) - len(rest.lstrip(" ")))
            lines[i] = " " * new_ind + rest.lstrip(" ")
            v, i = _parse_node(lines, i, new_ind)
        items.append(v)
    return items, i


def _parse_map(lines, i, ind):
    d = {}
    n = len(lines)
    while i < n and _indent(lines[i]) == ind:
        if _is_seq_line(lines[i], ind):
            break
        content = lines[i][ind:]
        c = _find_colon(content)
        if c < 0:
            break
        key = _inline(content[:c])
        rest = content[c + 1:].strip()
        i += 1
        if rest == "":
            if i < n and (
                _indent(lines[i]) > ind
                or (_indent(lines[i]) == ind and _is_seq_line(lines[i], ind))
            ):
                v, i = _parse_node(lines, i, _indent(lines[i]))
            else:
                v = None
        elif rest[0] in "|>":
            parts = []
            while i < n and _indent(lines[i]) > ind:
                parts.append(lines[i].strip())
                i += 1
            v = ("\n" if rest[0] == "|" else " ").join(parts)
        else:
            text = rest
            while i < n and not _balanced(text):
                text += " " + lines[i].strip()
                i += 1
            while i < n and _indent(lines[i]) > ind:
                text += " " + lines[i].strip()
                i += 1
            v = _inline(text)
        d[key] = v
    return d, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        lines.append(raw.rstrip())
    if not lines:
        return None
    value, _ = _parse_node(lines, 0, _indent(lines[0]))
    return value


# ---------------------------------------------------------------------------
# Fixture manifest
# ---------------------------------------------------------------------------

def _column(name, type_, nullable, accepted_values=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": accepted_values, "meta": {},
        "renamed_from": None,
    }


def _key(name, columns):
    return {"name": name, "columns": columns, "enforcement": "auto"}


def _node(name, columns, primary_key, foreign_keys=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": "core",
        "source_name": None, "description": "", "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys or [], "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    mt = _dependency("manifest-types")
    customer = _node(
        "customer",
        [_column("id", "bigint", False), _column("name", "string", True)],
        _key("pk_customer", ["id"]),
    )
    orders = _node(
        "orders",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("status", "string", True, ["new", "paid"]),
        ],
        _key("pk_orders", ["id"]),
        [{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["id"], "on_delete": "no_action",
            "on_update": "no_action", "cardinality": "many_to_one",
            "optional": False, "enforcement": "auto",
        }],
    )
    line = _node(
        "line",
        [_column("order_id", "bigint", False), _column("line_no", "integer", False)],
        _key("pk_line", ["order_id", "line_no"]),
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "entity.shop.line": line,
        },
    }
    return mt.manifest_from_dict(d)


def _dialect():
    dc = _dependency("dialect-core")
    return dc.BaseDialect()


def _sources_doc(files):
    norm = {str(k).replace("\\", "/"): v for k, v in files.items()}
    assert "sources/core.yml" in norm, sorted(norm)
    doc = parse_yaml(norm["sources/core.yml"])
    assert isinstance(doc, dict), doc
    return doc


def _table(doc, name):
    sources = doc.get("sources") or []
    src = next(s for s in sources if s.get("name") == "core")
    return next(t for t in (src.get("tables") or []) if t.get("name") == name)


def _col(table, name):
    return next(c for c in (table.get("columns") or []) if c.get("name") == name)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_column_and_table_tests_with_dbt_utils():
    files = dbt_exporter.export(_manifest(), _dialect(), dbt_utils=True)
    doc = _sources_doc(files)

    orders = _table(doc, "orders")
    customer_id = _col(orders, "customer_id")
    assert customer_id.get("data_tests") == [
        "not_null",
        {"relationships": {"arguments": {
            "to": "source('core', 'customer')", "field": "id"}}},
    ]

    status = _col(orders, "status")
    av = [
        t for t in (status.get("data_tests") or [])
        if isinstance(t, dict) and "accepted_values" in t
    ]
    assert len(av) == 1, status
    assert av[0]["accepted_values"]["arguments"]["values"] == ["new", "paid"]

    line = _table(doc, "line")
    assert {
        "dbt_utils.unique_combination_of_columns": {
            "arguments": {"combination_of_columns": ["order_id", "line_no"]}
        }
    } in (line.get("data_tests") or [])


def test_no_table_tests_without_dbt_utils():
    files = dbt_exporter.export(_manifest(), _dialect(), dbt_utils=False)
    doc = _sources_doc(files)

    line = _table(doc, "line")
    assert not line.get("data_tests"), line

    orders = _table(doc, "orders")
    assert _col(orders, "customer_id").get("data_tests") == [
        "not_null",
        {"relationships": {"arguments": {
            "to": "source('core', 'customer')", "field": "id"}}},
    ]