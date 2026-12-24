# hotdocs-criterion: sha256:97e86afc73e96d153ae9ff1e8a3e01c0043601851d2a38068030e7eaebb861b8
"""AC-REV-008: entity key order and constraint/index naming in reverse-engineered model files."""

import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import reverse_engineer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (block mappings/sequences, flow lists, scalars)
# ---------------------------------------------------------------------------

_KEY_RE = re.compile(r"^([^\s'\"\[\]{}#\-][^:]*|-[^\s:][^:]*):(?:\s+(.*))?$")


def _parse_scalar(text):
    t = text.strip()
    if t == "":
        return None
    if t.startswith("[") and t.endswith("]"):
        inner = t[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part) for part in _split_flow(inner)]
    if t.startswith("{") and t.endswith("}"):
        inner = t[1:-1].strip()
        if not inner:
            return {}
        result = {}
        for part in _split_flow(inner):
            k, _, v = part.partition(":")
            result[_parse_scalar(k)] = _parse_scalar(v)
        return result
    if t.startswith("'") and t.endswith("'") and len(t) >= 2:
        return t[1:-1].replace("''", "'")
    if t.startswith('"') and t.endswith('"') and len(t) >= 2:
        return json.loads(t)
    low = t.lower()
    if low in ("true",):
        return True
    if low in ("false",):
        return False
    if low in ("null", "~"):
        return None
    if re.fullmatch(r"[-+]?[0-9]+", t):
        return int(t)
    if re.fullmatch(r"[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?", t):
        return float(t)
    return t


def _split_flow(inner):
    parts = []
    depth = 0
    quote = None
    current = ""
    for ch in inner:
        if quote:
            current += ch
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
            current += ch
            continue
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(current.strip())
            current = ""
            continue
        current += ch
    if current.strip():
        parts.append(current.strip())
    return parts


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _parse_node(lines, i, indent):
    if i >= len(lines):
        return None, i
    ind, content = lines[i]
    if _is_seq_item(content):
        return _parse_seq(lines, i, ind)
    if _KEY_RE.match(content):
        return _parse_map(lines, i, ind)
    return _parse_scalar(content), i + 1


def _parse_seq(lines, i, indent):
    result = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
        content = lines[i][1]
        rest = content[1:]
        stripped = rest.lstrip()
        if stripped == "":
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                value, i = _parse_node(lines, i + 1, lines[i + 1][0])
            else:
                value, i = None, i + 1
            result.append(value)
            continue
        offset = 1 + (len(rest) - len(stripped))
        lines[i] = (indent + offset, stripped)
        value, i = _parse_node(lines, i, indent + offset)
        result.append(value)
    return result, i


def _parse_map(lines, i, indent):
    result = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
        m = _KEY_RE.match(lines[i][1])
        assert m, "unparseable YAML line: " + repr(lines[i][1])
        key = _parse_scalar(m.group(1))
        rest = m.group(2)
        if rest is None or rest.strip() == "":
            if i + 1 < len(lines) and (
                lines[i + 1][0] > indent
                or (lines[i + 1][0] == indent and _is_seq_item(lines[i + 1][1]))
            ):
                value, i = _parse_node(lines, i + 1, lines[i + 1][0])
            else:
                value, i = None, i + 1
        else:
            value, i = _parse_scalar(rest), i + 1
        result[key] = value
    return result, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        if raw.strip() in ("---", "..."):
            continue
        if raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, raw.strip()))
    value, _ = _parse_node(lines, 0, 0)
    return value


# ---------------------------------------------------------------------------
# Catalog fixture
# ---------------------------------------------------------------------------

def _column(name, type_text):
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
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
    data = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }
    return mt.manifest_from_dict(data)


def _entity(files):
    assert isinstance(files, dict)
    assert "core/customer.yml" in files, sorted(files)
    doc = parse_yaml(files["core/customer.yml"])
    assert isinstance(doc, dict), doc
    assert doc.get("version") == 1
    entities = doc.get("entities")
    assert isinstance(entities, list) and len(entities) == 1, entities
    return entities[0]


def test_ac_rev_008_keys_order_and_names_kept():
    files = reverse_engineer.to_model_files(_catalog())
    entity = _entity(files)

    assert list(entity.keys()) == [
        "name",
        "schema",
        "columns",
        "unique_keys",
        "checks",
        "indexes",
    ], list(entity.keys())
    assert entity["name"] == "customer"
    assert entity["schema"] == "core"
    assert entity["unique_keys"] == [{"name": "uq_email", "columns": ["email"]}]
    assert entity["checks"] == [{"name": "ck_age", "expression": "age > 0"}]
    assert entity["indexes"] == [
        {"name": "ix_u", "columns": ["email"], "unique": True},
        {"name": "ix_a", "columns": ["age"]},
    ]


def test_ac_rev_008_names_dropped_when_not_kept():
    files = reverse_engineer.to_model_files(
        _catalog(), keep_constraint_names=False, keep_index_names=False
    )
    entity = _entity(files)

    assert entity["unique_keys"] == [{"columns": ["email"]}]
    assert entity["checks"] == [{"expression": "age > 0"}]
    assert entity["indexes"] == [
        {"columns": ["email"], "unique": True},
        {"columns": ["age"]},
    ]