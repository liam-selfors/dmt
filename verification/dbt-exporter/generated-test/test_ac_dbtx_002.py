# hotdocs-criterion: sha256:e2073a25e915cf408063e34492ac0e81de2fdf16aa3c0565509aceacaa063b94
import importlib.util
import json
import re
import sys
from pathlib import Path

import dbt_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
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


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (no third-party packages)
# ---------------------------------------------------------------------------

def _depth(s):
    depth = 0
    quote = None
    j = 0
    while j < len(s):
        c = s[j]
        if quote == "'":
            if c == "'":
                if j + 1 < len(s) and s[j + 1] == "'":
                    j += 1
                else:
                    quote = None
        elif quote == '"':
            if c == "\\":
                j += 1
            elif c == '"':
                quote = None
        else:
            if c in "'\"":
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
        j += 1
    return depth


def _plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.match(r"^[-+]?[0-9]+$", s):
        return int(s)
    if re.match(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$", s):
        return float(s)
    return s


def _skip_ws(s, pos):
    while pos < len(s) and s[pos] in " \t":
        pos += 1
    return pos


def _quoted(s, pos):
    q = s[pos]
    if q == "'":
        out = []
        j = pos + 1
        while j < len(s):
            if s[j] == "'":
                if j + 1 < len(s) and s[j + 1] == "'":
                    out.append("'")
                    j += 2
                    continue
                return "".join(out), j + 1
            out.append(s[j])
            j += 1
        raise ValueError("unterminated quote")
    j = pos + 1
    while j < len(s):
        if s[j] == "\\":
            j += 2
            continue
        if s[j] == '"':
            return json.loads(s[pos:j + 1]), j + 1
        j += 1
    raise ValueError("unterminated quote")


def _flow(s, pos, key=False):
    pos = _skip_ws(s, pos)
    c = s[pos]
    if c == "[":
        pos += 1
        items = []
        while True:
            pos = _skip_ws(s, pos)
            if s[pos] == "]":
                return items, pos + 1
            v, pos = _flow(s, pos)
            pos = _skip_ws(s, pos)
            items.append(v)
            if s[pos] == ",":
                pos += 1
        
    if c == "{":
        pos += 1
        result = {}
        while True:
            pos = _skip_ws(s, pos)
            if s[pos] == "}":
                return result, pos + 1
            k, pos = _flow(s, pos, key=True)
            pos = _skip_ws(s, pos)
            if s[pos] == ":":
                pos += 1
                v, pos = _flow(s, pos)
            else:
                v = None
            result[k] = v
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos += 1
    if c in "'\"":
        return _quoted(s, pos)
    start = pos
    while pos < len(s):
        ch = s[pos]
        if ch in ",]}":
            break
        if key and ch == ":" and (pos + 1 >= len(s) or s[pos + 1] in " ,]}"):
            break
        pos += 1
    return _plain(s[start:pos]), pos


def _scalar(s):
    s = s.strip()
    if s and s[0] in "[{'\"":
        v, _ = _flow(s, 0)
        return v
    return _plain(s)


def _split_key(s):
    if not s or s[0] in "[{":
        return None
    quote = None
    depth = 0
    j = 0
    while j < len(s):
        c = s[j]
        if quote == "'":
            if c == "'":
                if j + 1 < len(s) and s[j + 1] == "'":
                    j += 1
                else:
                    quote = None
        elif quote == '"':
            if c == "\\":
                j += 1
            elif c == '"':
                quote = None
        else:
            if c in "'\"":
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
            elif c == ":" and depth == 0 and (j + 1 == len(s) or s[j + 1] == " "):
                raw_key = s[:j].strip()
                key = _scalar(raw_key) if raw_key[:1] in "'\"" else raw_key
                return key, s[j + 1:].strip()
        j += 1
    return None


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _block(items, i, indent):
    if _is_seq(items[i][1]):
        return _seq(items, i, indent)
    return _mapping(items, i, indent)


def _seq(items, i, indent):
    result = []
    while i < len(items) and items[i][0] == indent and _is_seq(items[i][1]):
        line = items[i][1]
        content = line[1:].lstrip(" ")
        if not content:
            i += 1
            if i < len(items) and items[i][0] > indent:
                v, i = _block(items, i, items[i][0])
            else:
                v = None
            result.append(v)
            continue
        sub_indent = indent + (len(line) - len(content))
        if _is_seq(content):
            items[i] = (sub_indent, content)
            v, i = _seq(items, i, sub_indent)
        elif _split_key(content) is not None:
            items[i] = (sub_indent, content)
            v, i = _mapping(items, i, sub_indent)
        else:
            v = _scalar(content)
            i += 1
        result.append(v)
    return result, i


def _mapping(items, i, indent):
    result = {}
    while i < len(items) and items[i][0] == indent and not _is_seq(items[i][1]):
        kv = _split_key(items[i][1])
        if kv is None:
            raise ValueError("cannot parse YAML line: " + repr(items[i][1]))
        key, rest = kv
        i += 1
        if rest == "":
            if i < len(items) and (
                items[i][0] > indent or (items[i][0] == indent and _is_seq(items[i][1]))
            ):
                v, i = _block(items, i, items[i][0])
            else:
                v = None
        else:
            v = _scalar(rest)
        result[key] = v
    return result, i


def parse_yaml(text):
    try:
        return json.loads(text)
    except ValueError:
        pass
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        lines.append(raw.rstrip())
    items = []
    i = 0
    while i < len(lines):
        line = lines[i]
        while _depth(line) > 0 and i + 1 < len(lines):
            i += 1
            line = line + " " + lines[i].strip()
        items.append((len(line) - len(line.lstrip(" ")), line.strip()))
        i += 1
    if not items:
        return None
    value, _ = _block(items, 0, items[0][0])
    return value


# ---------------------------------------------------------------------------
# Fixture manifest
# ---------------------------------------------------------------------------

def _col(name, type_, nullable, accepted_values=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": accepted_values, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, primary_key, foreign_keys=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys or [], "checks": [], "indexes": [], "physical": {},
        "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest(manifest_types):
    customer = _node(
        "customer",
        [_col("id", "bigint", False), _col("name", "string", True)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node(
        "orders",
        [
            _col("order_id", "bigint", False),
            _col("customer_id", "bigint", False),
            _col("status", "string", True, ["new", "paid"]),
        ],
        {"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        [{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
    )
    line = _node(
        "line",
        [
            _col("order_id", "bigint", False),
            _col("line_no", "integer", False),
            _col("qty", "integer", True),
        ],
        {"name": "pk_line", "columns": ["order_id", "line_no"], "enforcement": "auto"},
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "entity.shop.line": line,
        },
    }
    return manifest_types.manifest_from_dict(d)


def _tables(files):
    path = "sources/core.yml"
    assert path in files, sorted(files)
    doc = parse_yaml(files[path])
    sources = doc["sources"]
    core = next(s for s in sources if s["name"] == "core")
    return {t["name"]: t for t in core["tables"]}


def _column(table, name):
    return next(c for c in table["columns"] if c["name"] == name)


def test_ac_dbtx_002_column_and_table_tests():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")
    manifest = _build_manifest(manifest_types)

    files = dbt_exporter.export(manifest, dialect_core.BaseDialect())
    tables = _tables(files)

    orders = tables["orders"]
    assert _column(orders, "customer_id").get("data_tests") == [
        "not_null",
        {"relationships": {"arguments": {"to": "source('core', 'customer')", "field": "id"}}},
    ]

    status_tests = _column(orders, "status").get("data_tests") or []
    accepted = [
        t for t in status_tests if isinstance(t, dict) and "accepted_values" in t
    ]
    assert len(accepted) == 1, status_tests
    assert accepted[0]["accepted_values"]["arguments"]["values"] == ["new", "paid"]

    line = tables["line"]
    assert line.get("data_tests") == [
        {"dbt_utils.unique_combination_of_columns": {
            "arguments": {"combination_of_columns": ["order_id", "line_no"]}}}
    ]


def test_ac_dbtx_002_without_dbt_utils_no_table_tests():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")
    manifest = _build_manifest(manifest_types)

    files = dbt_exporter.export(manifest, dialect_core.BaseDialect(), dbt_utils=False)
    tables = _tables(files)

    line = tables["line"]
    assert not line.get("data_tests"), line.get("data_tests")

    orders = tables["orders"]
    assert _column(orders, "customer_id").get("data_tests") == [
        "not_null",
        {"relationships": {"arguments": {"to": "source('core', 'customer')", "field": "id"}}},
    ]