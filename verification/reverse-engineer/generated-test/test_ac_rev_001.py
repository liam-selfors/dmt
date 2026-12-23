# hotdocs-criterion: sha256:f078d57a32a3118d3254f0a61609412e00b4b92a4c221b402bf11eda83adab63
"""AC-REV-001: to_model_files writes one model file per catalog table, with
keys in documented order and only non-default values, and dumps YAML with no
line wrapping so a long check expression stays on one line."""

import importlib.util
import json
import sys
from pathlib import Path

import reverse_engineer


# ---------------------------------------------------------------------------
# Dependency loading (manifest-types), sharing the module the component uses
# ---------------------------------------------------------------------------

def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "manifest-types"
    if (base / "manifest_types.py").is_file():
        path = base / "manifest_types.py"
    else:
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML (block subset) reader, so the test never imports yaml
# ---------------------------------------------------------------------------

def _prepare_lines(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append([indent, raw.strip()])
    return lines


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _find_key_colon(content):
    in_single = False
    in_double = False
    i = 0
    while i < len(content):
        ch = content[i]
        if in_single:
            if ch == "'":
                if i + 1 < len(content) and content[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
        elif in_double:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_double = False
        else:
            if ch == "'" and i == 0:
                in_single = True
            elif ch == '"' and i == 0:
                in_double = True
            elif ch == ":" and (i + 1 == len(content) or content[i + 1] == " "):
                return i
        i += 1
    return -1


def _split_flow(inner):
    parts = []
    depth = 0
    cur = ""
    in_single = False
    in_double = False
    for ch in inner:
        if in_single:
            cur += ch
            if ch == "'":
                in_single = False
            continue
        if in_double:
            cur += ch
            if ch == '"':
                in_double = False
            continue
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
            continue
        cur += ch
    if cur.strip():
        parts.append(cur.strip())
    return parts


def _scalar(text):
    text = text.strip()
    if text.startswith("'") and text.endswith("'") and len(text) >= 2:
        return text[1:-1].replace("''", "'")
    if text.startswith('"') and text.endswith('"') and len(text) >= 2:
        return json.loads(text)
    if text.startswith("[") and text.endswith("]"):
        return [_scalar(p) for p in _split_flow(text[1:-1])]
    if text.startswith("{") and text.endswith("}"):
        result = {}
        for part in _split_flow(text[1:-1]):
            idx = _find_key_colon(part)
            result[_scalar(part[:idx])] = _scalar(part[idx + 1:])
        return result
    if text in ("null", "Null", "NULL", "~", ""):
        return None
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    try:
        return int(text)
    except ValueError:
        pass
    return text


def _parse_block(lines, i, indent):
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, indent)
    return _parse_map(lines, i, indent)


def _parse_seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip(" ")
        if not rest:
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                value, i = _parse_block(lines, i, lines[i][0])
            else:
                value = None
            items.append(value)
            continue
        new_indent = indent + (len(content) - len(rest))
        if _is_seq_item(rest) or _find_key_colon(rest) >= 0 and not rest.startswith(("[", "{")):
            lines[i] = [new_indent, rest]
            value, i = _parse_block(lines, i, new_indent)
        else:
            value = _scalar(rest)
            i += 1
        items.append(value)
    return items, i


def _parse_map(lines, i, indent):
    result = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
        content = lines[i][1]
        idx = _find_key_colon(content)
        assert idx >= 0, "unparseable YAML line: " + repr(content)
        key = _scalar(content[:idx])
        rest = content[idx + 1:].strip()
        i += 1
        if rest:
            result[key] = _scalar(rest)
            continue
        if i < len(lines) and lines[i][0] > indent:
            value, i = _parse_block(lines, i, lines[i][0])
        elif i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
            value, i = _parse_seq(lines, i, indent)
        else:
            value = None
        result[key] = value
    return result, i


def yaml_load(text):
    lines = _prepare_lines(text)
    if not lines:
        return None
    value, i = _parse_block(lines, 0, lines[0][0])
    assert i == len(lines), "trailing unparsed YAML from line " + repr(lines[i:])
    return value


# ---------------------------------------------------------------------------
# Catalog fixture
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


def _catalog(checks=None):
    mt = _manifest_types()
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
        "checks": list(checks or []),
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


def test_ac_rev_001_model_file_content():
    files = reverse_engineer.to_model_files(_catalog())
    assert "core/customer.yml" in files
    text = files["core/customer.yml"]
    assert isinstance(text, str)
    assert yaml_load(text) == EXPECTED


def test_ac_rev_001_long_check_expression_on_one_line():
    expression = "id IN (" + ", ".join(str(n) for n in range(1000, 1030)) + ")"
    assert len(expression) > 150
    check = {"name": "ck_long", "expression": expression, "enforcement": "auto"}
    files = reverse_engineer.to_model_files(_catalog(checks=[check]))
    assert "core/customer.yml" in files
    text = files["core/customer.yml"]
    assert any(expression in line for line in text.splitlines()), text