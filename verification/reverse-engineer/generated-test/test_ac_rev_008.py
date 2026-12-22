# hotdocs-criterion: sha256:262fd7a0861a948d519a85ec00cc5404d8b30b417f03f148869536855bc19a47
"""AC-REV-008: entity keys, order, and constraint names in reverse-engineered model files."""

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


def _load_manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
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
# Minimal YAML subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars). No third-party packages.
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")


def _plain(text):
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


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\", '"': '"', "/": "/", " ": " ", "a": "\a", "b": "\b", "e": "\x1b", "f": "\f", "v": "\v"}


def _read_double(s, pos):
    # s[pos] == '"'
    out = []
    i = pos + 1
    while i < len(s):
        c = s[i]
        if c == "\\":
            n = s[i + 1]
            if n == "x":
                out.append(chr(int(s[i + 2:i + 4], 16)))
                i += 4
                continue
            if n == "u":
                out.append(chr(int(s[i + 2:i + 6], 16)))
                i += 6
                continue
            if n == "U":
                out.append(chr(int(s[i + 2:i + 10], 16)))
                i += 10
                continue
            out.append(_ESCAPES.get(n, n))
            i += 2
            continue
        if c == '"':
            return "".join(out), i + 1
        out.append(c)
        i += 1
    raise ValueError("unterminated double-quoted string: " + repr(s))


def _read_single(s, pos):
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
    raise ValueError("unterminated single-quoted string: " + repr(s))


def _skip_ws(s, pos):
    while pos < len(s) and s[pos] in " \t":
        pos += 1
    return pos


def _flow_value(s, pos, stop_colon=False):
    pos = _skip_ws(s, pos)
    c = s[pos] if pos < len(s) else ""
    if c == "[":
        items = []
        pos = _skip_ws(s, pos + 1)
        if pos < len(s) and s[pos] == "]":
            return items, pos + 1
        while True:
            v, pos = _flow_value(s, pos)
            items.append(v)
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos = _skip_ws(s, pos + 1)
                if s[pos] == "]":
                    return items, pos + 1
                continue
            if s[pos] == "]":
                return items, pos + 1
            raise ValueError("bad flow sequence: " + repr(s))
    if c == "{":
        d = {}
        pos = _skip_ws(s, pos + 1)
        if pos < len(s) and s[pos] == "}":
            return d, pos + 1
        while True:
            k, pos = _flow_value(s, pos, stop_colon=True)
            pos = _skip_ws(s, pos)
            if s[pos] != ":":
                raise ValueError("bad flow mapping: " + repr(s))
            v, pos = _flow_value(s, pos + 1)
            d[k] = v
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos = _skip_ws(s, pos + 1)
                if s[pos] == "}":
                    return d, pos + 1
                continue
            if s[pos] == "}":
                return d, pos + 1
            raise ValueError("bad flow mapping: " + repr(s))
    if c == '"':
        return _read_double(s, pos)
    if c == "'":
        return _read_single(s, pos)
    start = pos
    while pos < len(s):
        ch = s[pos]
        if ch in ",]}":
            break
        if stop_colon and ch == ":" and (pos + 1 >= len(s) or s[pos + 1] in " ,]}"):
            break
        pos += 1
    return _plain(s[start:pos]), pos


def _scalar(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{\"'":
        v, pos = _flow_value(t, 0)
        rest = t[pos:].strip()
        if rest and not rest.startswith("#"):
            raise ValueError("trailing content after value: " + repr(t))
        return v
    # strip trailing comment
    m = re.search(r"\s#", t)
    if m:
        t = t[:m.start()]
    return _plain(t)


def _split_key(text):
    """Return (key, rest) if text is a mapping entry, else None."""
    if not text or text[0] in "[{":
        return None
    if text[0] in "\"'":
        reader = _read_double if text[0] == '"' else _read_single
        key, pos = reader(text, 0)
        pos = _skip_ws(text, pos)
        if pos < len(text) and text[pos] == ":" and (pos + 1 == len(text) or text[pos + 1] == " "):
            return key, text[pos + 1:].strip()
        return None
    i = 0
    while i < len(text):
        if text[i] == ":" and (i + 1 == len(text) or text[i + 1] == " "):
            return _plain(text[:i]), text[i + 1:].strip()
        if text[i] == " " and i + 1 < len(text) and text[i + 1] == "#":
            return None
        i += 1
    return None


def _is_seq(text):
    return text == "-" or text.startswith("- ")


def _parse_node(lines, i, ind):
    text = lines[i][1]
    if _is_seq(text):
        return _parse_seq(lines, i, ind)
    if _split_key(text) is not None:
        return _parse_map(lines, i, ind)
    return _scalar(text), i + 1


def _parse_seq(lines, i, ind):
    items = []
    while i < len(lines) and lines[i][0] == ind and _is_seq(lines[i][1]):
        text = lines[i][1]
        rest = text[1:].lstrip()
        if rest == "":
            if i + 1 < len(lines) and lines[i + 1][0] > ind:
                v, i = _parse_node(lines, i + 1, lines[i + 1][0])
            else:
                v, i = None, i + 1
            items.append(v)
            continue
        new_ind = ind + (len(text) - len(rest))
        lines[i] = (new_ind, rest)
        if _is_seq(rest) or _split_key(rest) is not None:
            v, i = _parse_node(lines, i, new_ind)
        else:
            v, i = _scalar(rest), i + 1
        items.append(v)
    return items, i


def _parse_map(lines, i, ind):
    d = {}
    while i < len(lines) and lines[i][0] == ind and not _is_seq(lines[i][1]):
        kv = _split_key(lines[i][1])
        if kv is None:
            raise ValueError("expected mapping entry: " + repr(lines[i][1]))
        key, rest = kv
        if rest and not rest.startswith("#"):
            d[key] = _scalar(rest)
            i += 1
            continue
        i += 1
        if i < len(lines) and lines[i][0] > ind:
            v, i = _parse_node(lines, i, lines[i][0])
        elif i < len(lines) and lines[i][0] == ind and _is_seq(lines[i][1]):
            v, i = _parse_seq(lines, i, ind)
        else:
            v = None
        d[key] = v
    return d, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        ind = len(raw) - len(raw.lstrip(" "))
        lines.append((ind, raw.strip()))
    if not lines:
        return None
    value, i = _parse_node(lines, 0, lines[0][0])
    assert i == len(lines), "unparsed YAML content remains"
    return value


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


def _column(name, type_):
    return {
        "name": name, "type": type_, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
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
    assert len(files) == 1, list(files)
    text = next(iter(files.values()))
    doc = parse_yaml(text)
    assert isinstance(doc, dict), text
    assert doc.get("version") == 1, text
    entities = doc.get("entities")
    assert isinstance(entities, list) and len(entities) == 1, text
    entity = entities[0]
    assert isinstance(entity, dict), text
    return entity, text


def test_ac_rev_008_entity_keys_and_constraint_names():
    mt = _load_manifest_types()
    catalog = _catalog(mt)

    files = reverse_engineer.to_model_files(catalog)
    entity, text = _entity(files)
    assert list(entity.keys()) == [
        "name", "schema", "columns", "unique_keys", "checks", "indexes",
    ], text
    assert entity["name"] == "customer", text
    assert entity["schema"] == "core", text
    assert entity["unique_keys"] == [{"name": "uq_email", "columns": ["email"]}], text
    assert entity["checks"] == [{"name": "ck_age", "expression": "age > 0"}], text
    assert entity["indexes"] == [
        {"name": "ix_u", "columns": ["email"], "unique": True},
        {"name": "ix_a", "columns": ["age"]},
    ], text

    files2 = reverse_engineer.to_model_files(catalog, keep_constraint_names=False)
    entity2, text2 = _entity(files2)
    assert entity2["unique_keys"] == [{"columns": ["email"]}], text2
    assert entity2["checks"] == [{"expression": "age > 0"}], text2
    assert entity2["indexes"] == [
        {"columns": ["email"], "unique": True},
        {"columns": ["age"]},
    ], text2