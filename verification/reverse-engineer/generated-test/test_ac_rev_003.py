# hotdocs-criterion: sha256:8c39ffc78f7835d67e2f987ecedd9d66fd04d9e5c9980ca639aa5e78bd3a237d
"""AC-REV-003: with keep_constraint_names False, constraint names are omitted.

Given a catalog with table core.customer (columns id bigint not null,
email string(320); primary key pk_customer [id]; index ix_c [email])
When to_model_files is called with keep_constraint_names False
Then primary_key is ["id"] and the index has no name key
"""

import importlib.util
import os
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


def _gen_dir():
    for p in Path(reverse_engineer.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return Path.cwd() / "gen"


def _load_manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML-subset reader (block mappings/sequences, flow collections,
# plain and quoted scalars). No third-party packages.
# ---------------------------------------------------------------------------

def _strip_comment(text):
    out = []
    quote = None
    for i, ch in enumerate(text):
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            continue
        if ch == "#" and (i == 0 or text[i - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


def _split_key(content):
    """Return (key, rest) if content is a 'key: value' / 'key:' line, else None."""
    quote = None
    depth = 0
    for i, ch in enumerate(content):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            continue
        if ch in "[{":
            depth += 1
            continue
        if ch in "]}":
            depth -= 1
            continue
        if ch == ":" and depth == 0 and (i + 1 == len(content) or content[i + 1] == " "):
            key = content[:i].strip()
            return _scalar(key), content[i + 1:].strip()
    return None


def _scalar(text):
    t = text.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"'):
        inner = t[1:-1]
        if t[0] == "'":
            return inner.replace("''", "'")
        return inner.replace('\\"', '"').replace("\\\\", "\\")
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    try:
        return int(t)
    except ValueError:
        pass
    return t


def _flow(text, pos):
    """Parse a flow value starting at text[pos]; return (value, new_pos)."""
    while pos < len(text) and text[pos] == " ":
        pos += 1
    if pos < len(text) and text[pos] == "[":
        pos += 1
        items = []
        while True:
            while pos < len(text) and text[pos] in " ,":
                pos += 1
            if pos < len(text) and text[pos] == "]":
                return items, pos + 1
            value, pos = _flow(text, pos)
            items.append(value)
    if pos < len(text) and text[pos] == "{":
        pos += 1
        result = {}
        while True:
            while pos < len(text) and text[pos] in " ,":
                pos += 1
            if pos < len(text) and text[pos] == "}":
                return result, pos + 1
            key, pos = _flow_atom(text, pos, key_mode=True)
            while pos < len(text) and text[pos] in " :":
                pos += 1
            value, pos = _flow(text, pos)
            result[key] = value
    return _flow_atom(text, pos, key_mode=False)


def _flow_atom(text, pos, key_mode):
    while pos < len(text) and text[pos] == " ":
        pos += 1
    if pos < len(text) and text[pos] in ("'", '"'):
        q = text[pos]
        end = pos + 1
        while end < len(text):
            if text[end] == q:
                if q == "'" and end + 1 < len(text) and text[end + 1] == "'":
                    end += 2
                    continue
                break
            end += 1
        return _scalar(text[pos:end + 1]), end + 1
    end = pos
    stops = ",]}" + (":" if key_mode else "")
    while end < len(text) and text[end] not in stops:
        end += 1
    return _scalar(text[pos:end]), end


def _value(rest):
    if rest.startswith("[") or rest.startswith("{"):
        value, _ = _flow(rest, 0)
        return value
    return _scalar(rest)


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = _strip_comment(raw)
        if not stripped.strip() or stripped.strip() in ("---", "..."):
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append([indent, stripped.strip()])
    if not lines:
        return None
    value, _ = _block(lines, 0, lines[0][0])
    return value


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _block(lines, i, indent):
    if _is_seq(lines[i][1]):
        return _seq(lines, i, indent)
    return _map(lines, i, indent)


def _child(lines, i, parent_indent, allow_same_indent_seq):
    if i < len(lines):
        ind, content = lines[i]
        if ind > parent_indent or (allow_same_indent_seq and ind == parent_indent and _is_seq(content)):
            return _block(lines, i, ind)
    return None, i


def _map(lines, i, indent):
    result = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq(lines[i][1]):
        split = _split_key(lines[i][1])
        assert split is not None, "unparseable YAML line: " + repr(lines[i][1])
        key, rest = split
        i += 1
        if rest == "":
            value, i = _child(lines, i, indent, True)
        else:
            value = _value(rest)
        result[key] = value
    return result, i


def _seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip(" ")
        if rest == "":
            value, i = _child(lines, i + 1, indent, False)
            items.append(value)
            continue
        if not (rest.startswith("[") or rest.startswith("{")) and _split_key(rest) is not None:
            new_indent = indent + (len(content) - len(rest))
            lines[i] = [new_indent, rest]
            value, i = _map(lines, i, new_indent)
            items.append(value)
            continue
        items.append(_value(rest))
        i += 1
    return items, i


# ---------------------------------------------------------------------------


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
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }
    return mt.manifest_from_dict(d)


def _find_entity(files, name):
    preferred = "core/customer.yml"
    keys = [preferred] if preferred in files else sorted(files)
    for key in keys:
        data = parse_yaml(files[key])
        if not isinstance(data, dict):
            continue
        for ent in data.get("entities") or []:
            if isinstance(ent, dict) and str(ent.get("name", "")).lower() == name:
                return key, ent
    raise AssertionError("no entity 'customer' found in " + repr(sorted(files)))


def test_ac_rev_003_names_omitted_when_keep_constraint_names_false():
    mt = _load_manifest_types()
    catalog = _catalog(mt)

    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=False)

    assert isinstance(files, dict)
    assert "core/customer.yml" in files, sorted(files)

    _, entity = _find_entity(files, "customer")

    # primary_key is the short form ["id"]
    assert entity.get("primary_key") == ["id"], entity.get("primary_key")

    # the index has no name key
    indexes = entity.get("indexes")
    assert isinstance(indexes, list) and len(indexes) == 1, indexes
    index = indexes[0]
    assert isinstance(index, dict), index
    assert index.get("columns") == ["email"], index
    assert "name" not in index, index

    # neither introspected name leaks into the file
    text = files["core/customer.yml"]
    assert "pk_customer" not in text
    assert "ix_c" not in text