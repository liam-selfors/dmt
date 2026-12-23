# hotdocs-criterion: sha256:e9ec5e12a02b91fb17c71ddbb0a3b234ee9df4be5d44210b914c915f93115f65
"""AC-DBTX-002: column and table data tests of the dbt export.

Given the same manifest plus entity core.line with primary key
[order_id, line_no], when export is called (and again with dbt_utils False),
then orders.customer_id has data_tests ["not_null", relationships to
source('core', 'customer') field id], orders.status has an accepted_values
test with values ["new", "paid"], line has a table-level
dbt_utils.unique_combination_of_columns test over [order_id, line_no];
without dbt_utils line has no table tests.
"""

import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import dbt_exporter


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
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


# --------------------------------------------------------------------------
# minimal YAML reader (no third-party packages)
# --------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")


def _plain(t):
    t = t.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if _INT_RE.match(t):
        return int(t)
    if _FLOAT_RE.match(t):
        return float(t)
    return t


def _quoted(s, i):
    q = s[i]
    i += 1
    out = []
    while True:
        ch = s[i]
        if q == "'":
            if ch == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                return "".join(out), i + 1
            out.append(ch)
            i += 1
        else:
            if ch == "\\":
                nxt = s[i + 1]
                out.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"', "/": "/", "0": "\0"}.get(nxt, nxt))
                i += 2
                continue
            if ch == '"':
                return "".join(out), i + 1
            out.append(ch)
            i += 1


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t\r\n":
        i += 1
    return i


def _flow(s, i):
    i = _skip_ws(s, i)
    ch = s[i]
    if ch == "[":
        i += 1
        items = []
        while True:
            i = _skip_ws(s, i)
            if s[i] == "]":
                return items, i + 1
            v, i = _flow(s, i)
            items.append(v)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
            elif s[i] != "]":
                raise ValueError("bad flow sequence")
    if ch == "{":
        i += 1
        out = {}
        while True:
            i = _skip_ws(s, i)
            if s[i] == "}":
                return out, i + 1
            k, i = _flow(s, i)
            i = _skip_ws(s, i)
            if s[i] != ":":
                raise ValueError("bad flow mapping")
            i += 1
            i = _skip_ws(s, i)
            if s[i] in ",}":
                v = None
            else:
                v, i = _flow(s, i)
            out[k] = v
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
            elif s[i] != "}":
                raise ValueError("bad flow mapping")
    if ch in "'\"":
        return _quoted(s, i)
    j = i
    while j < len(s) and s[j] not in ",]}" and not (
        s[j] == ":" and (j + 1 == len(s) or s[j + 1] in " ,]}")
    ):
        j += 1
    return _plain(s[i:j]), j


def _scalar(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{\"'":
        v, _ = _flow(t, 0)
        return v
    return _plain(t)


def _is_seq(c):
    return c == "-" or c.startswith("- ")


def _split_key(c):
    if not c or c[0] in "[{":
        return None
    if c[0] in "'\"":
        try:
            k, j = _quoted(c, 0)
        except IndexError:
            return None
        j = _skip_ws(c, j)
        if j < len(c) and c[j] == ":" and (j + 1 == len(c) or c[j + 1] == " "):
            return k, c[j + 1:]
        return None
    for j, ch in enumerate(c):
        if ch == ":" and (j + 1 == len(c) or c[j + 1] == " "):
            return c[:j].strip(), c[j + 1:]
    return None


def _block(lines, i, indent):
    c = lines[i][1]
    if _is_seq(c):
        return _seq(lines, i, indent)
    if _split_key(c) is None:
        return _scalar(c), i + 1
    return _map(lines, i, indent)


def _seq(lines, i, indent):
    out = []
    while i < len(lines) and lines[i][0] == indent and _is_seq(lines[i][1]):
        rest = lines[i][1][1:]
        stripped = rest.lstrip(" ")
        if not stripped:
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                v, i = _block(lines, i, lines[i][0])
            else:
                v = None
            out.append(v)
            continue
        new_indent = indent + 1 + (len(rest) - len(stripped))
        lines[i] = [new_indent, stripped]
        if _is_seq(stripped) or _split_key(stripped) is not None:
            v, i = _block(lines, i, new_indent)
        else:
            v, i = _value_text(lines, i, new_indent, stripped)
        out.append(v)
    return out, i


def _value_text(lines, i, indent, text):
    # parses a scalar or (possibly wrapped) flow value starting on line i
    text = text.strip()
    i += 1
    if text and text[0] in "[{\"'":
        while True:
            try:
                v, _ = _flow(text, 0)
                return v, i
            except (IndexError, ValueError):
                if i < len(lines) and lines[i][0] > indent:
                    text = text + " " + lines[i][1]
                    i += 1
                else:
                    raise
    return _scalar(text), i


def _map(lines, i, indent):
    out = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq(lines[i][1]):
        kv = _split_key(lines[i][1])
        if kv is None:
            break
        k, v = kv
        if v.strip() == "":
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                val, i = _block(lines, i, lines[i][0])
            elif i < len(lines) and lines[i][0] == indent and _is_seq(lines[i][1]):
                val, i = _seq(lines, i, indent)
            else:
                val = None
        else:
            val, i = _value_text(lines, i, indent, v)
        out[k] = val
    return out, i


def parse_yaml(text):
    stripped_text = text.strip()
    try:
        return json.loads(stripped_text)
    except ValueError:
        pass
    lines = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or s in ("---", "..."):
            continue
        body = raw.lstrip(" ")
        lines.append([len(raw) - len(body), body.rstrip()])
    if not lines:
        return None
    v, _ = _block(lines, 0, lines[0][0])
    return v


# --------------------------------------------------------------------------
# fixture
# --------------------------------------------------------------------------

def _build_manifest():
    mt = _load_dependency("manifest-types")

    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="name", type="string"),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="status", type="string", accepted_values=["new", "paid"]),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
            )
        ],
        original_file_path="models/orders.yml",
    )
    line = mt.Node(
        unique_id="entity.shop.line",
        resource_type="entity",
        package="shop",
        name="line",
        schema="core",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="line_no", type="integer", nullable=False),
            mt.Column(name="amount", type="decimal(10,2)"),
        ],
        primary_key=mt.KeyConstraint(name="pk_line", columns=["order_id", "line_no"]),
        original_file_path="models/line.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "entity.shop.line": line,
        },
    )


def _dialect():
    dc = _load_dependency("dialect-core")
    return dc.BaseDialect()


def _core_tables(files):
    key = None
    for k in files:
        if str(k).replace(os.sep, "/").replace("\\", "/") == "sources/core.yml":
            key = k
            break
    assert key is not None, "sources/core.yml not exported; got " + repr(sorted(files))
    doc = parse_yaml(files[key])
    assert isinstance(doc, dict), "sources/core.yml did not parse to a mapping"
    sources = doc["sources"]
    core = next(s for s in sources if s["name"] == "core")
    return {t["name"]: t for t in core["tables"]}


def _column(table, name):
    return next(c for c in table["columns"] if c["name"] == name)


# --------------------------------------------------------------------------
# tests
# --------------------------------------------------------------------------

def test_column_and_table_tests_with_dbt_utils():
    files = dbt_exporter.export(_build_manifest(), _dialect(), dbt_utils=True)
    tables = _core_tables(files)

    orders = tables["orders"]
    customer_id = _column(orders, "customer_id")
    assert customer_id.get("data_tests") == [
        "not_null",
        {"relationships": {"arguments": {"to": "source('core', 'customer')", "field": "id"}}},
    ]

    status = _column(orders, "status")
    status_tests = status.get("data_tests") or []
    accepted = [t for t in status_tests if isinstance(t, dict) and "accepted_values" in t]
    assert len(accepted) == 1, repr(status_tests)
    assert accepted[0]["accepted_values"]["arguments"]["values"] == ["new", "paid"]

    line = tables["line"]
    assert line.get("data_tests") == [
        {
            "dbt_utils.unique_combination_of_columns": {
                "arguments": {"combination_of_columns": ["order_id", "line_no"]}
            }
        }
    ]


def test_without_dbt_utils_line_has_no_table_tests():
    files = dbt_exporter.export(_build_manifest(), _dialect(), dbt_utils=False)
    tables = _core_tables(files)

    line = tables["line"]
    assert not line.get("data_tests"), repr(line.get("data_tests"))

    orders = tables["orders"]
    customer_id = _column(orders, "customer_id")
    assert customer_id.get("data_tests") == [
        "not_null",
        {"relationships": {"arguments": {"to": "source('core', 'customer')", "field": "id"}}},
    ]
    status = _column(orders, "status")
    status_tests = status.get("data_tests") or []
    accepted = [t for t in status_tests if isinstance(t, dict) and "accepted_values" in t]
    assert len(accepted) == 1, repr(status_tests)
    assert accepted[0]["accepted_values"]["arguments"]["values"] == ["new", "paid"]