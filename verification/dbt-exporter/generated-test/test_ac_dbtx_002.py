# hotdocs-criterion: sha256:e9ec5e12a02b91fb17c71ddbb0a3b234ee9df4be5d44210b914c915f93115f65
import importlib.util
import json
import sys
from pathlib import Path

import dbt_exporter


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
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Minimal YAML reader (no third-party packages)
# ---------------------------------------------------------------------------

def _parse_quoted(s, pos):
    q = s[pos]
    if q == '"':
        i = pos + 1
        while i < len(s):
            if s[i] == "\\":
                i += 2
                continue
            if s[i] == '"':
                return json.loads(s[pos:i + 1]), i + 1
            i += 1
        raise ValueError("unterminated string: " + s)
    i = pos + 1
    out = []
    while i < len(s):
        if s[i] == "'":
            if i + 1 < len(s) and s[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            return "".join(out), i + 1
        out.append(s[i])
        i += 1
    raise ValueError("unterminated string: " + s)


def _plain(text):
    t = text.strip()
    if t in ("null", "~", "Null", "NULL", ""):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        pass
    return t


def _skip_ws(s, pos):
    while pos < len(s) and s[pos] in " \t":
        pos += 1
    return pos


def _flow_value(s, pos, stops):
    pos = _skip_ws(s, pos)
    if pos >= len(s):
        return None, pos
    c = s[pos]
    if c == "[":
        pos += 1
        items = []
        pos = _skip_ws(s, pos)
        if s[pos] == "]":
            return items, pos + 1
        while True:
            v, pos = _flow_value(s, pos, ",]")
            items.append(v)
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos += 1
                pos = _skip_ws(s, pos)
                if s[pos] == "]":
                    return items, pos + 1
                continue
            if s[pos] == "]":
                return items, pos + 1
            raise ValueError("bad flow sequence: " + s)
    if c == "{":
        pos += 1
        d = {}
        pos = _skip_ws(s, pos)
        if s[pos] == "}":
            return d, pos + 1
        while True:
            pos = _skip_ws(s, pos)
            if s[pos] in "'\"":
                k, pos = _parse_quoted(s, pos)
            else:
                start = pos
                while pos < len(s) and s[pos] != ":":
                    pos += 1
                k = s[start:pos].strip()
            pos = _skip_ws(s, pos)
            if s[pos] != ":":
                raise ValueError("bad flow mapping: " + s)
            pos += 1
            v, pos = _flow_value(s, pos, ",}")
            d[k] = v
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos += 1
                pos = _skip_ws(s, pos)
                if s[pos] == "}":
                    return d, pos + 1
                continue
            if s[pos] == "}":
                return d, pos + 1
            raise ValueError("bad flow mapping: " + s)
    if c in "'\"":
        return _parse_quoted(s, pos)
    start = pos
    while pos < len(s) and s[pos] not in stops:
        pos += 1
    return _plain(s[start:pos]), pos


def _scalar(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{'\"":
        v, _ = _flow_value(t, 0, "")
        return v
    return _plain(t)


def _split_key(content):
    if not content or content[0] in "[{":
        return None
    if content[0] in "'\"":
        k, pos = _parse_quoted(content, 0)
        pos = _skip_ws(content, pos)
        if pos < len(content) and content[pos] == ":" and (
            pos + 1 == len(content) or content[pos + 1] == " "
        ):
            return k, content[pos + 1:].strip()
        return None
    i = 0
    while i < len(content):
        if content[i] == ":" and (i + 1 == len(content) or content[i + 1] == " "):
            return content[:i].strip(), content[i + 1:].strip()
        i += 1
    return None


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _parse_block(lines, i, indent):
    if _is_seq(lines[i][1]):
        return _parse_seq(lines, i, indent)
    if _split_key(lines[i][1]) is not None:
        return _parse_map(lines, i, indent)
    return _scalar(lines[i][1]), i + 1


def _parse_seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq(lines[i][1]):
        content = lines[i][1]
        if content == "-":
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                v, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                v, i = None, i + 1
            items.append(v)
            continue
        rest = content[1:].lstrip()
        new_indent = indent + (len(content) - len(rest))
        lines[i] = (new_indent, rest)
        v, i = _parse_block(lines, i, new_indent)
        items.append(v)
    return items, i


def _parse_map(lines, i, indent):
    d = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq(lines[i][1]):
        kv = _split_key(lines[i][1])
        if kv is None:
            raise ValueError("expected mapping key: " + lines[i][1])
        key, rest = kv
        if rest:
            d[key] = _scalar(rest)
            i += 1
            continue
        if i + 1 < len(lines) and (
            lines[i + 1][0] > indent
            or (lines[i + 1][0] == indent and _is_seq(lines[i + 1][1]))
        ):
            d[key], i = _parse_block(lines, i + 1, lines[i + 1][0])
        else:
            d[key] = None
            i += 1
    return d, i


def parse_yaml(text):
    try:
        return json.loads(text)
    except ValueError:
        pass
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped == "---":
            continue
        lines.append((len(raw) - len(raw.lstrip(" ")), raw.strip()))
    if not lines:
        return None
    v, _ = _parse_block(lines, 0, lines[0][0])
    return v


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

def _col(name, type_, nullable=True, accepted=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": accepted, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, pk=None, fks=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": "core",
        "source_name": None, "description": "", "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": pk, "unique_keys": [], "foreign_keys": fks or [],
        "checks": [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    mt = _load_dep("manifest-types")
    customer = _node(
        "customer",
        [_col("id", "bigint", False), _col("name", "string")],
        pk={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node(
        "orders",
        [
            _col("order_id", "bigint", False),
            _col("customer_id", "bigint", False),
            _col("status", "string", True, ["new", "paid"]),
        ],
        pk={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        fks=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
    )
    line = _node(
        "line",
        [_col("order_id", "bigint", False), _col("line_no", "integer", False)],
        pk={"name": "pk_line", "columns": ["order_id", "line_no"], "enforcement": "auto"},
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
    dc = _load_dep("dialect-core")
    return dc.BaseDialect()


def _tables(files):
    assert "sources/core.yml" in files, sorted(files)
    doc = parse_yaml(files["sources/core.yml"])
    sources = [s for s in doc["sources"] if s["name"] == "core"]
    assert len(sources) == 1
    return {t["name"]: t for t in sources[0]["tables"]}


def _column(table, name):
    return next(c for c in table["columns"] if c["name"] == name)


def test_ac_dbtx_002_with_dbt_utils():
    files = dbt_exporter.export(_manifest(), _dialect(), dbt_utils=True)
    tables = _tables(files)

    cust_id = _column(tables["orders"], "customer_id")
    assert cust_id.get("data_tests") == [
        "not_null",
        {"relationships": {"arguments": {"to": "source('core', 'customer')", "field": "id"}}},
    ]

    status = _column(tables["orders"], "status")
    accepted = [
        t for t in (status.get("data_tests") or [])
        if isinstance(t, dict) and "accepted_values" in t
    ]
    assert len(accepted) == 1
    assert accepted[0]["accepted_values"]["arguments"]["values"] == ["new", "paid"]

    line = tables["line"]
    assert line.get("data_tests") == [
        {"dbt_utils.unique_combination_of_columns": {
            "arguments": {"combination_of_columns": ["order_id", "line_no"]}}},
    ]


def test_ac_dbtx_002_without_dbt_utils():
    files = dbt_exporter.export(_manifest(), _dialect(), dbt_utils=False)
    tables = _tables(files)

    cust_id = _column(tables["orders"], "customer_id")
    assert cust_id.get("data_tests") == [
        "not_null",
        {"relationships": {"arguments": {"to": "source('core', 'customer')", "field": "id"}}},
    ]

    status = _column(tables["orders"], "status")
    accepted = [
        t for t in (status.get("data_tests") or [])
        if isinstance(t, dict) and "accepted_values" in t
    ]
    assert len(accepted) == 1
    assert accepted[0]["accepted_values"]["arguments"]["values"] == ["new", "paid"]

    line = tables["line"]
    assert not line.get("data_tests")