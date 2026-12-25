# hotdocs-criterion: sha256:03d6b39364a512a193e31f5994905df7ca29ac515dcf9b7204c5ba6235242549
"""AC-REV-002: foreign keys are written with ref('<target name>'), their
referential actions when not no_action, and `enforcement` last when
foreign_key_enforcement is given; a foreign key to a table missing from the
catalog is still written with the target's table name."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

import reverse_engineer


# ---------------------------------------------------------------------------
# Loading the manifest-types dependency (shared copy)
# ---------------------------------------------------------------------------

def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Minimal YAML reader (block mappings/sequences, flow collections, scalars)
# ---------------------------------------------------------------------------

def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _prepare(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, raw.strip()))
    return lines


def _split_key(s):
    if not s or s[0] in "[{":
        return None
    if s[0] in "\"'":
        q = s[0]
        j = 1
        while j < len(s):
            if s[j] == "\\" and q == '"':
                j += 2
                continue
            if s[j] == q:
                if q == "'" and j + 1 < len(s) and s[j + 1] == "'":
                    j += 2
                    continue
                break
            j += 1
        key_text = s[: j + 1]
        tail = s[j + 1:]
        if tail == ":" or tail.startswith(": "):
            return _scalar(key_text), tail[1:].strip()
        return None
    idx = s.find(": ")
    if idx == -1:
        if s.endswith(":"):
            return s[:-1].strip(), ""
        return None
    return s[:idx].strip(), s[idx + 2:].strip()


def _plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?[0-9]+", s):
        return int(s)
    return s


def _flow(s, i):
    while i < len(s) and s[i] == " ":
        i += 1
    c = s[i]
    if c == "[":
        out = []
        i += 1
        while True:
            while i < len(s) and s[i] == " ":
                i += 1
            if s[i] == "]":
                return out, i + 1
            v, i = _flow(s, i)
            out.append(v)
            while i < len(s) and s[i] == " ":
                i += 1
            if s[i] == ",":
                i += 1
    if c == "{":
        out = {}
        i += 1
        while True:
            while i < len(s) and s[i] == " ":
                i += 1
            if s[i] == "}":
                return out, i + 1
            k, i = _flow(s, i)
            while i < len(s) and s[i] == " ":
                i += 1
            if s[i] == ":":
                i += 1
            v, i = _flow(s, i)
            out[k] = v
            while i < len(s) and s[i] == " ":
                i += 1
            if s[i] == ",":
                i += 1
    if c == '"':
        j = i + 1
        while s[j] != '"':
            if s[j] == "\\":
                j += 1
            j += 1
        return json.loads(s[i: j + 1]), j + 1
    if c == "'":
        j = i + 1
        buf = []
        while True:
            if s[j] == "'":
                if j + 1 < len(s) and s[j + 1] == "'":
                    buf.append("'")
                    j += 2
                    continue
                break
            buf.append(s[j])
            j += 1
        return "".join(buf), j + 1
    j = i
    depth = 0
    while j < len(s):
        ch = s[j]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0 and ch in ",]}":
            break
        elif depth == 0 and ch == ":" and (j + 1 >= len(s) or s[j + 1] == " "):
            break
        j += 1
    return _plain(s[i:j]), j


def _scalar(s):
    s = s.strip()
    if not s:
        return None
    if s[0] in "[{\"'":
        v, _ = _flow(s, 0)
        return v
    return _plain(s)


def _parse_block(lines, i, ind):
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, ind)
    return _parse_map(lines, i, ind)


def _parse_seq(lines, i, ind):
    out = []
    while i < len(lines) and lines[i][0] == ind and _is_seq_item(lines[i][1]):
        c = lines[i][1]
        rest = c[1:].lstrip()
        col = ind + (len(c) - len(rest))
        if rest == "":
            i += 1
            if i < len(lines) and lines[i][0] > ind:
                v, i = _parse_block(lines, i, lines[i][0])
            else:
                v = None
        elif _is_seq_item(rest):
            lines[i] = (col, rest)
            v, i = _parse_seq(lines, i, col)
        elif _split_key(rest) is not None:
            lines[i] = (col, rest)
            v, i = _parse_map(lines, i, col)
        else:
            v = _scalar(rest)
            i += 1
        out.append(v)
    return out, i


def _parse_map(lines, i, ind):
    out = {}
    while i < len(lines) and lines[i][0] == ind and not _is_seq_item(lines[i][1]):
        kv = _split_key(lines[i][1])
        assert kv is not None, "unparseable YAML line: " + repr(lines[i][1])
        k, rest = kv
        i += 1
        if rest == "":
            if i < len(lines) and (
                lines[i][0] > ind or (lines[i][0] == ind and _is_seq_item(lines[i][1]))
            ):
                v, i = _parse_block(lines, i, lines[i][0])
            else:
                v = None
        else:
            v = _scalar(rest)
        out[k] = v
    return out, i


def parse_yaml(text):
    if isinstance(text, bytes):
        text = text.decode("utf-8")
    lines = _prepare(text)
    if not lines:
        return None
    value, _ = _parse_block(lines, 0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# Catalog fixture
# ---------------------------------------------------------------------------

def _column(name, nullable=False):
    return {
        "name": name, "type": "bigint", "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _fk(name, columns, ref_unique_id, referenced_columns, on_delete="no_action"):
    return {
        "name": name, "columns": columns, "ref_unique_id": ref_unique_id,
        "referenced_columns": referenced_columns, "on_delete": on_delete,
        "on_update": "no_action", "cardinality": "many_to_one",
        "optional": False, "enforcement": "auto",
    }


def _node(schema, name, columns, pk_name, foreign_keys):
    return {
        "unique_id": "table." + schema + "." + name, "resource_type": "table",
        "package": None, "name": name, "database": None, "schema": schema,
        "source_name": None, "description": "", "subject_area": None, "tags": [],
        "owner": None, "meta": {}, "columns": columns,
        "primary_key": {"name": pk_name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [], "foreign_keys": foreign_keys, "checks": [],
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": None,
    }


def _catalog():
    mt = _manifest_types()
    customer = _node("core", "customer", [_column("id")], "pk_customer", [])
    orders = _node(
        "core", "orders",
        [_column("id"), _column("customer_id"), _column("missing_id")],
        "pk_orders",
        [
            _fk("fk_o", ["customer_id"], "table.core.customer", ["id"], on_delete="cascade"),
            _fk("fk_m", ["missing_id"], "table.other.missing", ["id"]),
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


EXPECTED_FK_O = {
    "name": "fk_o",
    "columns": ["customer_id"],
    "references": "ref('customer')",
    "referenced_columns": ["id"],
    "on_delete": "cascade",
}

ALLOWED_PLAIN_KEYS = {"name", "columns", "references", "referenced_columns"}


def _orders_foreign_keys(files):
    assert isinstance(files, dict)
    key = "core/orders.yml"
    if key not in files:
        candidates = [k for k in files if str(k).replace("\\", "/").endswith("core/orders.yml")]
        assert candidates, "no orders file in " + repr(sorted(files))
        key = candidates[0]
    doc = parse_yaml(files[key])
    assert isinstance(doc, dict)
    entities = doc.get("entities") or []
    orders = [e for e in entities if isinstance(e, dict) and e.get("name") == "orders"]
    assert len(orders) == 1, repr(doc)
    fks = orders[0].get("foreign_keys")
    assert isinstance(fks, list), repr(orders[0])
    assert len(fks) == 2, repr(fks)
    return fks


def _split(fks):
    fk_o = [f for f in fks if f.get("name") == "fk_o"]
    missing = [f for f in fks if f.get("references") == "ref('missing')"]
    assert len(fk_o) == 1, repr(fks)
    assert len(missing) == 1, repr(fks)
    return fk_o[0], missing[0]


def test_foreign_keys_written_without_enforcement_when_omitted():
    files = reverse_engineer.to_model_files(_catalog())
    fks = _orders_foreign_keys(files)
    fk_o, missing = _split(fks)

    assert fk_o == EXPECTED_FK_O
    assert "enforcement" not in fk_o

    assert missing["references"] == "ref('missing')"
    assert missing["columns"] == ["missing_id"]
    assert missing["referenced_columns"] == ["id"]
    assert set(missing) <= ALLOWED_PLAIN_KEYS, repr(missing)
    assert "enforcement" not in missing


def test_foreign_keys_written_with_native_enforcement_last():
    files = reverse_engineer.to_model_files(_catalog(), foreign_key_enforcement="native")
    fks = _orders_foreign_keys(files)
    fk_o, missing = _split(fks)

    expected = dict(EXPECTED_FK_O)
    expected["enforcement"] = "native"
    assert fk_o == expected
    assert list(fk_o)[-1] == "enforcement"

    assert missing["references"] == "ref('missing')"
    assert missing["enforcement"] == "native"
    assert list(missing)[-1] == "enforcement"
    assert set(missing) <= ALLOWED_PLAIN_KEYS | {"enforcement"}, repr(missing)