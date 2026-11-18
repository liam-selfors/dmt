# hotdocs-criterion: sha256:ea6144d15b44da56d5d03675a541447b96a6d14443ff8016b30e178c278ab488
import importlib.util
import json
import re
import sys
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML subset parser (no third-party packages allowed).
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")


def _plain_scalar(text):
    t = text.strip()
    # strip trailing comment
    idx = t.find(" #")
    if idx >= 0:
        t = t[:idx].rstrip()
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


def _parse_single_quoted(s, pos):
    # s[pos] == "'"
    out = []
    i = pos + 1
    while i < len(s):
        c = s[i]
        if c == "'":
            if i + 1 < len(s) and s[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            return "".join(out), i + 1
        out.append(c)
        i += 1
    raise ValueError("unterminated single-quoted scalar: " + s)


def _parse_double_quoted(s, pos):
    i = pos + 1
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == '"':
            raw = s[pos:i + 1]
            return json.loads(raw), i + 1
        i += 1
    raise ValueError("unterminated double-quoted scalar: " + s)


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _parse_flow(s, i):
    i = _skip_ws(s, i)
    c = s[i]
    if c == "[":
        result = []
        i = _skip_ws(s, i + 1)
        if s[i] == "]":
            return result, i + 1
        while True:
            val, i = _parse_flow(s, i)
            result.append(val)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i = _skip_ws(s, i + 1)
                if s[i] == "]":
                    return result, i + 1
                continue
            if s[i] == "]":
                return result, i + 1
            raise ValueError("bad flow sequence: " + s)
    if c == "{":
        result = {}
        i = _skip_ws(s, i + 1)
        if s[i] == "}":
            return result, i + 1
        while True:
            key, i = _parse_flow_key(s, i)
            i = _skip_ws(s, i)
            if s[i] != ":":
                raise ValueError("bad flow mapping: " + s)
            val, i = _parse_flow(s, i + 1)
            result[key] = val
            i = _skip_ws(s, i)
            if s[i] == ",":
                i = _skip_ws(s, i + 1)
                if s[i] == "}":
                    return result, i + 1
                continue
            if s[i] == "}":
                return result, i + 1
            raise ValueError("bad flow mapping: " + s)
    if c == "'":
        return _parse_single_quoted(s, i)
    if c == '"':
        return _parse_double_quoted(s, i)
    j = i
    while j < len(s) and s[j] not in ",]}":
        j += 1
    return _plain_scalar(s[i:j]), j


def _parse_flow_key(s, i):
    i = _skip_ws(s, i)
    if s[i] == "'":
        return _parse_single_quoted(s, i)
    if s[i] == '"':
        return _parse_double_quoted(s, i)
    j = i
    while j < len(s) and s[j] != ":":
        j += 1
    return s[i:j].strip(), j


def _parse_scalar(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{":
        val, _ = _parse_flow(t, 0)
        return val
    if t[0] == "'":
        val, _ = _parse_single_quoted(t, 0)
        return val
    if t[0] == '"':
        val, _ = _parse_double_quoted(t, 0)
        return val
    return _plain_scalar(t)


def _split_key(content):
    """Return (key, rest) if content is a mapping entry, else None."""
    if content.startswith("'"):
        key, end = _parse_single_quoted(content, 0)
        rest = content[end:]
        if rest.startswith(":"):
            return key, rest[1:]
        return None
    if content.startswith('"'):
        key, end = _parse_double_quoted(content, 0)
        rest = content[end:]
        if rest.startswith(":"):
            return key, rest[1:]
        return None
    if content[0] in "[{":
        return None
    idx = content.find(": ")
    if idx >= 0:
        return content[:idx], content[idx + 1:]
    if content.endswith(":"):
        return content[:-1], ""
    return None


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _parse_block(lines, i, indent):
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, indent)
    if _split_key(lines[i][1]) is not None:
        return _parse_map(lines, i, indent)
    return _parse_scalar(lines[i][1]), i + 1


def _parse_seq(lines, i, indent):
    result = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip(" ")
        if not rest:
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                val, i = _parse_block(lines, i, lines[i][0])
            else:
                val = None
            result.append(val)
            continue
        new_indent = indent + (len(content) - len(rest))
        if _is_seq_item(rest) or _split_key(rest) is not None:
            lines[i] = (new_indent, rest)
            val, i = _parse_block(lines, i, new_indent)
        else:
            val = _parse_scalar(rest)
            i += 1
        result.append(val)
    return result, i


def _parse_map(lines, i, indent):
    result = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
        split = _split_key(lines[i][1])
        if split is None:
            raise ValueError("expected mapping entry: " + lines[i][1])
        key, rest = split
        i += 1
        if rest.strip() and not rest.strip().startswith("#"):
            result[key] = _parse_scalar(rest)
            continue
        if i < len(lines) and lines[i][0] > indent:
            val, i = _parse_block(lines, i, lines[i][0])
        elif i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
            val, i = _parse_seq(lines, i, indent)
        else:
            val = None
        result[key] = val
    return result, i


def parse_yaml(text):
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            return json.loads(stripped)
        except ValueError:
            pass
    lines = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        if raw.strip().startswith("#"):
            continue
        if raw.strip() in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, raw.strip()))
    if not lines:
        return None
    value, i = _parse_block(lines, 0, lines[0][0])
    assert i == len(lines), "unparsed YAML lines remain: " + repr(lines[i:])
    return value


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------


def _column(name, type_, nullable=True, default=None, identity=False, description=""):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _build_catalog():
    mt = _load_manifest_types()
    node = {
        "unique_id": "table.core.customer",
        "resource_type": "table",
        "package": None,
        "name": "customer",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "Customers",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint", nullable=False, identity=True),
            _column("email", "string(320)", nullable=False),
            _column("note", "string", default="'x'", description="n"),
        ],
        "primary_key": {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }
    catalog = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }
    return mt.manifest_from_dict(catalog)


EXPECTED = {
    "version": 1,
    "entities": [
        {
            "name": "customer",
            "schema": "core",
            "description": "Customers",
            "columns": [
                {"name": "id", "type": "bigint", "identity": True},
                {"name": "email", "type": "string(320)", "nullable": False},
                {"name": "note", "type": "string", "default": "'x'", "description": "n"},
            ],
            "primary_key": {"columns": ["id"], "name": "pk_customer"},
        }
    ],
}


def test_parser_self_check():
    sample = (
        "version: 1\n"
        "entities:\n"
        "- name: a\n"
        "  columns:\n"
        "  - name: x\n"
        "    default: '''x'''\n"
        "    nullable: false\n"
        "  primary_key:\n"
        "    columns: [id]\n"
    )
    assert parse_yaml(sample) == {
        "version": 1,
        "entities": [
            {
                "name": "a",
                "columns": [{"name": "x", "default": "'x'", "nullable": False}],
                "primary_key": {"columns": ["id"]},
            }
        ],
    }


def test_table_becomes_model_file():
    catalog = _build_catalog()
    result = reverse_engineer.to_model_files(catalog)
    assert isinstance(result, dict)
    assert "core/customer.yml" in result
    text = result["core/customer.yml"]
    assert isinstance(text, str)
    loaded = parse_yaml(text)
    assert loaded == EXPECTED

    entity = loaded["entities"][0]
    assert list(entity.keys()) == ["name", "schema", "description", "columns", "primary_key"]
    assert [list(c.keys()) for c in entity["columns"]] == [
        ["name", "type", "identity"],
        ["name", "type", "nullable"],
        ["name", "type", "default", "description"],
    ]