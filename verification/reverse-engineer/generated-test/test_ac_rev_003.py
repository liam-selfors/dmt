# hotdocs-criterion: sha256:084e8acfe78e10243f350c9b0a7a455cb910192322d05c98e5b7d57e12d6a0da
"""AC-REV-003: constraint names follow keep_constraint_names, index names follow keep_index_names."""

import importlib.util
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
# plain and quoted scalars). No third-party packages.
# ---------------------------------------------------------------------------

def _prepare_lines(text):
    out = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        out.append(raw.rstrip())
    return out


def _indent_of(line):
    return len(line) - len(line.lstrip(" "))


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _split_key(content):
    """Return (key, rest) if content is a mapping entry, else None."""
    if content.startswith("'") or content.startswith('"'):
        quote = content[0]
        i = 1
        while i < len(content):
            if content[i] == quote:
                if quote == "'" and i + 1 < len(content) and content[i + 1] == "'":
                    i += 2
                    continue
                break
            if quote == '"' and content[i] == "\\":
                i += 2
                continue
            i += 1
        key_text = content[: i + 1]
        after = content[i + 1:]
        if after == ":" or after.startswith(": "):
            return _parse_scalar(key_text), after[1:].strip()
        return None
    if content.startswith("[") or content.startswith("{"):
        return None
    idx = content.find(": ")
    if content.endswith(":") and (idx == -1 or idx > len(content) - 1):
        return content[:-1].strip(), ""
    if idx == -1:
        if content.endswith(":"):
            return content[:-1].strip(), ""
        return None
    return content[:idx].strip(), content[idx + 2:].strip()


def _split_flow(inner):
    parts = []
    depth = 0
    quote = None
    cur = ""
    i = 0
    while i < len(inner):
        ch = inner[i]
        if quote:
            cur += ch
            if ch == quote:
                if quote == "'" and i + 1 < len(inner) and inner[i + 1] == "'":
                    cur += inner[i + 1]
                    i += 2
                    continue
                quote = None
            elif quote == '"' and ch == "\\" and i + 1 < len(inner):
                cur += inner[i + 1]
                i += 2
                continue
        elif ch in ("'", '"'):
            quote = ch
            cur += ch
        elif ch in "[{":
            depth += 1
            cur += ch
        elif ch in "]}":
            depth -= 1
            cur += ch
        elif ch == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
        i += 1
    if cur.strip():
        parts.append(cur.strip())
    return parts


def _parse_scalar(text):
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        return [_parse_scalar(p) for p in _split_flow(text[1:-1])]
    if text.startswith("{") and text.endswith("}"):
        result = {}
        for part in _split_flow(text[1:-1]):
            kv = _split_key(part)
            if kv is None:
                result[_parse_scalar(part)] = None
            else:
                result[kv[0]] = _parse_scalar(kv[1]) if kv[1] else None
        return result
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        body = text[1:-1]
        out = ""
        i = 0
        escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "0": "\0"}
        while i < len(body):
            ch = body[i]
            if ch == "\\" and i + 1 < len(body):
                out += escapes.get(body[i + 1], body[i + 1])
                i += 2
                continue
            out += ch
            i += 1
        return out
    if text in ("", "~", "null", "Null", "NULL"):
        return None
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    return text


def _parse_block(lines, i, indent):
    content = lines[i][indent:]
    if _is_seq_item(content):
        items = []
        while i < len(lines) and _indent_of(lines[i]) == indent and _is_seq_item(lines[i][indent:]):
            item_content = lines[i][indent:]
            if item_content == "-":
                i += 1
                if i < len(lines) and _indent_of(lines[i]) > indent:
                    value, i = _parse_block(lines, i, _indent_of(lines[i]))
                else:
                    value = None
                items.append(value)
            else:
                lines[i] = " " * (indent + 2) + item_content[2:].lstrip(" ")
                value, i = _parse_block(lines, i, indent + 2)
                items.append(value)
        return items, i
    kv = _split_key(content)
    if kv is None:
        return _parse_scalar(content), i + 1
    mapping = {}
    while i < len(lines) and _indent_of(lines[i]) == indent:
        entry = lines[i][indent:]
        if _is_seq_item(entry):
            break
        kv = _split_key(entry)
        if kv is None:
            break
        key, rest = kv
        i += 1
        if rest:
            mapping[key] = _parse_scalar(rest)
        elif i < len(lines) and _indent_of(lines[i]) > indent:
            mapping[key], i = _parse_block(lines, i, _indent_of(lines[i]))
        elif i < len(lines) and _indent_of(lines[i]) == indent and _is_seq_item(lines[i][indent:]):
            mapping[key], i = _parse_block(lines, i, indent)
        else:
            mapping[key] = None
    return mapping, i


def parse_yaml(text):
    lines = _prepare_lines(text)
    if not lines:
        return None
    value, _ = _parse_block(lines, 0, _indent_of(lines[0]))
    return value


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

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
            {"name": "id", "type": "bigint", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None, "tags": [],
             "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "email", "type": "string(320)", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None, "tags": [],
             "accepted_values": None, "meta": {}, "renamed_from": None},
        ],
        "primary_key": {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [{"name": "ix_c", "columns": ["email"], "unique": False}],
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


def _customer_entity(files):
    assert isinstance(files, dict)
    keys = [k for k in files if str(k).replace("\\", "/").endswith("customer.yml")]
    assert keys, "no customer model file in " + repr(list(files))
    key = "core/customer.yml" if "core/customer.yml" in files else keys[0]
    doc = parse_yaml(files[key])
    assert isinstance(doc, dict), repr(files[key])
    entities = doc.get("entities") or []
    matches = [e for e in entities if isinstance(e, dict) and e.get("name") == "customer"]
    assert len(matches) == 1, repr(files[key])
    return matches[0], files[key]


def _only_index(entity, text):
    indexes = entity.get("indexes") or []
    assert len(indexes) == 1, text
    assert indexes[0].get("columns") == ["email"], text
    return indexes[0]


def test_constraint_names_off_index_names_kept():
    entity, text = _customer_entity(
        reverse_engineer.to_model_files(_catalog(), keep_constraint_names=False))
    assert entity.get("primary_key") == ["id"], text
    assert _only_index(entity, text).get("name") == "ix_c", text


def test_constraint_and_index_names_off():
    entity, text = _customer_entity(
        reverse_engineer.to_model_files(
            _catalog(), keep_constraint_names=False, keep_index_names=False))
    assert entity.get("primary_key") == ["id"], text
    assert "name" not in _only_index(entity, text), text


def test_constraint_names_on_index_names_off():
    entity, text = _customer_entity(
        reverse_engineer.to_model_files(
            _catalog(), keep_constraint_names=True, keep_index_names=False))
    assert entity.get("primary_key") == {"columns": ["id"], "name": "pk_customer"}, text
    assert "name" not in _only_index(entity, text), text