# hotdocs-criterion: sha256:005fc77415e162e46f4a4a1b748536d0b5b177159c2338f8e27b80c1e0eac55e
"""AC-REV-008 (covers R-REV-001): entity key order and constraint/index
rendering, with and without constraint and index names."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import reverse_engineer


# ---------------------------------------------------------------------------
# helpers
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
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# minimal YAML reader (block mappings/sequences, flow collections, scalars)
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")


def _plain_scalar(text):
    t = text.strip()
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


def _read_quoted(text, pos):
    q = text[pos]
    if q == "'":
        out = []
        i = pos + 1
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
    i = pos + 1
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == '"':
            return json.loads(text[pos:i + 1]), i + 1
        i += 1
    raise ValueError("unterminated double-quoted scalar: " + repr(text))


def _parse_flow(text, pos):
    while pos < len(text) and text[pos] == " ":
        pos += 1
    c = text[pos]
    if c == "[":
        items = []
        pos += 1
        while True:
            while text[pos] == " ":
                pos += 1
            if text[pos] == "]":
                return items, pos + 1
            val, pos = _parse_flow(text, pos)
            items.append(val)
            while text[pos] == " ":
                pos += 1
            if text[pos] == ",":
                pos += 1
            elif text[pos] == "]":
                return items, pos + 1
            else:
                raise ValueError("bad flow sequence: " + repr(text))
    if c == "{":
        out = {}
        pos += 1
        while True:
            while text[pos] == " ":
                pos += 1
            if text[pos] == "}":
                return out, pos + 1
            key, pos = _parse_flow_key(text, pos)
            while text[pos] == " ":
                pos += 1
            if text[pos] != ":":
                raise ValueError("bad flow mapping: " + repr(text))
            pos += 1
            val, pos = _parse_flow(text, pos)
            out[key] = val
            while text[pos] == " ":
                pos += 1
            if text[pos] == ",":
                pos += 1
            elif text[pos] == "}":
                return out, pos + 1
            else:
                raise ValueError("bad flow mapping: " + repr(text))
    if c in "'\"":
        return _read_quoted(text, pos)
    end = pos
    while end < len(text) and text[end] not in ",]}":
        end += 1
    return _plain_scalar(text[pos:end]), end


def _parse_flow_key(text, pos):
    if text[pos] in "'\"":
        return _read_quoted(text, pos)
    end = pos
    while end < len(text) and text[end] != ":":
        end += 1
    return text[pos:end].strip(), end


def _parse_value_text(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{":
        val, _ = _parse_flow(t, 0)
        return val
    if t[0] in "'\"":
        val, _ = _read_quoted(t, 0)
        return val
    return _plain_scalar(t)


def _split_key(text):
    if text[0] in "'\"":
        key, end = _read_quoted(text, 0)
        rest = text[end:]
        assert rest.startswith(":"), text
        return key, rest[1:].strip()
    m = re.match(r"^([^:]*?):(\s+(.*))?$", text)
    if m is None:
        return None
    return m.group(1).strip(), (m.group(3) or "").strip()


def _is_seq_item(text):
    return text == "-" or text.startswith("- ")


def _is_mapping_entry(text):
    if not text or text[0] in "[{":
        return False
    if text[0] in "'\"":
        try:
            _, end = _read_quoted(text, 0)
        except ValueError:
            return False
        return text[end:].startswith(":")
    return re.match(r"^[^:]*?:(\s|$)", text) is not None


def _parse_block(lines, i, ind):
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, ind)
    return _parse_map(lines, i, ind)


def _parse_seq(lines, i, ind):
    out = []
    while i < len(lines) and lines[i][0] == ind and _is_seq_item(lines[i][1]):
        text = lines[i][1]
        rest = text[1:]
        stripped = rest.lstrip(" ")
        if not stripped:
            i += 1
            if i < len(lines) and lines[i][0] > ind:
                val, i = _parse_block(lines, i, lines[i][0])
                out.append(val)
            else:
                out.append(None)
            continue
        offset = ind + 1 + (len(rest) - len(stripped))
        if _is_seq_item(stripped) or _is_mapping_entry(stripped):
            lines[i] = (offset, stripped)
            val, i = _parse_block(lines, i, offset)
            out.append(val)
        else:
            out.append(_parse_value_text(stripped))
            i += 1
    return out, i


def _parse_map(lines, i, ind):
    out = {}
    while i < len(lines) and lines[i][0] == ind and not _is_seq_item(lines[i][1]):
        split = _split_key(lines[i][1])
        assert split is not None, "not a mapping entry: " + repr(lines[i][1])
        key, rest = split
        i += 1
        if rest in ("|", "|-", ">", ">-"):
            chunk = []
            while i < len(lines) and lines[i][0] > ind:
                chunk.append(lines[i][1])
                i += 1
            sep = "\n" if rest.startswith("|") else " "
            out[key] = sep.join(chunk)
            continue
        if rest:
            out[key] = _parse_value_text(rest)
            continue
        if i < len(lines) and (
            lines[i][0] > ind or (lines[i][0] == ind and _is_seq_item(lines[i][1]))
        ):
            val, i = _parse_block(lines, i, lines[i][0])
            out[key] = val
        else:
            out[key] = None
    return out, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        if raw.strip() in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, raw.strip()))
    if not lines:
        return None
    val, i = _parse_block(lines, 0, lines[0][0])
    assert i == len(lines), "unparsed YAML remains at line " + repr(lines[i])
    return val


# ---------------------------------------------------------------------------
# fixture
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
            {"name": "uq_email", "columns": ["email"], "enforcement": "auto"}
        ],
        "foreign_keys": [],
        "checks": [
            {"name": "ck_age", "expression": "age > 0", "enforcement": "auto"}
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
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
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
    entities = doc["entities"]
    assert isinstance(entities, list) and len(entities) == 1, entities
    return entities[0]


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------

def test_entity_keys_and_named_constraints():
    files = reverse_engineer.to_model_files(_catalog())
    entity = _entity(files)

    assert list(entity.keys()) == [
        "name",
        "schema",
        "columns",
        "unique_keys",
        "checks",
        "indexes",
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


def test_constraints_and_indexes_without_names():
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