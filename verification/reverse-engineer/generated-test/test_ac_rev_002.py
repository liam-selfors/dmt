# hotdocs-criterion: sha256:30823d651000cdfdc2be7a38f9bd55dc47bcf7dc1d062b3447f6f39030c728de
"""AC-REV-002: foreign keys written by to_model_files.

Given a catalog with core.customer and core.orders whose foreign key
fk_o [customer_id] -> table.core.customer [id] has on_delete cascade, and a
foreign key to table.other.missing, when to_model_files is called, then the
orders entity foreign_keys are fk_o (exactly as specified) and one
referencing ref('missing'); with foreign_key_enforcement "native" each has
"enforcement": "native" as its last key, and with it omitted neither has an
"enforcement" key.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

import reverse_engineer


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML reader (block mappings/sequences, flow collections, scalars)
# ---------------------------------------------------------------------------

def _plain_scalar(text):
    t = text.strip()
    if t in ("", "~", "null", "Null", "NULL"):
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
        if any(c.isdigit() for c in t):
            return float(t)
    except ValueError:
        pass
    return t


def _read_quoted(text, pos):
    q = text[pos]
    i = pos + 1
    if q == "'":
        out = []
        while i < len(text):
            c = text[i]
            if c == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                return "".join(out), i + 1
            out.append(c)
            i += 1
        raise ValueError("unterminated single-quoted scalar: " + repr(text))
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == '"':
            raw = text[pos:i + 1]
            return json.loads(raw), i + 1
        i += 1
    raise ValueError("unterminated double-quoted scalar: " + repr(text))


def _skip_ws(text, i):
    while i < len(text) and text[i] in " \t\n":
        i += 1
    return i


def _parse_flow(text, i):
    i = _skip_ws(text, i)
    c = text[i]
    if c == "[":
        items = []
        i = _skip_ws(text, i + 1)
        if text[i] == "]":
            return items, i + 1
        while True:
            val, i = _parse_flow(text, i)
            items.append(val)
            i = _skip_ws(text, i)
            if text[i] == ",":
                i = _skip_ws(text, i + 1)
                if text[i] == "]":
                    return items, i + 1
                continue
            if text[i] == "]":
                return items, i + 1
            raise ValueError("bad flow sequence: " + repr(text))
    if c == "{":
        result = {}
        i = _skip_ws(text, i + 1)
        if text[i] == "}":
            return result, i + 1
        while True:
            key, i = _parse_flow_scalar(text, i, key_mode=True)
            i = _skip_ws(text, i)
            if text[i] != ":":
                raise ValueError("bad flow mapping: " + repr(text))
            val, i = _parse_flow(text, i + 1)
            result[key] = val
            i = _skip_ws(text, i)
            if text[i] == ",":
                i = _skip_ws(text, i + 1)
                if text[i] == "}":
                    return result, i + 1
                continue
            if text[i] == "}":
                return result, i + 1
            raise ValueError("bad flow mapping: " + repr(text))
    return _parse_flow_scalar(text, i, key_mode=False)


def _parse_flow_scalar(text, i, key_mode):
    i = _skip_ws(text, i)
    if text[i] in "'\"":
        return _read_quoted(text, i)
    start = i
    depth = 0
    while i < len(text):
        c = text[i]
        if c in "([":
            depth += 1
        elif c in ")]" and depth > 0:
            depth -= 1
        elif depth == 0 and c in ",]}":
            break
        elif depth == 0 and key_mode and c == ":":
            break
        elif depth == 0 and c == ":" and i + 1 < len(text) and text[i + 1] == " ":
            break
        i += 1
    return _plain_scalar(text[start:i]), i


def _scalar_or_flow(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{":
        val, end = _parse_flow(t, 0)
        return val
    if t[0] in "'\"":
        val, end = _read_quoted(t, 0)
        return val
    return _plain_scalar(t)


def _split_key(content):
    """Return (key, rest) for a 'key: value' line, or None."""
    i = 0
    if content and content[0] in "'\"":
        key, i = _read_quoted(content, 0)
        rest = content[i:]
        if rest.startswith(":"):
            return key, rest[1:].strip()
        return None
    while i < len(content):
        if content[i] == ":" and (i + 1 == len(content) or content[i + 1] == " "):
            return content[:i].strip(), content[i + 1:].strip()
        i += 1
    return None


def _balanced(text):
    depth = 0
    i = 0
    while i < len(text):
        c = text[i]
        if c in "'\"":
            try:
                _, i = _read_quoted(text, i)
            except ValueError:
                return False
            continue
        if c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        i += 1
    return depth <= 0


def yaml_load(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped == "---":
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append([indent, raw.strip()])
    if not lines:
        return None

    def is_seq_item(content):
        return content == "-" or content.startswith("- ")

    def parse_node(i, ind):
        if is_seq_item(lines[i][1]):
            return parse_seq(i, lines[i][0])
        if _split_key(lines[i][1]) is not None:
            return parse_map(i, lines[i][0])
        return _scalar_or_flow(lines[i][1]), i + 1

    def parse_seq(i, ind):
        items = []
        while i < len(lines) and lines[i][0] == ind and is_seq_item(lines[i][1]):
            content = lines[i][1]
            rest = content[1:].lstrip(" ")
            if not rest:
                if i + 1 < len(lines) and lines[i + 1][0] > ind:
                    val, i = parse_node(i + 1, lines[i + 1][0])
                else:
                    val, i = None, i + 1
            else:
                offset = len(content) - len(rest)
                lines[i] = [ind + offset, rest]
                val, i = parse_node(i, ind + offset)
            items.append(val)
        return items, i

    def parse_map(i, ind):
        result = {}
        while i < len(lines) and lines[i][0] == ind and not is_seq_item(lines[i][1]):
            split = _split_key(lines[i][1])
            if split is None:
                raise ValueError("expected a mapping key: " + repr(lines[i][1]))
            key, rest = split
            i += 1
            if rest == "":
                if i < len(lines) and (
                    lines[i][0] > ind or (lines[i][0] == ind and is_seq_item(lines[i][1]))
                ):
                    val, i = parse_node(i, lines[i][0])
                else:
                    val = None
            else:
                buf = rest
                if buf[0] in "[{":
                    while not _balanced(buf) and i < len(lines):
                        buf = buf + " " + lines[i][1]
                        i += 1
                else:
                    while i < len(lines) and lines[i][0] > ind:
                        buf = buf + " " + lines[i][1]
                        i += 1
                val = _scalar_or_flow(buf)
            result[key] = val
        return result, i

    value, _ = parse_node(0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# Catalog fixture
# ---------------------------------------------------------------------------

def _column(name, type_, nullable):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, primary_key, foreign_keys):
    return {
        "unique_id": "table.core." + name, "resource_type": "table", "package": None,
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys, "checks": [], "indexes": [], "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": None,
    }


def _build_catalog():
    mt = _manifest_types()
    customer = _node(
        "customer",
        [_column("id", "bigint", False), _column("name", "varchar(100)", True)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "orders",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("missing_id", "bigint", True),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
            {
                "name": "fk_o", "columns": ["customer_id"],
                "ref_unique_id": "table.core.customer", "referenced_columns": ["id"],
                "on_delete": "cascade", "on_update": "no_action",
                "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
            },
            {
                "name": "fk_m", "columns": ["missing_id"],
                "ref_unique_id": "table.other.missing", "referenced_columns": ["id"],
                "on_delete": "no_action", "on_update": "no_action",
                "cardinality": "many_to_one", "optional": True, "enforcement": "auto",
            },
        ],
    )
    data = {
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
    return mt.manifest_from_dict(data)


EXPECTED_FK_O = {
    "name": "fk_o",
    "columns": ["customer_id"],
    "references": "ref('customer')",
    "referenced_columns": ["id"],
    "on_delete": "cascade",
}


def _orders_foreign_keys(files):
    assert isinstance(files, dict)
    key = None
    for k in files:
        if k.replace("\\", "/") == "core/orders.yml":
            key = k
    assert key is not None, "no core/orders.yml in " + repr(sorted(files))
    data = yaml_load(files[key])
    assert isinstance(data, dict)
    entities = data.get("entities") or []
    orders = [e for e in entities if isinstance(e, dict) and e.get("name") == "orders"]
    assert len(orders) == 1, "orders entity not found in " + repr(files[key])
    fks = orders[0].get("foreign_keys")
    assert isinstance(fks, list), repr(files[key])
    return fks


def _split_fks(fks):
    assert len(fks) == 2, repr(fks)
    to_customer = [fk for fk in fks if fk.get("references") == "ref('customer')"]
    to_missing = [fk for fk in fks if fk.get("references") == "ref('missing')"]
    assert len(to_customer) == 1, repr(fks)
    assert len(to_missing) == 1, repr(fks)
    return to_customer[0], to_missing[0]


def _check_missing_fk(fk, enforcement):
    assert fk["references"] == "ref('missing')"
    assert fk.get("columns") == ["missing_id"]
    allowed = {"name", "columns", "references", "referenced_columns"}
    if enforcement is not None:
        allowed.add("enforcement")
    assert set(fk.keys()) <= allowed, repr(fk)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_foreign_keys_without_enforcement():
    catalog = _build_catalog()
    files = reverse_engineer.to_model_files(catalog)

    normalized = {k.replace("\\", "/") for k in files}
    assert "core/customer.yml" in normalized
    assert not any("missing" in k for k in normalized), repr(sorted(normalized))

    fks = _orders_foreign_keys(files)
    fk_o, fk_m = _split_fks(fks)

    assert fk_o == EXPECTED_FK_O
    _check_missing_fk(fk_m, None)
    for fk in fks:
        assert "enforcement" not in fk, repr(fk)


def test_foreign_keys_with_native_enforcement():
    catalog = _build_catalog()
    files = reverse_engineer.to_model_files(catalog, foreign_key_enforcement="native")

    normalized = {k.replace("\\", "/") for k in files}
    assert not any("missing" in k for k in normalized), repr(sorted(normalized))

    fks = _orders_foreign_keys(files)
    fk_o, fk_m = _split_fks(fks)

    expected = dict(EXPECTED_FK_O)
    expected["enforcement"] = "native"
    assert fk_o == expected
    _check_missing_fk(fk_m, "native")

    for fk in fks:
        assert fk.get("enforcement") == "native", repr(fk)
        assert list(fk.keys())[-1] == "enforcement", repr(list(fk.keys()))