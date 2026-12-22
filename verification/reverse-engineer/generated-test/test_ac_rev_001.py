# hotdocs-criterion: sha256:713914f2e456897de5fb925cd72deb5a6c100dbb70a210ed3acf5e51e9738089
"""AC-REV-001: a catalog table becomes one model file <schema>/<name>.yml."""

import importlib.util
import json
import os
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


# ---------------------------------------------------------------------------
# Minimal YAML reader for the subset a model file uses (block mappings,
# block sequences, flow sequences/mappings of scalars, quoted/plain scalars).
# ---------------------------------------------------------------------------

def _split_top(text, sep):
    parts, depth, buf, quote = [], 0, "", None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            buf += c
            if c == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    buf += "'"
                    i += 1
                else:
                    quote = None
            elif c == "\\" and quote == '"' and i + 1 < len(text):
                buf += text[i + 1]
                i += 1
        elif c in "'\"" and buf.strip() == "":
            quote = c
            buf += c
        elif c in "[{":
            depth += 1
            buf += c
        elif c in "]}":
            depth -= 1
            buf += c
        elif c == sep and depth == 0:
            parts.append(buf)
            buf = ""
        else:
            buf += c
        i += 1
    if buf.strip() != "" or parts:
        parts.append(buf)
    return parts


def _find_colon(text):
    quote = None
    depth = 0
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 1
                else:
                    quote = None
            elif c == "\\" and quote == '"':
                i += 1
        elif c in "'\"" and (i == 0 or text[:i].strip() == ""):
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        elif c == ":" and depth == 0 and (i + 1 == len(text) or text[i + 1] in " \t"):
            return i
        i += 1
    return -1


def _strip_comment(text):
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 1
                else:
                    quote = None
            elif c == "\\" and quote == '"':
                i += 1
        elif c in "'\"":
            quote = c
        elif c == "#" and (i == 0 or text[i - 1] in " \t"):
            return text[:i].rstrip()
        i += 1
    return text


def _scalar(text):
    t = text.strip()
    if t == "":
        return None
    if t.startswith("'") and t.endswith("'") and len(t) >= 2:
        return t[1:-1].replace("''", "'")
    if t.startswith('"') and t.endswith('"') and len(t) >= 2:
        return json.loads(t)
    if t.startswith("[") and t.endswith("]"):
        inner = t[1:-1]
        return [_scalar(p) for p in _split_top(inner, ",") if p.strip() != ""]
    if t.startswith("{") and t.endswith("}"):
        out = {}
        for p in _split_top(t[1:-1], ","):
            if p.strip() == "":
                continue
            k = _find_colon(p)
            if k < 0:
                out[_scalar(p)] = None
            else:
                out[_scalar(p[:k])] = _scalar(p[k + 1:])
        return out
    low = t.lower()
    if low in ("true",):
        return True
    if low in ("false",):
        return False
    if low in ("null", "~"):
        return None
    try:
        return int(t)
    except ValueError:
        pass
    try:
        if any(ch.isdigit() for ch in t):
            return float(t)
    except ValueError:
        pass
    return t


def yaml_load(text):
    try:
        return json.loads(text)
    except ValueError:
        pass
    lines = []
    for raw in text.splitlines():
        stripped = _strip_comment(raw.rstrip())
        if stripped.strip() == "" or stripped.strip() in ("---", "..."):
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append([indent, stripped.strip()])
    if not lines:
        return None

    def is_item(t):
        return t == "-" or t.startswith("- ")

    def parse_node(i, ind):
        if is_item(lines[i][1]):
            return parse_seq(i, ind)
        if _find_colon(lines[i][1]) >= 0:
            return parse_map(i, ind)
        return _scalar(lines[i][1]), i + 1

    def parse_seq(i, ind):
        items = []
        while i < len(lines) and lines[i][0] == ind and is_item(lines[i][1]):
            t = lines[i][1]
            rest = t[1:].lstrip(" ")
            if rest == "":
                if i + 1 < len(lines) and lines[i + 1][0] > ind:
                    val, i = parse_node(i + 1, lines[i + 1][0])
                else:
                    val, i = None, i + 1
            else:
                new_ind = ind + (len(t) - len(rest))
                lines[i] = [new_ind, rest]
                val, i = parse_node(i, new_ind)
            items.append(val)
        return items, i

    def parse_map(i, ind):
        out = {}
        while i < len(lines) and lines[i][0] == ind and not is_item(lines[i][1]):
            t = lines[i][1]
            k = _find_colon(t)
            assert k >= 0, "unparseable YAML line: " + repr(t)
            key = _scalar(t[:k])
            rest = t[k + 1:].strip()
            if rest == "":
                nxt = i + 1
                if nxt < len(lines) and (
                    lines[nxt][0] > ind or (lines[nxt][0] == ind and is_item(lines[nxt][1]))
                ):
                    val, i = parse_node(nxt, lines[nxt][0])
                else:
                    val, i = None, i + 1
            else:
                val, i = _scalar(rest), i + 1
            out[key] = val
        return out, i

    value, end = parse_node(0, lines[0][0])
    assert end == len(lines), "YAML not fully consumed"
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
    mt = _load_dependency("manifest-types")
    catalog = _catalog(mt)

    files = reverse_engineer.to_model_files(catalog)

    assert isinstance(files, dict)
    assert "core/customer.yml" in files
    text = files["core/customer.yml"]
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
    assert loaded == expected