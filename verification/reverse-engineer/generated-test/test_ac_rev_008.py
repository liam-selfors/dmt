# hotdocs-criterion: sha256:ba054afdccb8baf01dbb79c4ef3919cf9fedb7bd04d1c66e23e9e07a8145ae42
import importlib.util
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
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML reader for the block-style output of a YAML dumper.
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")
_KEY_RE = re.compile(r"^([^\s'\"\[\]{}#,][^:]*?|'[^']*'|\"[^\"]*\"):(\s|$)")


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


def _parse_double_quoted(s, i):
    # s[i] == '"'
    i += 1
    out = []
    escapes = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "/": "/", "0": "\0", "r": "\r"}
    while i < len(s):
        c = s[i]
        if c == "\\":
            nxt = s[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
            elif nxt == "x":
                out.append(chr(int(s[i + 2:i + 4], 16)))
                i += 4
            elif nxt == "u":
                out.append(chr(int(s[i + 2:i + 6], 16)))
                i += 6
            else:
                out.append(nxt)
                i += 2
        elif c == '"':
            return "".join(out), i + 1
        else:
            out.append(c)
            i += 1
    raise ValueError("unterminated double-quoted scalar")


def _parse_single_quoted(s, i):
    i += 1
    out = []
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
    raise ValueError("unterminated single-quoted scalar")


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _parse_flow(s, i, stops):
    i = _skip_ws(s, i)
    c = s[i]
    if c == "[":
        i += 1
        items = []
        i = _skip_ws(s, i)
        if s[i] == "]":
            return items, i + 1
        while True:
            v, i = _parse_flow(s, i, ",]")
            items.append(v)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
                continue
            if s[i] == "]":
                return items, i + 1
            raise ValueError("bad flow sequence")
    if c == "{":
        i += 1
        result = {}
        i = _skip_ws(s, i)
        if s[i] == "}":
            return result, i + 1
        while True:
            k, i = _parse_flow(s, i, ":")
            i = _skip_ws(s, i)
            if s[i] != ":":
                raise ValueError("bad flow mapping")
            v, i = _parse_flow(s, i + 1, ",}")
            result[k] = v
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
                continue
            if s[i] == "}":
                return result, i + 1
            raise ValueError("bad flow mapping")
    if c == '"':
        return _parse_double_quoted(s, i)
    if c == "'":
        return _parse_single_quoted(s, i)
    j = i
    while j < len(s):
        if s[j] in stops:
            if s[j] != ":" or j + 1 >= len(s) or s[j + 1] in " \t":
                break
        j += 1
    return _plain_scalar(s[i:j]), j


def _scalar(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{\"'":
        v, _ = _parse_flow(t, 0, "")
        return v
    return _plain_scalar(t)


def _split_key(content):
    m = _KEY_RE.match(content)
    if not m:
        return None
    raw_key = m.group(1)
    if raw_key[0] in "'\"":
        key = _scalar(raw_key)
    else:
        key = raw_key.strip()
    rest = content[m.end(1) + 1:]
    return key, rest.strip()


def _parse_node(lines, i, indent):
    content = lines[i][1]
    if content == "-" or content.startswith("- "):
        return _parse_seq(lines, i, indent)
    if content[0] not in "[{\"'" and _split_key(content) is not None:
        return _parse_map(lines, i, indent)
    return _scalar(content), i + 1


def _parse_value_after_key(lines, i, indent, rest):
    if rest:
        return _scalar(rest), i + 1
    j = i + 1
    if j < len(lines):
        nind, ncontent = lines[j]
        if nind > indent or (nind == indent and (ncontent == "-" or ncontent.startswith("- "))):
            return _parse_node(lines, j, nind)
    return None, j


def _parse_map(lines, i, indent):
    result = {}
    while i < len(lines) and lines[i][0] == indent:
        content = lines[i][1]
        if content == "-" or content.startswith("- "):
            break
        kv = _split_key(content)
        if kv is None:
            raise ValueError("expected a mapping key: " + repr(content))
        key, rest = kv
        value, i = _parse_value_after_key(lines, i, indent, rest)
        result[key] = value
    return result, i


def _parse_seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent:
        content = lines[i][1]
        if not (content == "-" or content.startswith("- ")):
            break
        rest = content[1:]
        stripped = rest.lstrip(" ")
        if not stripped:
            j = i + 1
            if j < len(lines) and lines[j][0] > indent:
                value, i = _parse_node(lines, j, lines[j][0])
            else:
                value, i = None, j
            items.append(value)
            continue
        new_indent = indent + 1 + (len(rest) - len(stripped))
        lines[i] = (new_indent, stripped)
        value, i = _parse_node(lines, i, new_indent)
        items.append(value)
    return items, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        s = raw.rstrip()
        if s in ("---", "..."):
            continue
        if s.lstrip().startswith("#"):
            continue
        ind = len(s) - len(s.lstrip(" "))
        lines.append((ind, s.strip()))
    if not lines:
        return None
    value, i = _parse_node(lines, 0, lines[0][0])
    assert i == len(lines), "unparsed YAML remains at line " + repr(lines[i])
    return value


# ---------------------------------------------------------------------------
# Catalog fixture
# ---------------------------------------------------------------------------

def _column(name, type_):
    return {
        "name": name, "type": type_, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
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


def _entity(files):
    assert isinstance(files, dict)
    assert "core/customer.yml" in files, sorted(files)
    doc = parse_yaml(files["core/customer.yml"])
    assert isinstance(doc, dict)
    assert doc.get("version") == 1
    entities = doc["entities"]
    assert len(entities) == 1
    return entities[0]


def test_ac_rev_008_constraints_and_indexes_with_names():
    files = reverse_engineer.to_model_files(_catalog())
    entity = _entity(files)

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


def test_ac_rev_008_constraints_and_indexes_without_names():
    files = reverse_engineer.to_model_files(
        _catalog(), keep_constraint_names=False, keep_index_names=False,
    )
    entity = _entity(files)

    assert entity["unique_keys"] == [{"columns": ["email"]}]
    assert entity["checks"] == [{"expression": "age > 0"}]
    assert entity["indexes"] == [
        {"columns": ["email"], "unique": True},
        {"columns": ["age"]},
    ]