# hotdocs-criterion: sha256:574fffdd3a3c0ef9f0fdc6c1f261794d0cae56c71a1fb6e9ff1b514cc40a5006
"""AC-REV-008: unique keys, checks and indexes of a reverse-engineered entity.

Covers: R-REV-001
"""

import importlib.util
import json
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
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML reader (block style plus simple flow collections), so the test
# never imports a third-party YAML package.
# ---------------------------------------------------------------------------

def _find_colon(s):
    quote = None
    i = 0
    depth = 0
    while i < len(s):
        c = s[i]
        if quote:
            if quote == "'" and c == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\":
                i += 2
                continue
            elif quote == '"' and c == '"':
                quote = None
        else:
            if c in "'\"" and (i == 0 or s[i - 1] in " [{,"):
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
            elif c == ":" and depth == 0 and (i + 1 == len(s) or s[i + 1] == " "):
                return i
        i += 1
    return None


def _plain(text):
    t = text.strip()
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


def _quoted(s, pos):
    q = s[pos]
    i = pos + 1
    if q == "'":
        out = []
        while i < len(s):
            if s[i] == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                return "".join(out), i + 1
            out.append(s[i])
            i += 1
        raise ValueError("unterminated single-quoted scalar: " + s)
    while i < len(s):
        if s[i] == "\\":
            i += 2
            continue
        if s[i] == '"':
            return json.loads(s[pos:i + 1]), i + 1
        i += 1
    raise ValueError("unterminated double-quoted scalar: " + s)


def _skip_ws(s, pos):
    while pos < len(s) and s[pos] == " ":
        pos += 1
    return pos


def _flow(s, pos):
    pos = _skip_ws(s, pos)
    c = s[pos]
    if c == "[":
        out = []
        pos = _skip_ws(s, pos + 1)
        if s[pos] == "]":
            return out, pos + 1
        while True:
            item, pos = _flow(s, pos)
            out.append(item)
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos = _skip_ws(s, pos + 1)
                if s[pos] == "]":
                    return out, pos + 1
                continue
            if s[pos] == "]":
                return out, pos + 1
            raise ValueError("bad flow sequence: " + s)
    if c == "{":
        out = {}
        pos = _skip_ws(s, pos + 1)
        if s[pos] == "}":
            return out, pos + 1
        while True:
            key, pos = _flow(s, pos)
            pos = _skip_ws(s, pos)
            if s[pos] != ":":
                raise ValueError("bad flow mapping: " + s)
            value, pos = _flow(s, pos + 1)
            out[key] = value
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos = _skip_ws(s, pos + 1)
                if s[pos] == "}":
                    return out, pos + 1
                continue
            if s[pos] == "}":
                return out, pos + 1
            raise ValueError("bad flow mapping: " + s)
    if c in "'\"":
        return _quoted(s, pos)
    end = pos
    while end < len(s):
        ch = s[end]
        if ch in ",]}":
            break
        if ch == ":" and (end + 1 == len(s) or s[end + 1] in " ,]}"):
            break
        end += 1
    return _plain(s[pos:end]), end


def _scalar(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{'\"":
        value, end = _flow(t, 0)
        if t[end:].strip():
            raise ValueError("trailing text after value: " + t)
        return value
    return _plain(t)


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        lines.append([len(raw) - len(raw.lstrip(" ")), raw.strip()])

    def is_seq(content):
        return content == "-" or content.startswith("- ")

    def block(i, indent):
        if is_seq(lines[i][1]):
            out = []
            while i < len(lines) and lines[i][0] == indent and is_seq(lines[i][1]):
                rest = lines[i][1][1:].strip()
                if not rest:
                    if i + 1 < len(lines) and lines[i + 1][0] > indent:
                        value, i = block(i + 1, lines[i + 1][0])
                    else:
                        value, i = None, i + 1
                    out.append(value)
                    continue
                if is_seq(rest) or (rest[0] not in "[{" and _find_colon(rest) is not None):
                    lines[i] = [indent + 2, rest]
                    value, i = block(i, indent + 2)
                    out.append(value)
                    continue
                out.append(_scalar(rest))
                i += 1
            return out, i
        out = {}
        while i < len(lines) and lines[i][0] == indent and not is_seq(lines[i][1]):
            content = lines[i][1]
            colon = _find_colon(content)
            if colon is None:
                raise ValueError("expected a mapping key: " + content)
            key = _scalar(content[:colon])
            rest = content[colon + 1:].strip()
            if rest:
                out[key] = _scalar(rest)
                i += 1
                continue
            nxt = i + 1
            if nxt < len(lines) and (
                lines[nxt][0] > indent or (lines[nxt][0] == indent and is_seq(lines[nxt][1]))
            ):
                out[key], i = block(nxt, lines[nxt][0])
            else:
                out[key] = None
                i = nxt
        return out, i

    if not lines:
        return None
    if len(lines) == 1 and lines[0][1][0] in "[{":
        return _scalar(lines[0][1])
    value, end = block(0, lines[0][0])
    if end != len(lines):
        raise ValueError("unparsed YAML from line: " + lines[end][1])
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
        "unique_keys": [{"name": "uq_email", "columns": ["email"], "enforcement": "auto"}],
        "foreign_keys": [],
        "checks": [{"name": "ck_age", "expression": "age > 0", "enforcement": "auto"}],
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
    assert list(files.keys()) == ["core/customer.yml"], list(files.keys())
    doc = parse_yaml(files["core/customer.yml"])
    assert isinstance(doc, dict)
    assert doc.get("version") == 1
    entities = doc.get("entities")
    assert isinstance(entities, list) and len(entities) == 1, doc
    return entities[0]


def test_ac_rev_008_keeps_constraint_names():
    files = reverse_engineer.to_model_files(_catalog())
    entity = _entity(files)

    assert list(entity.keys()) == [
        "name", "schema", "columns", "unique_keys", "checks", "indexes",
    ], list(entity.keys())
    assert entity["name"] == "customer"
    assert entity["schema"] == "core"
    assert [c["name"] for c in entity["columns"]] == ["id", "email", "age"]

    assert entity["unique_keys"] == [{"name": "uq_email", "columns": ["email"]}]
    assert entity["checks"] == [{"name": "ck_age", "expression": "age > 0"}]
    assert entity["indexes"] == [
        {"name": "ix_u", "columns": ["email"], "unique": True},
        {"name": "ix_a", "columns": ["age"]},
    ]


def test_ac_rev_008_drops_constraint_names():
    files = reverse_engineer.to_model_files(_catalog(), keep_constraint_names=False)
    entity = _entity(files)

    assert entity["unique_keys"] == [{"columns": ["email"]}]
    assert entity["checks"] == [{"expression": "age > 0"}]
    assert entity["indexes"] == [
        {"columns": ["email"], "unique": True},
        {"columns": ["age"]},
    ]