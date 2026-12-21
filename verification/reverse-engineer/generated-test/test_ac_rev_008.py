# hotdocs-criterion: sha256:24e7a77d7807bcf53d0f802a255ae5af88269e9cde01220c1e3c9abb0f7e5c20
"""AC-REV-008: entity key order and constraint/index rendering, with and
without constraint names, for comp-reverse-engineer's to_model_files."""

import importlib.util
import json
import os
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
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML subset parser (block mappings/sequences, flow collections,
# quoted and plain scalars) so the test needs no third-party package.
# ---------------------------------------------------------------------------

def _find_unquoted(text, target):
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if quote == "'" and c == "'" and i + 1 < len(text) and text[i + 1] == "'":
                i += 2
                continue
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        else:
            if c in "'\"" and (i == 0 or text[i - 1] in " [{,:"):
                quote = c
            elif text.startswith(target, i):
                return i
        i += 1
    return -1


def _strip_comment(text):
    idx = _find_unquoted(text, " #")
    if idx >= 0:
        text = text[:idx]
    return text.rstrip()


def _parse_plain(s):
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


def _parse_quoted(s):
    if s.startswith('"'):
        return json.loads(s)
    return s[1:-1].replace("''", "'")


def _parse_flow(s, pos):
    # returns (value, new_pos)
    while pos < len(s) and s[pos] == " ":
        pos += 1
    c = s[pos]
    if c == "[":
        pos += 1
        out = []
        while True:
            while s[pos] == " ":
                pos += 1
            if s[pos] == "]":
                return out, pos + 1
            val, pos = _parse_flow(s, pos)
            out.append(val)
            while s[pos] == " ":
                pos += 1
            if s[pos] == ",":
                pos += 1
    if c == "{":
        pos += 1
        out = {}
        while True:
            while s[pos] == " ":
                pos += 1
            if s[pos] == "}":
                return out, pos + 1
            key, pos = _parse_flow_scalar(s, pos, key=True)
            while s[pos] == " ":
                pos += 1
            assert s[pos] == ":", s
            pos += 1
            val, pos = _parse_flow(s, pos)
            out[key] = val
            while s[pos] == " ":
                pos += 1
            if s[pos] == ",":
                pos += 1
    return _parse_flow_scalar(s, pos, key=False)


def _parse_flow_scalar(s, pos, key):
    c = s[pos]
    if c in "'\"":
        j = pos + 1
        while True:
            if c == '"' and s[j] == "\\":
                j += 2
                continue
            if s[j] == c:
                if c == "'" and j + 1 < len(s) and s[j + 1] == "'":
                    j += 2
                    continue
                break
            j += 1
        return _parse_quoted(s[pos:j + 1]), j + 1
    j = pos
    stops = ",]}" + (":" if key else "")
    while j < len(s) and s[j] not in stops:
        if not key and s[j] == ":" and j + 1 < len(s) and s[j + 1] == " ":
            break
        j += 1
    text = s[pos:j].strip()
    return (text if key else _parse_plain(text)), j


def _parse_scalar(s):
    s = s.strip()
    if s.startswith("[") or s.startswith("{"):
        val, _ = _parse_flow(s, 0)
        return val
    if s[:1] in ("'", '"'):
        return _parse_quoted(s)
    return _parse_plain(s)


def _is_seq_item(text):
    return text == "-" or text.startswith("- ")


def _split_key(text):
    idx = _find_unquoted(text, ": ")
    if idx < 0:
        if text.endswith(":"):
            idx = len(text) - 1
        else:
            return None, None
    key = text[:idx].strip()
    if key[:1] in ("'", '"'):
        key = _parse_quoted(key)
    return key, text[idx + 1:].strip()


def _parse_block(lines, i, indent):
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, indent)
    return _parse_map(lines, i, indent)


def _parse_seq(lines, i, indent):
    out = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
        text = lines[i][1]
        rest = text[1:].lstrip()
        if rest == "":
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                val, i = _parse_block(lines, i, lines[i][0])
            else:
                val = None
            out.append(val)
            continue
        new_indent = indent + (len(text) - len(rest))
        key, _ = _split_key(rest) if rest[:1] not in "[{" else (None, None)
        if key is not None or _is_seq_item(rest):
            lines[i] = (new_indent, rest)
            val, i = _parse_block(lines, i, new_indent)
        else:
            val = _parse_scalar(rest)
            i += 1
        out.append(val)
    return out, i


def _parse_map(lines, i, indent):
    out = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
        key, rest = _split_key(lines[i][1])
        assert key is not None, "cannot parse YAML line: " + repr(lines[i][1])
        i += 1
        if rest == "":
            if i < len(lines) and lines[i][0] > indent:
                val, i = _parse_block(lines, i, lines[i][0])
            elif i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
                val, i = _parse_seq(lines, i, indent)
            else:
                val = None
        else:
            val = _parse_scalar(rest)
        out[key] = val
    return out, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, _strip_comment(raw.strip())))
    if not lines:
        return None
    val, i = _parse_block(lines, 0, lines[0][0])
    assert i == len(lines), "unparsed YAML remains at line " + repr(i)
    return val


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

def _column(name, type_):
    return {
        "name": name, "type": type_, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _catalog():
    mt = _manifest_types()
    node = {
        "unique_id": "table.core.customer",
        "resource_type": "table",
        "package": None,
        "name": "customer",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint"),
            _column("email", "string(320)"),
            _column("age", "integer"),
        ],
        "primary_key": None,
        "unique_keys": [
            {"name": "uq_email", "columns": ["email"], "enforcement": "auto"},
        ],
        "foreign_keys": [],
        "checks": [
            {"name": "ck_age", "expression": "age > 0", "enforcement": "auto"},
        ],
        "indexes": [
            {"name": "ix_u", "columns": ["email"], "unique": True},
            {"name": "ix_a", "columns": ["age"], "unique": False},
        ],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }
    return mt.manifest_from_dict(d)


def _single_entity(files):
    assert isinstance(files, dict)
    assert list(files.keys()) == ["core/customer.yml"]
    doc = parse_yaml(files["core/customer.yml"])
    assert isinstance(doc, dict)
    assert doc["version"] == 1
    entities = doc["entities"]
    assert isinstance(entities, list) and len(entities) == 1
    return entities[0]


def test_ac_rev_008_keys_order_and_constraints_with_names():
    files = reverse_engineer.to_model_files(_catalog())
    entity = _single_entity(files)

    assert list(entity.keys()) == [
        "name", "schema", "columns", "unique_keys", "checks", "indexes",
    ]
    assert entity["name"] == "customer"
    assert entity["schema"] == "core"
    assert [c["name"] for c in entity["columns"]] == ["id", "email", "age"]
    assert entity["unique_keys"] == [{"name": "uq_email", "columns": ["email"]}]
    assert entity["checks"] == [{"name": "ck_age", "expression": "age > 0"}]
    assert entity["indexes"] == [
        {"name": "ix_u", "columns": ["email"], "unique": True},
        {"name": "ix_a", "columns": ["age"]},
    ]


def test_ac_rev_008_constraints_without_names():
    files = reverse_engineer.to_model_files(_catalog(), keep_constraint_names=False)
    entity = _single_entity(files)

    assert entity["unique_keys"] == [{"columns": ["email"]}]
    assert entity["checks"] == [{"expression": "age > 0"}]
    assert entity["indexes"] == [
        {"columns": ["email"], "unique": True},
        {"columns": ["age"]},
    ]