# hotdocs-criterion: sha256:f13c277938deedca3339668845cdee5a3a75ca8d1fd433846f8c5079742b89cc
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
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (no third-party imports allowed).
# ---------------------------------------------------------------------------

def _split_top(text, sep=","):
    parts, depth, cur, quote = [], 0, "", None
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
        if ch == sep and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur)
    return [p.strip() for p in parts]


def _find_colon(text):
    """Index of the key/value separating colon, or -1."""
    quote = None
    depth = 0
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            if i == 0:
                quote = ch
            continue
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == ":" and depth == 0 and (i + 1 == len(text) or text[i + 1] == " "):
            return i
    return -1


def _scalar(text):
    t = text.strip()
    if t == "":
        return None
    if t.startswith("[") and t.endswith("]"):
        inner = t[1:-1].strip()
        return [_scalar(p) for p in _split_top(inner)] if inner else []
    if t.startswith("{") and t.endswith("}"):
        inner = t[1:-1].strip()
        out = {}
        if inner:
            for p in _split_top(inner):
                c = _find_colon(p)
                if c < 0:
                    out[_scalar(p)] = None
                else:
                    out[_scalar(p[:c])] = _scalar(p[c + 1:])
        return out
    if len(t) >= 2 and t[0] == "'" and t[-1] == "'":
        return t[1:-1].replace("''", "'")
    if len(t) >= 2 and t[0] == '"' and t[-1] == '"':
        return t[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    if t in ("null", "Null", "NULL", "~"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?\d+", t):
        return int(t)
    return t


def _prep(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append([indent, raw.rstrip()[indent:]])
    return lines


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _parse_block(lines, i, ind):
    if _is_seq(lines[i][1]):
        return _parse_seq(lines, i, ind)
    return _parse_map(lines, i, ind)


def _parse_block_scalar(lines, i, ind):
    out = []
    while i < len(lines) and lines[i][0] > ind:
        out.append(lines[i][1])
        i += 1
    return "\n".join(out), i


def _parse_seq(lines, i, ind):
    result = []
    while i < len(lines) and lines[i][0] == ind and _is_seq(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip()
        if rest == "":
            if i + 1 < len(lines) and lines[i + 1][0] > ind:
                val, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                val, i = None, i + 1
            result.append(val)
            continue
        new_ind = ind + (len(content) - len(rest))
        if _is_seq(rest) or (_find_colon(rest) >= 0 and not rest.startswith(("[", "{"))):
            lines[i] = [new_ind, rest]
            val, i = _parse_block(lines, i, new_ind)
            result.append(val)
        else:
            result.append(_scalar(rest))
            i += 1
    return result, i


def _parse_map(lines, i, ind):
    result = {}
    while i < len(lines) and lines[i][0] == ind and not _is_seq(lines[i][1]):
        content = lines[i][1]
        c = _find_colon(content)
        assert c >= 0, "unparseable YAML line: " + repr(content)
        key = _scalar(content[:c])
        rest = content[c + 1:].strip()
        i += 1
        if rest in ("|", ">", "|-", ">-", "|+", ">+"):
            val, i = _parse_block_scalar(lines, i, ind)
        elif rest == "":
            if i < len(lines) and (
                lines[i][0] > ind or (lines[i][0] == ind and _is_seq(lines[i][1]))
            ):
                val, i = _parse_block(lines, i, lines[i][0])
            else:
                val = None
        else:
            val = _scalar(rest)
        result[key] = val
    return result, i


def parse_yaml(text):
    lines = _prep(text)
    if not lines:
        return None
    val, _ = _parse_block(lines, 0, lines[0][0])
    return val


# ---------------------------------------------------------------------------


def _column(name, type_, nullable):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _catalog_dict():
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
    return {
        "metadata": {
            "dmt_schema_version": 1, "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test-invocation",
        },
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }


def test_constraint_names_omitted_when_keep_constraint_names_false():
    manifest_types = _load_manifest_types()
    catalog = manifest_types.manifest_from_dict(_catalog_dict())

    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=False)

    assert isinstance(files, dict)
    keys = [k for k in files if k.replace("\\", "/").endswith("customer.yml")]
    assert len(keys) == 1, "expected one customer model file, got " + repr(list(files))
    assert keys[0].replace("\\", "/") == "core/customer.yml"
    text = files[keys[0]]

    # Neither constraint name may appear anywhere in the output.
    assert "pk_customer" not in text
    assert "ix_c" not in text

    doc = parse_yaml(text)
    assert isinstance(doc, dict)
    assert doc.get("version") == 1
    entities = doc.get("entities") or []
    matching = [e for e in entities if isinstance(e, dict) and e.get("name") == "customer"]
    assert len(matching) == 1, "customer entity not found in " + repr(doc)
    entity = matching[0]

    assert entity.get("primary_key") == ["id"]

    indexes = entity.get("indexes") or []
    assert len(indexes) == 1
    index = indexes[0]
    assert isinstance(index, dict)
    assert index.get("columns") == ["email"]
    assert "name" not in index