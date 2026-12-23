# hotdocs-criterion: sha256:4581775632b24b235e821d5449219c8bfce7794285b6c930b21bb1a7fe577712
import importlib.util
import json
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


# --------------------------------------------------------------------------
# Minimal YAML subset parser (block mappings/sequences, flow collections of
# scalars, plain and quoted scalars). No third-party packages are used.
# --------------------------------------------------------------------------

def _split_flow(text):
    parts = []
    depth = 0
    quote = None
    cur = ""
    for ch in text:
        if quote:
            cur += ch
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            cur += ch
            continue
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
            continue
        cur += ch
    if cur.strip():
        parts.append(cur.strip())
    return parts


def _scalar(text):
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        return [_scalar(p) for p in _split_flow(text[1:-1])]
    if text.startswith("{") and text.endswith("}"):
        out = {}
        for p in _split_flow(text[1:-1]):
            k, _, v = p.partition(":")
            out[_scalar(k)] = _scalar(v)
        return out
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return json.loads(text)
    low = text.lower()
    if low in ("true",):
        return True
    if low in ("false",):
        return False
    if low in ("null", "~", ""):
        return None
    if re.fullmatch(r"[-+]?\d+", text):
        return int(text)
    if re.fullmatch(r"[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?", text):
        return float(text)
    return text


_KEY_RE = re.compile(r"^('[^']*'|\"[^\"]*\"|[^'\"\s\[\]{}#-][^:]*?|-[^\s:][^:]*?):(?:\s+(.*))?$")


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _parse_block(lines, i, indent):
    if _is_seq(lines[i][1]):
        return _parse_seq(lines, i, indent)
    return _parse_map(lines, i, indent)


def _parse_seq(lines, i, indent):
    out = []
    while i < len(lines) and lines[i][0] == indent and _is_seq(lines[i][1]):
        content = lines[i][1]
        rest = content[1:]
        stripped = rest.lstrip(" ")
        if stripped == "":
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                val, i = _parse_block(lines, i, lines[i][0])
            else:
                val = None
            out.append(val)
            continue
        offset = 1 + (len(rest) - len(stripped))
        if _is_seq(stripped) or (
            stripped[0] not in "'\"[{" and _KEY_RE.match(stripped)
        ):
            lines[i] = (indent + offset, stripped)
            val, i = _parse_block(lines, i, indent + offset)
            out.append(val)
            continue
        out.append(_scalar(stripped))
        i += 1
    return out, i


def _parse_map(lines, i, indent):
    out = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq(lines[i][1]):
        m = _KEY_RE.match(lines[i][1])
        assert m, "unparseable YAML line: " + repr(lines[i][1])
        key = _scalar(m.group(1))
        value = m.group(2)
        i += 1
        if value is None or value.strip() == "":
            if i < len(lines) and lines[i][0] > indent:
                val, i = _parse_block(lines, i, lines[i][0])
            elif i < len(lines) and lines[i][0] == indent and _is_seq(lines[i][1]):
                val, i = _parse_seq(lines, i, indent)
            else:
                val = None
        else:
            val = _scalar(value)
        out[key] = val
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
    assert lines, "empty YAML"
    val, i = _parse_block(lines, 0, lines[0][0])
    assert i == len(lines), "trailing YAML not parsed: " + repr(lines[i:])
    return val


# --------------------------------------------------------------------------


def _column(name, type_):
    return {
        "name": name, "type": type_, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _catalog():
    mt = _load_manifest_types()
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
    assert "core/customer.yml" in files, list(files)
    doc = parse_yaml(files["core/customer.yml"])
    assert doc["version"] == 1
    entities = doc["entities"]
    assert isinstance(entities, list) and len(entities) == 1
    return entities[0]


def test_ac_rev_008_keys_order_and_constraint_values_with_names():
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


def test_ac_rev_008_names_left_out_without_keep_names():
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