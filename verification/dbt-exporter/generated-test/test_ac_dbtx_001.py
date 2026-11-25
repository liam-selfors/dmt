# hotdocs-criterion: sha256:b87f1917dc21ad74b845ee061ad8d2debb9f165d0161776779acc7831a5b5ce0
import importlib.util
import os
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
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


# ---------------------------------------------------------------------------
# Minimal YAML reader (no third-party packages)
# ---------------------------------------------------------------------------

def _strip_comment(text):
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if c in "'\"" and (i == 0 or text[i - 1] in " \t[{,:-"):
                quote = c
            elif c == "#" and (i == 0 or text[i - 1] in " \t"):
                return text[:i].rstrip()
        i += 1
    return text.rstrip()


def _resolve_plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?[0-9]+", s):
        return int(s)
    if re.fullmatch(r"[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?", s):
        return float(s)
    return s


def _parse_quoted(s, p):
    q = s[p]
    p += 1
    out = []
    while p < len(s):
        c = s[p]
        if q == "'":
            if c == "'":
                if p + 1 < len(s) and s[p + 1] == "'":
                    out.append("'")
                    p += 2
                    continue
                return "".join(out), p + 1
            out.append(c)
            p += 1
        else:
            if c == "\\" and p + 1 < len(s):
                n = s[p + 1]
                out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}.get(n, n))
                p += 2
                continue
            if c == '"':
                return "".join(out), p + 1
            out.append(c)
            p += 1
    raise ValueError("unterminated quoted scalar: " + repr(s))


def _skip_ws(s, p):
    while p < len(s) and s[p] in " \t\n":
        p += 1
    return p


def _parse_flow(s, p):
    p = _skip_ws(s, p)
    c = s[p]
    if c == "[":
        p += 1
        items = []
        while True:
            p = _skip_ws(s, p)
            if s[p] == "]":
                return items, p + 1
            v, p = _parse_flow(s, p)
            items.append(v)
            p = _skip_ws(s, p)
            if s[p] == ",":
                p += 1
    if c == "{":
        p += 1
        d = {}
        while True:
            p = _skip_ws(s, p)
            if s[p] == "}":
                return d, p + 1
            k, p = _parse_flow(s, p)
            p = _skip_ws(s, p)
            if p < len(s) and s[p] == ":":
                p += 1
                p = _skip_ws(s, p)
                if s[p] in ",}":
                    v = None
                else:
                    v, p = _parse_flow(s, p)
            else:
                v = None
            d[k] = v
            p = _skip_ws(s, p)
            if s[p] == ",":
                p += 1
    if c in "'\"":
        return _parse_quoted(s, p)
    start = p
    while p < len(s):
        ch = s[p]
        if ch in ",[]{}":
            break
        if ch == ":" and (p + 1 >= len(s) or s[p + 1] in " \t,[]{}"):
            break
        p += 1
    return _resolve_plain(s[start:p]), p


def _bracket_balance(text):
    depth = 0
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if c in "'\"":
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
        i += 1
    return depth


def _find_map_colon(text):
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
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if c in "'\"" and i == 0:
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
            elif c == ":" and depth == 0 and (i + 1 == len(text) or text[i + 1] in " \t"):
                return i
        i += 1
    return -1


def _is_seq_item(text):
    return text == "-" or text.startswith("- ")


def _parse_inline_value(lines, i, val):
    # val is the text after "key: " (or the whole of a scalar sequence item)
    if val[:1] in "[{":
        while _bracket_balance(val) > 0 and i + 1 < len(lines):
            i += 1
            val = val + " " + lines[i][1]
        v, _ = _parse_flow(val, 0)
        return v, i + 1
    if val[:1] in "'\"":
        v, _ = _parse_quoted(val, 0)
        return v, i + 1
    return _resolve_plain(val), i + 1


def _parse_block(lines, i, indent):
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, indent)
    return _parse_map(lines, i, indent)


def _parse_seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
        text = lines[i][1]
        rest = text[1:].lstrip()
        if rest == "":
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                v, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                v, i = None, i + 1
            items.append(v)
            continue
        new_indent = indent + (len(text) - len(rest))
        if rest[:1] not in "[{'\"" and (_find_map_colon(rest) >= 0 or _is_seq_item(rest)):
            lines[i] = (new_indent, rest)
            v, i = _parse_block(lines, i, new_indent)
        else:
            v, i = _parse_inline_value(lines, i, rest)
        items.append(v)
    return items, i


def _parse_map(lines, i, indent):
    d = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
        text = lines[i][1]
        pos = _find_map_colon(text)
        if pos < 0:
            raise ValueError("not a mapping line: " + repr(text))
        raw_key = text[:pos].strip()
        if raw_key[:1] in "'\"":
            key, _ = _parse_quoted(raw_key, 0)
        else:
            key = raw_key
        val = text[pos + 1:].strip()
        if val == "":
            if i + 1 < len(lines) and (
                lines[i + 1][0] > indent
                or (lines[i + 1][0] == indent and _is_seq_item(lines[i + 1][1]))
            ):
                v, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                v, i = None, i + 1
        else:
            v, i = _parse_inline_value(lines, i, val)
        d[key] = v
    return d, i


def load_yaml(text):
    lines = []
    for raw in text.splitlines():
        if raw.strip() in ("---", "...") or raw.strip().startswith("#"):
            continue
        stripped = _strip_comment(raw)
        if stripped.strip() == "":
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append((indent, stripped.strip()))
    if not lines:
        return None
    if lines[0][1][:1] in "[{":
        v, _ = _parse_flow(" ".join(t for _, t in lines), 0)
        return v
    v, _ = _parse_block(lines, 0, lines[0][0])
    return v


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

def _column(name, type_, nullable=True, description="", classification=None,
            accepted_values=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": description,
        "classification": classification, "tags": [],
        "accepted_values": accepted_values, "meta": {}, "renamed_from": None,
    }


def _node(name, description, tags, columns, primary_key, unique_keys, foreign_keys):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": "core",
        "source_name": None, "description": description, "subject_area": None,
        "tags": tags, "owner": None, "meta": {}, "columns": columns,
        "primary_key": primary_key, "unique_keys": unique_keys,
        "foreign_keys": foreign_keys, "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest(manifest_types):
    customer = _node(
        "customer", "Customers", ["crm"],
        [
            _column("id", "bigint", nullable=False),
            _column("email", "string(320)", nullable=False, classification="pii"),
        ],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [{"name": "uk_customer_email", "columns": ["email"], "enforcement": "auto"}],
        [],
    )
    orders = _node(
        "orders", "", [],
        [
            _column("id", "bigint", nullable=False),
            _column("customer_id", "bigint", nullable=False),
            _column("status", "string", accepted_values=["new", "paid"]),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [],
        [{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return manifest_types.manifest_from_dict(d)


def test_ac_dbtx_001_sources_yaml_for_core_schema():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    manifest = _build_manifest(manifest_types)
    dialect = dialect_core.BaseDialect()

    files = dbt_exporter.export(manifest, dialect)

    assert isinstance(files, dict)
    assert "sources/core.yml" in files, sorted(files)

    doc = load_yaml(files["sources/core.yml"])
    assert isinstance(doc, dict)
    sources = doc["sources"]
    core = [s for s in sources if s.get("name") == "core"]
    assert len(core) == 1, sources
    source = core[0]

    tables = source["tables"]
    customer = [t for t in tables if t.get("name") == "customer"]
    assert len(customer) == 1, tables
    customer = customer[0]

    assert customer["description"] == "Customers"
    assert customer["tags"] == ["crm"]
    assert customer["meta"]["dmt"]["unique_id"] == "entity.shop.customer"

    columns = {c["name"]: c for c in customer["columns"]}
    id_col = columns["id"]
    assert id_col["data_type"] == "BIGINT"
    assert id_col["data_tests"] == ["not_null", "unique"]

    email_col = columns["email"]
    assert email_col["meta"]["dmt"]["classification"] == "pii"