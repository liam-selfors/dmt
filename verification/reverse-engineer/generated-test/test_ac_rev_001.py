# hotdocs-criterion: sha256:3bb35c4fdc75aec7b24b643db29c5fb01a011411b5c5ba3ceab30705d6e7a0a3
"""AC-REV-001: a catalog table becomes one model file with keys in order,
each written only when non-default."""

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
# Minimal YAML subset reader (block mappings/sequences, plain and quoted
# scalars, simple flow collections). No third-party packages are imported.
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")


def _split_flow(text):
    items = []
    depth = 0
    quote = None
    cur = ""
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            cur += ch
            if ch == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    cur += "'"
                    i += 1
                else:
                    quote = None
            elif ch == "\\" and quote == '"' and i + 1 < len(text):
                cur += text[i + 1]
                i += 1
        elif ch in "'\"":
            quote = ch
            cur += ch
        elif ch in "[{":
            depth += 1
            cur += ch
        elif ch in "]}":
            depth -= 1
            cur += ch
        elif ch == "," and depth == 0:
            items.append(cur.strip())
            cur = ""
        else:
            cur += ch
        i += 1
    if cur.strip():
        items.append(cur.strip())
    return items


def _find_colon(text):
    """Index of the mapping ':' separator outside quotes/brackets, or -1."""
    quote = None
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 1
                else:
                    quote = None
            elif ch == "\\" and quote == '"':
                i += 1
        elif ch in "'\"" and (i == 0 or text[i - 1] in " ,[{"):
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == ":" and depth == 0 and (i + 1 == len(text) or text[i + 1] == " "):
            return i
        i += 1
    return -1


def _scalar(text):
    text = text.strip()
    if text.startswith('"'):
        end = text.rfind('"')
        return json.loads(text[: end + 1])
    if text.startswith("'"):
        end = text.rfind("'")
        return text[1:end].replace("''", "'")
    if text.startswith("["):
        inner = text[1 : text.rfind("]")]
        return [_scalar(x) for x in _split_flow(inner)]
    if text.startswith("{"):
        inner = text[1 : text.rfind("}")]
        out = {}
        for item in _split_flow(inner):
            idx = _find_colon(item)
            out[_scalar(item[:idx])] = _scalar(item[idx + 1 :])
        return out
    hash_at = text.find(" #")
    if hash_at >= 0:
        text = text[:hash_at].rstrip()
    if text in ("", "~", "null", "Null", "NULL"):
        return None
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    if _INT_RE.match(text):
        return int(text)
    if _FLOAT_RE.match(text):
        return float(text)
    return text


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def yaml_load(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped in ("---", "..."):
            continue
        if stripped.startswith("--- "):
            raw = stripped[4:]
            stripped = raw.strip()
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append([indent, raw.strip()])

    def parse_node(i, indent):
        if _is_seq_item(lines[i][1]):
            return parse_seq(i, indent)
        if _find_colon(lines[i][1]) >= 0:
            return parse_map(i, indent)
        return _scalar(lines[i][1]), i + 1

    def parse_seq(i, indent):
        out = []
        while i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
            content = lines[i][1]
            rest = content[1:].lstrip(" ")
            if rest == "":
                if i + 1 < len(lines) and lines[i + 1][0] > indent:
                    value, i = parse_node(i + 1, lines[i + 1][0])
                else:
                    value, i = None, i + 1
                out.append(value)
                continue
            offset = len(content) - len(rest)
            if _is_seq_item(rest) or (
                _find_colon(rest) >= 0 and not rest.startswith(("[", "{", '"', "'"))
            ) or (
                rest.startswith(('"', "'")) and _find_colon(rest) >= 0
            ):
                lines[i] = [indent + offset, rest]
                value, i = parse_node(i, indent + offset)
                out.append(value)
            else:
                out.append(_scalar(rest))
                i += 1
        return out, i

    def parse_map(i, indent):
        out = {}
        while i < len(lines) and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
            content = lines[i][1]
            idx = _find_colon(content)
            assert idx >= 0, "unparseable YAML line: " + repr(content)
            key = _scalar(content[:idx])
            rest = content[idx + 1 :].strip()
            if rest == "":
                nxt = i + 1
                if nxt < len(lines) and (
                    lines[nxt][0] > indent
                    or (lines[nxt][0] == indent and _is_seq_item(lines[nxt][1]))
                ):
                    value, i = parse_node(nxt, lines[nxt][0])
                else:
                    value, i = None, i + 1
            else:
                value, i = _scalar(rest), i + 1
            out[key] = value
        return out, i

    if not lines:
        return None
    value, _ = parse_node(0, lines[0][0])
    return value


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


def _catalog(mt):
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
            _column("note", "string", nullable=True, default="'x'", description="n"),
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
    data = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }
    return mt.manifest_from_dict(data)


def test_ac_rev_001_table_becomes_model_file():
    mt = _manifest_types()
    catalog = _catalog(mt)

    result = reverse_engineer.to_model_files(catalog)

    assert isinstance(result, dict)
    assert "core/customer.yml" in result, sorted(result)
    text = result["core/customer.yml"]
    assert isinstance(text, str)

    loaded = yaml_load(text)
    expected = {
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
    assert loaded == expected, text