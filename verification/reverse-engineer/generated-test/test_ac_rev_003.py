# hotdocs-criterion: sha256:8d724986773149bc20e264d775467fdc4269ee2c18d15827ceeaccefe02e98ad
"""AC-REV-003: keep_constraint_names and keep_index_names decide, each on its
own, whether key names and index names are written to the model files."""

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


def _manifest_types():
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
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
# A minimal YAML reader (block mappings/sequences, flow collections, scalars),
# enough for the model files this test reads. No third-party package is used.
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)([eE][-+]?[0-9]+)?$")


def _strip_comment(line):
    quote = None
    for idx, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "#" and (idx == 0 or line[idx - 1] in " \t"):
            return line[:idx]
    return line


def _plain_scalar(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if _INT_RE.match(s):
        return int(s)
    if _FLOAT_RE.match(s):
        return float(s)
    return s


def _quoted(s, i):
    q = s[i]
    i += 1
    out = []
    while i < len(s):
        ch = s[i]
        if q == "'":
            if ch == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                return "".join(out), i + 1
            out.append(ch)
            i += 1
        else:
            if ch == "\\" and i + 1 < len(s):
                nxt = s[i + 1]
                mapping = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "r": "\r", "0": "\0"}
                if nxt in mapping:
                    out.append(mapping[nxt])
                    i += 2
                    continue
                if nxt == "u" and i + 5 < len(s):
                    out.append(json.loads('"' + s[i:i + 6] + '"'))
                    i += 6
                    continue
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                return "".join(out), i + 1
            out.append(ch)
            i += 1
    raise ValueError("unterminated quoted scalar: " + repr(s))


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _flow(s, i):
    i = _skip_ws(s, i)
    if i >= len(s):
        return None, i
    ch = s[i]
    if ch == "[":
        i += 1
        items = []
        while True:
            i = _skip_ws(s, i)
            if i < len(s) and s[i] == "]":
                return items, i + 1
            val, i = _flow(s, i)
            items.append(val)
            i = _skip_ws(s, i)
            if i < len(s) and s[i] == ",":
                i += 1
            elif i < len(s) and s[i] == "]":
                return items, i + 1
            elif i >= len(s):
                raise ValueError("unterminated flow sequence: " + repr(s))
    if ch == "{":
        i += 1
        out = {}
        while True:
            i = _skip_ws(s, i)
            if i < len(s) and s[i] == "}":
                return out, i + 1
            key, i = _flow(s, i)
            i = _skip_ws(s, i)
            val = None
            if i < len(s) and s[i] == ":":
                val, i = _flow(s, i + 1)
            out[key] = val
            i = _skip_ws(s, i)
            if i < len(s) and s[i] == ",":
                i += 1
            elif i < len(s) and s[i] == "}":
                return out, i + 1
            elif i >= len(s):
                raise ValueError("unterminated flow mapping: " + repr(s))
    if ch in ("'", '"'):
        return _quoted(s, i)
    start = i
    while i < len(s):
        c = s[i]
        if c in ",]}":
            break
        if c == ":" and (i + 1 >= len(s) or s[i + 1] in " ,]}"):
            break
        i += 1
    return _plain_scalar(s[start:i]), i


def _inline(s):
    s = s.strip()
    if not s:
        return None
    if s[0] in "[{":
        val, _ = _flow(s, 0)
        return val
    if s[0] in ("'", '"'):
        val, _ = _quoted(s, 0)
        return val
    return _plain_scalar(s)


def _split_key(content):
    quote = None
    depth = 0
    for idx, ch in enumerate(content):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == ":" and depth == 0 and (idx + 1 == len(content) or content[idx + 1] == " "):
            return content[:idx], content[idx + 1:].strip()
    return None, None


def _balance(s):
    quote = None
    depth = 0
    for ch in s:
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
    return depth


def _is_seq_line(content):
    return content == "-" or content.startswith("- ")


def _block(lines, i, indent):
    content = lines[i][1]
    if _is_seq_line(content):
        return _seq(lines, i, indent)
    key, _ = _split_key(content)
    if key is None:
        return _inline(content), i + 1
    return _map(lines, i, indent)


def _seq(lines, i, indent):
    out = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_line(lines[i][1]):
        content = lines[i][1]
        if content == "-":
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                val, i = _block(lines, i + 1, lines[i + 1][0])
            else:
                val, i = None, i + 1
        else:
            rest = content[1:]
            stripped = rest.lstrip(" ")
            offset = 1 + len(rest) - len(stripped)
            lines[i] = [indent + offset, stripped]
            val, i = _block(lines, i, indent + offset)
        out.append(val)
    return out, i


def _map(lines, i, indent):
    out = {}
    while i < len(lines) and lines[i][0] == indent:
        content = lines[i][1]
        if _is_seq_line(content):
            break
        key_text, value_text = _split_key(content)
        if key_text is None:
            break
        key = _inline(key_text)
        i += 1
        if value_text == "":
            if i < len(lines) and (
                lines[i][0] > indent or (lines[i][0] == indent and _is_seq_line(lines[i][1]))
            ):
                val, i = _block(lines, i, lines[i][0])
            else:
                val = None
        elif value_text[0] in "|>":
            parts = []
            while i < len(lines) and lines[i][0] > indent:
                parts.append(lines[i][1])
                i += 1
            val = ("\n" if value_text[0] == "|" else " ").join(parts)
        elif value_text[0] in "[{" and _balance(value_text) > 0:
            while _balance(value_text) > 0 and i < len(lines):
                value_text = value_text + " " + lines[i][1]
                i += 1
            val = _inline(value_text)
        else:
            val = _inline(value_text)
        out[key] = val
    return out, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        s = _strip_comment(raw).rstrip()
        if not s.strip() or s.strip() in ("---", "..."):
            continue
        lines.append([len(s) - len(s.lstrip(" ")), s.strip()])
    if not lines:
        return None
    val, _ = _block(lines, 0, lines[0][0])
    return val


# ---------------------------------------------------------------------------
# Fixture and helpers
# ---------------------------------------------------------------------------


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
            {
                "name": "id",
                "type": "bigint",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
            {
                "name": "email",
                "type": "string(320)",
                "nullable": True,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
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
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }
    return mt.manifest_from_dict(d)


def _customer_entity(files):
    assert isinstance(files, dict)
    text = files.get("core/customer.yml")
    if text is None:
        matches = [
            v for k, v in files.items() if str(k).replace("\\", "/").endswith("customer.yml")
        ]
        assert len(matches) == 1, "no customer model file in " + repr(sorted(files))
        text = matches[0]
    data = parse_yaml(text)
    assert isinstance(data, dict), text
    entities = data.get("entities") or []
    found = [e for e in entities if isinstance(e, dict) and e.get("name") == "customer"]
    assert len(found) == 1, text
    return found[0], text


def _only_index(entity, text):
    indexes = entity.get("indexes") or []
    assert len(indexes) == 1, text
    idx = indexes[0]
    assert isinstance(idx, dict), text
    assert idx.get("columns") == ["email"], text
    return idx


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_constraint_names_off_index_names_kept():
    files = reverse_engineer.to_model_files(_catalog(), keep_constraint_names=False)
    entity, text = _customer_entity(files)
    assert entity.get("primary_key") == ["id"], text
    idx = _only_index(entity, text)
    assert idx.get("name") == "ix_c", text


def test_constraint_names_off_and_index_names_off():
    files = reverse_engineer.to_model_files(
        _catalog(), keep_constraint_names=False, keep_index_names=False
    )
    entity, text = _customer_entity(files)
    assert entity.get("primary_key") == ["id"], text
    idx = _only_index(entity, text)
    assert "name" not in idx, text


def test_constraint_names_on_and_index_names_off():
    files = reverse_engineer.to_model_files(
        _catalog(), keep_constraint_names=True, keep_index_names=False
    )
    entity, text = _customer_entity(files)
    assert entity.get("primary_key") == {"columns": ["id"], "name": "pk_customer"}, text
    idx = _only_index(entity, text)
    assert "name" not in idx, text