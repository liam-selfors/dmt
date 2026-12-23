# hotdocs-criterion: sha256:6f216629ce00a6546050b7723c63a0210be75992be0434a33cc1b7254c0ab9b5
"""AC-REV-002: foreign keys are written with ref() targets, non-default
actions, and an optional trailing enforcement key."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import reverse_engineer


# ---------------------------------------------------------------------------
# Dependency loading (manifest-types) by file path
# ---------------------------------------------------------------------------

def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "manifest_from_dict"):
        return existing
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (no third-party packages)
# ---------------------------------------------------------------------------

def _scan_colon(s):
    depth = 0
    quote = None
    i = 0
    while i < len(s):
        c = s[i]
        if quote:
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                if quote == "'" and i + 1 < len(s) and s[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        elif c in "'\"":
            quote = c
        elif c in "[{(":
            depth += 1
        elif c in "]})":
            depth -= 1
        elif c == ":" and depth == 0 and (i + 1 == len(s) or s[i + 1] == " "):
            return i
        i += 1
    return -1


def _balance(s):
    depth = 0
    quote = None
    i = 0
    while i < len(s):
        c = s[i]
        if quote:
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                if quote == "'" and i + 1 < len(s) and s[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        elif c in "'\"":
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        i += 1
    return depth


def _plain(t):
    t = t.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?[0-9]+", t):
        return int(t)
    if re.fullmatch(r"[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?", t):
        return float(t)
    return t


def _quoted(s, i):
    q = s[i]
    j = i + 1
    if q == "'":
        out = []
        while j < len(s):
            if s[j] == "'":
                if j + 1 < len(s) and s[j + 1] == "'":
                    out.append("'")
                    j += 2
                    continue
                return "".join(out), j + 1
            out.append(s[j])
            j += 1
        raise ValueError("unterminated single-quoted scalar: " + repr(s))
    while j < len(s):
        if s[j] == "\\":
            j += 2
            continue
        if s[j] == '"':
            raw = s[i:j + 1]
            try:
                return json.loads(raw), j + 1
            except ValueError:
                return raw[1:-1], j + 1
        j += 1
    raise ValueError("unterminated double-quoted scalar: " + repr(s))


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _flow(s, i, in_map_key=False):
    i = _skip_ws(s, i)
    c = s[i]
    if c == "[":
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
    if c == "{":
        i += 1
        out = {}
        while True:
            i = _skip_ws(s, i)
            if s[i] == "}":
                return out, i + 1
            k, i = _flow(s, i, in_map_key=True)
            i = _skip_ws(s, i)
            if i < len(s) and s[i] == ":":
                i += 1
                v, i = _flow(s, i)
            else:
                v = None
            out[k] = v
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
    if c in "'\"":
        return _quoted(s, i)
    j = i
    paren = 0
    while j < len(s):
        ch = s[j]
        if ch == "(":
            paren += 1
        elif ch == ")":
            paren -= 1
        elif paren == 0 and ch in ",]}":
            break
        elif paren == 0 and in_map_key and ch == ":" and (
            j + 1 == len(s) or s[j + 1] in " ,}"
        ):
            break
        j += 1
    text = s[i:j].strip()
    return (text if in_map_key else _plain(text)), j


def _scalar(text):
    text = text.strip()
    if not text:
        return None
    if text[0] in "[{":
        v, _ = _flow(text, 0)
        return v
    if text[0] in "'\"":
        v, _ = _quoted(text, 0)
        return v
    if " #" in text:
        text = text.split(" #", 1)[0]
    return _plain(text)


def _key(text):
    text = text.strip()
    if text and text[0] in "'\"":
        v, _ = _quoted(text, 0)
        return v
    return text


def _is_seq_item(text):
    return text == "-" or text.startswith("- ")


def _parse_node(lines, i, indent):
    text = lines[i][1]
    if _is_seq_item(text):
        return _parse_seq(lines, i, indent)
    if text[0] not in "[{'\"" and _scan_colon(text) >= 0:
        return _parse_map(lines, i, indent)
    if text[0] in "'\"" and _scan_colon(text) >= 0:
        return _parse_map(lines, i, indent)
    return _scalar(text), i + 1


def _parse_seq(lines, i, indent):
    out = []
    n = len(lines)
    while i < n and lines[i][0] == indent and _is_seq_item(lines[i][1]):
        rest = lines[i][1][1:]
        stripped = rest.lstrip()
        if not stripped:
            i += 1
            if i < n and lines[i][0] > indent:
                v, i = _parse_node(lines, i, lines[i][0])
            else:
                v = None
        else:
            new_indent = indent + 1 + (len(rest) - len(stripped))
            lines[i] = [new_indent, stripped]
            v, i = _parse_node(lines, i, new_indent)
        out.append(v)
    return out, i


def _parse_map(lines, i, indent):
    out = {}
    n = len(lines)
    while i < n and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
        t = lines[i][1]
        k = _scan_colon(t)
        if k < 0:
            raise ValueError("expected a mapping key: " + repr(t))
        key = _key(t[:k])
        rest = t[k + 1:].strip()
        i += 1
        if rest in ("|", "|-", "|+", ">", ">-", ">+"):
            parts = []
            while i < n and lines[i][0] > indent:
                parts.append(lines[i][1])
                i += 1
            joiner = "\n" if rest.startswith("|") else " "
            v = joiner.join(parts)
        elif rest == "":
            if i < n and lines[i][0] > indent:
                v, i = _parse_node(lines, i, lines[i][0])
            elif i < n and lines[i][0] == indent and _is_seq_item(lines[i][1]):
                v, i = _parse_seq(lines, i, indent)
            else:
                v = None
        else:
            v = _scalar(rest)
        out[key] = v
    return out, i


def parse_yaml(text):
    raw = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        raw.append([len(line) - len(line.lstrip(" ")), line.strip()])
    lines = []
    k = 0
    while k < len(raw):
        indent, t = raw[k]
        k += 1
        while _balance(t) > 0 and k < len(raw):
            t = t + " " + raw[k][1]
            k += 1
        lines.append([indent, t])
    if not lines:
        return None
    value, _ = _parse_node(lines, 0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

def _column(name, type_, nullable):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, schema, columns, primary_key, foreign_keys):
    return {
        "unique_id": "table." + schema + "." + name,
        "resource_type": "table", "package": None, "name": name,
        "database": None, "schema": schema, "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": columns, "primary_key": primary_key,
        "unique_keys": [], "foreign_keys": foreign_keys, "checks": [],
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": None,
    }


def _catalog():
    mt = _manifest_types()
    customer = _node(
        "customer", "core",
        [_column("id", "bigint", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "orders", "core",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("missing_id", "bigint", True),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
            {
                "name": "fk_o", "columns": ["customer_id"],
                "ref_unique_id": "table.core.customer",
                "referenced_columns": ["id"],
                "on_delete": "cascade", "on_update": "no_action",
                "cardinality": "many_to_one", "optional": False,
                "enforcement": "auto",
            },
            {
                "name": "fk_o_missing", "columns": ["missing_id"],
                "ref_unique_id": "table.other.missing",
                "referenced_columns": ["id"],
                "on_delete": "no_action", "on_update": "no_action",
                "cardinality": "many_to_one", "optional": True,
                "enforcement": "auto",
            },
        ],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.customer": customer,
            "table.core.orders": orders,
        },
    }
    return mt.manifest_from_dict(d)


def _orders_fks(files):
    norm = {str(k).replace("\\", "/"): v for k, v in files.items()}
    assert "core/orders.yml" in norm, sorted(norm)
    doc = parse_yaml(norm["core/orders.yml"])
    entities = doc["entities"]
    orders = [e for e in entities if e.get("name") == "orders"]
    assert len(orders) == 1, entities
    return orders[0]["foreign_keys"]


EXPECTED_FK_O = {
    "name": "fk_o",
    "columns": ["customer_id"],
    "references": "ref('customer')",
    "referenced_columns": ["id"],
    "on_delete": "cascade",
}


def _split(fks):
    assert len(fks) == 2, fks
    known = [fk for fk in fks if fk.get("references") == "ref('customer')"]
    missing = [fk for fk in fks if fk.get("references") == "ref('missing')"]
    assert len(known) == 1, fks
    assert len(missing) == 1, fks
    return known[0], missing[0]


def test_foreign_keys_written_without_enforcement_when_omitted():
    files = reverse_engineer.to_model_files(_catalog())
    fks = _orders_fks(files)
    fk_o, fk_missing = _split(fks)
    assert fk_o == EXPECTED_FK_O
    assert fk_missing["references"] == "ref('missing')"
    assert "enforcement" not in fk_o
    assert "enforcement" not in fk_missing


def test_foreign_keys_get_native_enforcement_last_when_given():
    files = reverse_engineer.to_model_files(
        _catalog(), foreign_key_enforcement="native"
    )
    fks = _orders_fks(files)
    fk_o, fk_missing = _split(fks)

    expected = dict(EXPECTED_FK_O)
    expected["enforcement"] = "native"
    assert fk_o == expected
    assert list(fk_o.keys())[-1] == "enforcement"

    assert fk_missing["references"] == "ref('missing')"
    assert fk_missing.get("enforcement") == "native"
    assert list(fk_missing.keys())[-1] == "enforcement"