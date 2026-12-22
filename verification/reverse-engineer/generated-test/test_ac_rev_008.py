# hotdocs-criterion: sha256:24e7a77d7807bcf53d0f802a255ae5af88269e9cde01220c1e3c9abb0f7e5c20
"""AC-REV-008: entity key order and constraint naming in reverse-engineered model files."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import reverse_engineer


# ---------------------------------------------------------------------------
# Module loading helpers
# ---------------------------------------------------------------------------

def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    for p in Path(reverse_engineer.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return Path.cwd() / "gen"


def _manifest_types():
    base = _gen_dir() / "manifest-types"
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

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")


def _unquote(s):
    if s.startswith('"'):
        return json.loads(s)
    if s.startswith("'"):
        return s[1:-1].replace("''", "'")
    return s


def _parse_scalar(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return _unquote(s)
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if _INT_RE.match(s):
        return int(s)
    if _FLOAT_RE.match(s):
        return float(s)
    return s


def _read_quoted(s, pos):
    q = s[pos]
    j = pos + 1
    while j < len(s):
        c = s[j]
        if q == '"' and c == "\\":
            j += 2
            continue
        if c == q:
            if q == "'" and j + 1 < len(s) and s[j + 1] == "'":
                j += 2
                continue
            return _unquote(s[pos:j + 1]), j + 1
        j += 1
    raise ValueError("unterminated quoted scalar: " + repr(s))


def _parse_flow(s):
    state = {"pos": 0}

    def ws():
        while state["pos"] < len(s) and s[state["pos"]] in " \t":
            state["pos"] += 1

    def scalar(stops, is_key):
        ws()
        if s[state["pos"]] in "\"'":
            v, state["pos"] = _read_quoted(s, state["pos"])
            return v
        start = state["pos"]
        while state["pos"] < len(s):
            c = s[state["pos"]]
            if c in stops:
                break
            if is_key and c == ":" and (
                state["pos"] + 1 >= len(s) or s[state["pos"] + 1] in " ,}]"
            ):
                break
            state["pos"] += 1
        return _parse_scalar(s[start:state["pos"]])

    def value():
        ws()
        c = s[state["pos"]]
        if c == "[":
            state["pos"] += 1
            items = []
            ws()
            if s[state["pos"]] == "]":
                state["pos"] += 1
                return items
            while True:
                items.append(value())
                ws()
                c2 = s[state["pos"]]
                state["pos"] += 1
                if c2 == "]":
                    return items
                if c2 != ",":
                    raise ValueError("bad flow sequence: " + repr(s))
                ws()
                if s[state["pos"]] == "]":
                    state["pos"] += 1
                    return items
        if c == "{":
            state["pos"] += 1
            d = {}
            ws()
            if s[state["pos"]] == "}":
                state["pos"] += 1
                return d
            while True:
                k = scalar(",}", True)
                ws()
                if s[state["pos"]] != ":":
                    raise ValueError("bad flow mapping: " + repr(s))
                state["pos"] += 1
                d[k] = value()
                ws()
                c2 = s[state["pos"]]
                state["pos"] += 1
                if c2 == "}":
                    return d
                if c2 != ",":
                    raise ValueError("bad flow mapping: " + repr(s))
                ws()
                if s[state["pos"]] == "}":
                    state["pos"] += 1
                    return d
        return scalar(",]}", False)

    return value()


def _parse_value(s):
    s = s.strip()
    if s and s[0] in "[{":
        return _parse_flow(s)
    return _parse_scalar(s)


def _strip_comment(s):
    out = []
    q = None
    i = 0
    while i < len(s):
        c = s[i]
        if q:
            if q == '"' and c == "\\" and i + 1 < len(s):
                out.append(s[i:i + 2])
                i += 2
                continue
            if c == q:
                if q == "'" and i + 1 < len(s) and s[i + 1] == "'":
                    out.append("''")
                    i += 2
                    continue
                q = None
        else:
            if c in "\"'" and (i == 0 or s[i - 1] in " [{,:-"):
                q = c
            elif c == "#" and (i == 0 or s[i - 1] in " \t"):
                break
        out.append(c)
        i += 1
    return "".join(out).rstrip()


def _find_colon(s):
    q = None
    depth = 0
    i = 0
    while i < len(s):
        c = s[i]
        if q:
            if q == '"' and c == "\\":
                i += 2
                continue
            if c == q:
                q = None
        elif c in "\"'" and (i == 0 or s[i - 1] in " [{,"):
            q = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        elif c == ":" and depth == 0 and (i + 1 == len(s) or s[i + 1] in " \t"):
            return i
        i += 1
    return None


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _parse_node(lines, i):
    ind, content = lines[i]
    if _is_seq_item(content):
        items = []
        while i < len(lines) and lines[i][0] == ind and _is_seq_item(lines[i][1]):
            rest = lines[i][1][1:].lstrip(" ")
            if rest == "":
                if i + 1 < len(lines) and lines[i + 1][0] > ind:
                    v, i = _parse_node(lines, i + 1)
                else:
                    v = None
                    i += 1
            else:
                lines[i] = (ind + len(lines[i][1]) - len(rest), rest)
                v, i = _parse_node(lines, i)
            items.append(v)
        return items, i
    if content[0] in "[{" or _find_colon(content) is None:
        return _parse_value(content), i + 1
    d = {}
    while i < len(lines) and lines[i][0] == ind:
        content = lines[i][1]
        if _is_seq_item(content):
            break
        k = _find_colon(content)
        if k is None:
            raise ValueError("expected a mapping key: " + repr(content))
        key = _parse_scalar(content[:k])
        val = content[k + 1:].strip()
        i += 1
        if val == "":
            if i < len(lines) and (
                lines[i][0] > ind or (lines[i][0] == ind and _is_seq_item(lines[i][1]))
            ):
                v, i = _parse_node(lines, i)
            else:
                v = None
        elif val[0] in "|>":
            raise ValueError("block scalars are not supported by this reader")
        else:
            v = _parse_value(val)
        d[key] = v
    return d, i


def parse_yaml(text):
    if text.lstrip().startswith("{"):
        return json.loads(text)
    lines = []
    for raw in text.splitlines():
        if raw.strip() in ("", "---", "..."):
            continue
        stripped = _strip_comment(raw)
        if stripped.strip() == "":
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append((indent, stripped.strip()))
    if not lines:
        return None
    value, _ = _parse_node(lines, 0)
    return value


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
    assert isinstance(doc, dict)
    assert doc.get("version") == 1
    entities = doc.get("entities")
    assert isinstance(entities, list) and len(entities) == 1
    return entities[0]


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------

def test_ac_rev_008_key_order_and_constraint_names():
    catalog = _catalog()

    entity = _entity(reverse_engineer.to_model_files(catalog))
    assert list(entity.keys()) == [
        "name", "schema", "columns", "unique_keys", "checks", "indexes",
    ]
    assert entity["name"] == "customer"
    assert entity["schema"] == "core"
    assert entity["unique_keys"] == [{"name": "uq_email", "columns": ["email"]}]
    assert entity["checks"] == [{"name": "ck_age", "expression": "age > 0"}]
    assert entity["indexes"] == [
        {"name": "ix_u", "columns": ["email"], "unique": True},
        {"name": "ix_a", "columns": ["age"]},
    ]

    unnamed = _entity(
        reverse_engineer.to_model_files(catalog, keep_constraint_names=False)
    )
    assert unnamed["unique_keys"] == [{"columns": ["email"]}]
    assert unnamed["checks"] == [{"expression": "age > 0"}]
    assert unnamed["indexes"] == [
        {"columns": ["email"], "unique": True},
        {"columns": ["age"]},
    ]