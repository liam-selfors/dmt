# hotdocs-criterion: sha256:9743112d847f60dc94b6b9e73f0b1d32d788b90ddae7890a2b33ed8a39e05055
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    candidates = [gen / slug]
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    raise AssertionError("dependency " + slug + " not found under " + str(gen))


def _load_dependency(slug):
    path, module_name = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (no third-party packages).
# ---------------------------------------------------------------------------


def _strip_comment(text):
    in_single = False
    in_double = False
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "\\" and in_double:
            i += 1
        elif ch == "#" and not in_single and not in_double:
            if i == 0 or text[i - 1] in " \t":
                return text[:i].rstrip()
        i += 1
    return text.rstrip()


def _plain_scalar(text):
    t = text.strip()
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
    try:
        if any(c.isdigit() for c in t):
            return float(t)
    except ValueError:
        pass
    return t


def _parse_quoted(text, pos):
    quote = text[pos]
    pos += 1
    out = []
    while pos < len(text):
        ch = text[pos]
        if quote == "'":
            if ch == "'":
                if pos + 1 < len(text) and text[pos + 1] == "'":
                    out.append("'")
                    pos += 2
                    continue
                return "".join(out), pos + 1
            out.append(ch)
            pos += 1
        else:
            if ch == "\\":
                nxt = text[pos + 1] if pos + 1 < len(text) else ""
                mapping = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "0": "\0"}
                out.append(mapping.get(nxt, nxt))
                pos += 2
                continue
            if ch == '"':
                return "".join(out), pos + 1
            out.append(ch)
            pos += 1
    raise ValueError("unterminated quoted scalar: " + text)


def _skip_ws(text, pos):
    while pos < len(text) and text[pos] in " \t":
        pos += 1
    return pos


def _parse_flow(text, pos):
    pos = _skip_ws(text, pos)
    ch = text[pos]
    if ch == "[":
        items = []
        pos = _skip_ws(text, pos + 1)
        if text[pos] == "]":
            return items, pos + 1
        while True:
            value, pos = _parse_flow(text, pos)
            items.append(value)
            pos = _skip_ws(text, pos)
            if text[pos] == ",":
                pos = _skip_ws(text, pos + 1)
                if text[pos] == "]":
                    return items, pos + 1
                continue
            if text[pos] == "]":
                return items, pos + 1
            raise ValueError("bad flow sequence: " + text)
    if ch == "{":
        result = {}
        pos = _skip_ws(text, pos + 1)
        if text[pos] == "}":
            return result, pos + 1
        while True:
            key, pos = _parse_flow_key(text, pos)
            pos = _skip_ws(text, pos)
            if text[pos] != ":":
                raise ValueError("bad flow mapping: " + text)
            value, pos = _parse_flow(text, pos + 1)
            result[key] = value
            pos = _skip_ws(text, pos)
            if text[pos] == ",":
                pos = _skip_ws(text, pos + 1)
                if text[pos] == "}":
                    return result, pos + 1
                continue
            if text[pos] == "}":
                return result, pos + 1
            raise ValueError("bad flow mapping: " + text)
    if ch in "'\"":
        return _parse_quoted(text, pos)
    start = pos
    while pos < len(text) and text[pos] not in ",]}":
        pos += 1
    return _plain_scalar(text[start:pos]), pos


def _parse_flow_key(text, pos):
    pos = _skip_ws(text, pos)
    if text[pos] in "'\"":
        return _parse_quoted(text, pos)
    start = pos
    while pos < len(text) and text[pos] not in ":,}":
        pos += 1
    return text[start:pos].strip(), pos


def _parse_inline_value(text):
    t = text.strip()
    if t == "":
        return None
    if t[0] in "[{":
        value, _ = _parse_flow(t, 0)
        return value
    if t[0] in "'\"":
        value, _ = _parse_quoted(t, 0)
        return value
    return _plain_scalar(t)


def _split_key(content):
    """Return (key, rest) if content is a mapping entry, else None."""
    if content[0] in "'\"":
        key, pos = _parse_quoted(content, 0)
        rest = content[pos:]
        if rest.startswith(":") and (len(rest) == 1 or rest[1] in " \t"):
            return key, rest[1:].strip()
        return None
    i = 0
    while i < len(content):
        if content[i] == ":" and (i + 1 == len(content) or content[i + 1] in " \t"):
            return content[:i].strip(), content[i + 1:].strip()
        if content[i] in "[{":
            return None
        i += 1
    return None


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _parse_block(lines, i, indent):
    ind, content = lines[i]
    if _is_seq_item(content):
        return _parse_seq(lines, i, ind)
    if _split_key(content) is not None:
        return _parse_map(lines, i, ind)
    return _parse_inline_value(content), i + 1


def _parse_seq(lines, i, ind):
    items = []
    while i < len(lines) and lines[i][0] == ind and _is_seq_item(lines[i][1]):
        content = lines[i][1]
        rest = content[1:]
        stripped = rest.lstrip(" ")
        if stripped == "":
            if i + 1 < len(lines) and lines[i + 1][0] > ind:
                value, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                value, i = None, i + 1
            items.append(value)
            continue
        offset = 1 + (len(rest) - len(stripped))
        lines[i] = (ind + offset, stripped)
        value, i = _parse_block(lines, i, ind + offset)
        items.append(value)
    return items, i


def _parse_map(lines, i, ind):
    result = {}
    while i < len(lines) and lines[i][0] == ind and not _is_seq_item(lines[i][1]):
        split = _split_key(lines[i][1])
        if split is None:
            raise ValueError("expected mapping entry: " + lines[i][1])
        key, rest = split
        if rest in ("|", "|-", "|+", ">", ">-", ">+"):
            i += 1
            block = []
            while i < len(lines) and lines[i][0] > ind:
                block.append(lines[i][1])
                i += 1
            joiner = "\n" if rest.startswith("|") else " "
            result[key] = joiner.join(block)
            continue
        if rest == "":
            if i + 1 < len(lines) and lines[i + 1][0] > ind:
                value, i = _parse_block(lines, i + 1, lines[i + 1][0])
            elif (
                i + 1 < len(lines)
                and lines[i + 1][0] == ind
                and _is_seq_item(lines[i + 1][1])
            ):
                value, i = _parse_seq(lines, i + 1, ind)
            else:
                value, i = None, i + 1
            result[key] = value
            continue
        result[key] = _parse_inline_value(rest)
        i += 1
    return result, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        if raw.strip() in ("---", "...") and not raw.startswith(" "):
            continue
        stripped = _strip_comment(raw)
        if stripped.strip() == "":
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append((indent, stripped.strip()))
    if not lines:
        return None
    value, _ = _parse_block(lines, 0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


def _column(name, type_text, nullable):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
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
    manifest_types = _load_dependency("manifest-types")
    uid = "table.core.customer"
    node = {
        "unique_id": uid,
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
            _column("id", "bigint", False),
            _column("email", "string(320)", True),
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
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {uid: node},
    }
    return manifest_types.manifest_from_dict(data)


def _find_customer_entity(files):
    key = None
    for k in files:
        if k.replace(os.sep, "/") == "core/customer.yml":
            key = k
    assert key is not None, "expected core/customer.yml in " + repr(sorted(files))
    doc = parse_yaml(files[key])
    assert isinstance(doc, dict), "model file did not parse to a mapping: " + repr(doc)
    entities = doc.get("entities") or []
    matches = [e for e in entities if isinstance(e, dict) and e.get("name") == "customer"]
    assert len(matches) == 1, "expected one customer entity, got " + repr(entities)
    return matches[0], files[key]


def test_ac_rev_003_constraint_names_omitted_when_not_kept():
    catalog = _catalog()

    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=False)

    assert isinstance(files, dict)
    entity, text = _find_customer_entity(files)

    assert entity.get("primary_key") == ["id"], (
        "primary_key should be the short list form; file was:\n" + text
    )

    indexes = entity.get("indexes")
    assert isinstance(indexes, list) and len(indexes) == 1, (
        "expected exactly one index; file was:\n" + text
    )
    index = indexes[0]
    assert isinstance(index, dict)
    assert "name" not in index, "index must have no name key; file was:\n" + text
    assert index.get("columns") == ["email"], "file was:\n" + text

    assert "pk_customer" not in text
    assert "ix_c" not in text