# hotdocs-criterion: sha256:35af674ba8631a29e1639f696689dd65375726a2249543c1316f2594d1a8735a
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


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "manifest_from_dict"):
        return existing
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (block mappings/sequences, flow lists/maps,
# plain and quoted scalars). No third-party packages.
# ---------------------------------------------------------------------------

def _strip_comment(text):
    out = []
    quote = None
    for idx, ch in enumerate(text):
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            continue
        if ch == "#" and (idx == 0 or text[idx - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


def _prepare(text):
    lines = []
    for raw in text.splitlines():
        if not raw.strip():
            lines.append(None)
            continue
        stripped = raw.lstrip(" ")
        if stripped.startswith("#"):
            continue
        if stripped.strip() in ("---", "..."):
            continue
        indent = len(raw) - len(stripped)
        content = _strip_comment(stripped)
        if not content:
            continue
        lines.append([indent, content, raw])
    return lines


def _split_top(text, sep):
    parts = []
    depth = 0
    quote = None
    cur = []
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            cur.append(ch)
            continue
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    parts.append("".join(cur))
    return parts


def _find_key_sep(text):
    quote = None
    depth = 0
    for idx, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            continue
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == ":" and depth == 0:
            if idx == len(text) - 1 or text[idx + 1] == " ":
                return idx
    return -1


def _scalar(text):
    text = text.strip()
    if text == "":
        return None
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_scalar(p) for p in _split_top(inner, ",") if p.strip() != ""]
    if text.startswith("{") and text.endswith("}"):
        inner = text[1:-1].strip()
        result = {}
        if not inner:
            return result
        for part in _split_top(inner, ","):
            if not part.strip():
                continue
            k = _find_key_sep(part.strip())
            p = part.strip()
            if k < 0:
                result[_scalar(p)] = None
            else:
                result[_scalar(p[:k])] = _scalar(p[k + 1:])
        return result
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        body = text[1:-1]
        if text[0] == "'":
            return body.replace("''", "'")
        return body.replace('\\"', '"').replace("\\\\", "\\")
    low = text.lower()
    if low in ("null", "~"):
        return None
    if low == "true":
        return True
    if low == "false":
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


def _next(lines, i):
    while i < len(lines) and lines[i] is None:
        i += 1
    return i


def _block_scalar(lines, i, parent_indent):
    collected = []
    while i < len(lines):
        if lines[i] is None:
            collected.append("")
            i += 1
            continue
        if lines[i][0] <= parent_indent:
            break
        collected.append(lines[i][2].strip())
        i += 1
    return "\n".join(collected).strip(), i


def _value_after_key(lines, i, indent, rest):
    if rest in ("|", ">", "|-", ">-", "|+", ">+"):
        return _block_scalar(lines, i, indent)
    if rest != "":
        return _scalar(rest), i
    j = _next(lines, i)
    if j < len(lines):
        nind, ntext = lines[j][0], lines[j][1]
        if nind > indent or (nind == indent and (ntext == "-" or ntext.startswith("- "))):
            return _parse_block(lines, j, nind)
    return None, i


def _parse_block(lines, i, indent):
    i = _next(lines, i)
    text = lines[i][1]
    if text == "-" or text.startswith("- "):
        return _parse_seq(lines, i, indent)
    return _parse_map(lines, i, indent)


def _parse_seq(lines, i, indent):
    result = []
    while True:
        i = _next(lines, i)
        if i >= len(lines):
            break
        ind, text = lines[i][0], lines[i][1]
        if ind != indent or not (text == "-" or text.startswith("- ")):
            break
        rest = text[1:].strip()
        if rest == "":
            j = _next(lines, i + 1)
            if j < len(lines) and lines[j][0] > indent:
                value, i = _parse_block(lines, j, lines[j][0])
            else:
                value, i = None, i + 1
            result.append(value)
            continue
        is_flow_or_quoted = rest[0] in "[{'\""
        if not is_flow_or_quoted and _find_key_sep(rest) >= 0:
            new_indent = ind + (len(text) - len(rest))
            lines[i] = [new_indent, rest, lines[i][2]]
            value, i = _parse_map(lines, i, new_indent)
            result.append(value)
            continue
        if rest[0] in "'\"" and _find_key_sep(rest) >= 0 and not (
            rest[-1] == rest[0] and _find_key_sep(rest) > len(rest) - 2
        ):
            k = _find_key_sep(rest)
            if not (len(rest) >= 2 and rest[0] == rest[-1] and k >= len(rest) - 1):
                new_indent = ind + (len(text) - len(rest))
                lines[i] = [new_indent, rest, lines[i][2]]
                value, i = _parse_map(lines, i, new_indent)
                result.append(value)
                continue
        result.append(_scalar(rest))
        i += 1
    return result, i


def _parse_map(lines, i, indent):
    result = {}
    while True:
        i = _next(lines, i)
        if i >= len(lines):
            break
        ind, text = lines[i][0], lines[i][1]
        if ind != indent or text == "-" or text.startswith("- "):
            break
        k = _find_key_sep(text)
        if k < 0:
            raise AssertionError("unparseable YAML line: " + repr(text))
        key = _scalar(text[:k])
        rest = text[k + 1:].strip()
        value, i = _value_after_key(lines, i + 1, indent, rest)
        result[key] = value
    return result, i


def parse_yaml(text):
    lines = _prepare(text)
    i = _next(lines, 0)
    if i >= len(lines):
        return None
    value, _ = _parse_block(lines, i, lines[i][0])
    return value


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


def _catalog(mt):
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
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {uid: node},
    }
    return mt.manifest_from_dict(data)


def test_ac_rev_003_constraint_names_omitted():
    mt = _manifest_types()
    catalog = _catalog(mt)

    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=False)

    assert isinstance(files, dict)
    assert "core/customer.yml" in files, sorted(files)
    text = files["core/customer.yml"]

    assert "pk_customer" not in text
    assert "ix_c" not in text

    doc = parse_yaml(text)
    assert isinstance(doc, dict)
    entities = doc.get("entities") or []
    matches = [e for e in entities if isinstance(e, dict) and e.get("name") == "customer"]
    assert len(matches) == 1, entities
    entity = matches[0]

    pk = entity.get("primary_key")
    assert isinstance(pk, list), pk
    assert [str(c) for c in pk] == ["id"]

    indexes = entity.get("indexes")
    assert isinstance(indexes, list) and len(indexes) == 1, indexes
    index = indexes[0]
    assert isinstance(index, dict), index
    assert "name" not in index
    assert [str(c) for c in index.get("columns")] == ["email"]