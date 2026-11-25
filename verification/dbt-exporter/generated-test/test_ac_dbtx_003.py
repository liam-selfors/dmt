# hotdocs-criterion: sha256:c50267867c330684f18440b6ea6d7a1ab43032cd4d5eddd94ce8335c6d798a97
import importlib.util
import json
import re
import sys
from pathlib import Path

import dbt_exporter


# ---------------------------------------------------------------------------
# Module loading
# ---------------------------------------------------------------------------

def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Minimal YAML subset parser (no third-party packages)
# ---------------------------------------------------------------------------

def _strip_comment(line):
    out = []
    q = None
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if q:
            out.append(ch)
            if q == '"' and ch == "\\" and i + 1 < n:
                out.append(line[i + 1])
                i += 2
                continue
            if ch == q:
                if q == "'" and i + 1 < n and line[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                q = None
        else:
            if ch in "\"'" and (not out or out[-1] in " [{,:-"):
                q = ch
            elif ch == "#" and (not out or out[-1] in " \t"):
                break
            out.append(ch)
        i += 1
    return "".join(out).rstrip()


def _balance(s):
    depth = 0
    q = None
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if q:
            if q == '"' and ch == "\\":
                i += 2
                continue
            if ch == q:
                if q == "'" and i + 1 < n and s[i + 1] == "'":
                    i += 2
                    continue
                q = None
        else:
            if ch in "\"'":
                q = ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
        i += 1
    return depth


def _skip(s, pos):
    while pos < len(s) and s[pos] in " \t":
        pos += 1
    return pos


def _resolve_plain(text):
    t = text.strip()
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if t in ("null", "Null", "NULL", "~", ""):
        return None
    if re.match(r"^[-+]?[0-9]+$", t):
        return int(t)
    if re.match(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$", t):
        return float(t)
    return t


def _parse_quoted(s, pos):
    q = s[pos]
    if q == '"':
        j = pos + 1
        while j < len(s):
            if s[j] == "\\":
                j += 2
                continue
            if s[j] == '"':
                break
            j += 1
        return json.loads(s[pos:j + 1]), j + 1
    j = pos + 1
    buf = []
    while j < len(s):
        if s[j] == "'":
            if j + 1 < len(s) and s[j + 1] == "'":
                buf.append("'")
                j += 2
                continue
            break
        buf.append(s[j])
        j += 1
    return "".join(buf), j + 1


def _parse_flow(s, pos, in_flow):
    pos = _skip(s, pos)
    ch = s[pos]
    if ch == "[":
        pos += 1
        items = []
        while True:
            pos = _skip(s, pos)
            if s[pos] == "]":
                return items, pos + 1
            v, pos = _parse_flow(s, pos, True)
            items.append(v)
            pos = _skip(s, pos)
            if s[pos] == ",":
                pos += 1
            elif s[pos] == "]":
                return items, pos + 1
            else:
                raise ValueError("bad flow sequence: " + repr(s))
    if ch == "{":
        pos += 1
        d = {}
        while True:
            pos = _skip(s, pos)
            if s[pos] == "}":
                return d, pos + 1
            k, pos = _parse_flow(s, pos, True)
            pos = _skip(s, pos)
            if s[pos] != ":":
                raise ValueError("bad flow mapping: " + repr(s))
            pos = _skip(s, pos + 1)
            if s[pos] in ",}":
                v = None
            else:
                v, pos = _parse_flow(s, pos, True)
            d[k] = v
            pos = _skip(s, pos)
            if s[pos] == ",":
                pos += 1
            elif s[pos] == "}":
                return d, pos + 1
            else:
                raise ValueError("bad flow mapping: " + repr(s))
    if ch in "\"'":
        return _parse_quoted(s, pos)
    if not in_flow:
        return _resolve_plain(s[pos:]), len(s)
    j = pos
    while j < len(s):
        c = s[j]
        if c in ",]}":
            break
        if c == ":" and (j + 1 >= len(s) or s[j + 1] in " ,]}"):
            break
        j += 1
    return _resolve_plain(s[pos:j]), j


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _split_key(content):
    if not content:
        return None
    if content[0] in "\"'":
        try:
            key, pos = _parse_quoted(content, 0)
        except Exception:
            return None
        pos = _skip(content, pos)
        if pos < len(content) and content[pos] == ":" and (pos + 1 == len(content) or content[pos + 1] == " "):
            return key, content[pos + 1:].strip()
        return None
    if content[0] in "[{":
        return None
    for i, ch in enumerate(content):
        if ch == ":" and (i + 1 == len(content) or content[i + 1] == " "):
            return content[:i].strip(), content[i + 1:].strip()
    return None


def _parse_inline(lines, i, rest):
    j = i + 1
    if rest and rest[0] in "[{":
        while _balance(rest) > 0 and j < len(lines):
            rest = rest + " " + lines[j][1]
            j += 1
    v, _ = _parse_flow(rest, 0, False)
    return v, j


def _parse_block_scalar(lines, i, indent, indicator):
    j = i + 1
    parts = []
    while j < len(lines) and lines[j][0] > indent:
        parts.append(lines[j][1])
        j += 1
    sep = "\n" if indicator.startswith("|") else " "
    text = sep.join(parts)
    if not indicator.endswith("-"):
        text += "\n"
    return text, j


def _parse_map(lines, i, indent):
    d = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq(lines[i][1]):
        split = _split_key(lines[i][1])
        if split is None:
            raise ValueError("bad mapping line: " + repr(lines[i][1]))
        key, rest = split
        if rest == "":
            if i + 1 < len(lines) and (
                lines[i + 1][0] > indent
                or (lines[i + 1][0] == indent and _is_seq(lines[i + 1][1]))
            ):
                v, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                v = None
                i += 1
        elif rest in ("|", "|-", "|+", ">", ">-", ">+"):
            v, i = _parse_block_scalar(lines, i, indent, rest)
        else:
            v, i = _parse_inline(lines, i, rest)
        d[key] = v
    return d, i


def _parse_seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip()
        if not rest:
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                v, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                v = None
                i += 1
        elif _split_key(rest) is not None:
            offset = len(content) - len(rest)
            lines[i] = [indent + offset, rest]
            v, i = _parse_map(lines, i, indent + offset)
        else:
            v, i = _parse_inline(lines, i, rest)
        items.append(v)
    return items, i


def _parse_block(lines, i, indent):
    if _is_seq(lines[i][1]):
        return _parse_seq(lines, i, indent)
    return _parse_map(lines, i, indent)


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = _strip_comment(raw.replace("\t", "    "))
        if not stripped.strip():
            continue
        if stripped.strip() in ("---", "..."):
            continue
        content = stripped.lstrip(" ")
        lines.append([len(stripped) - len(content), content])
    if not lines:
        return None
    value, _ = _parse_block(lines, 0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------

def _build_manifest(manifest_types):
    columns = [
        {"name": "id", "type": "bigint", "nullable": False, "default": None,
         "identity": False, "description": "", "classification": None, "tags": [],
         "accepted_values": None, "meta": {}, "renamed_from": None},
        {"name": "email", "type": "string(320)", "nullable": False, "default": None,
         "identity": False, "description": "", "classification": None, "tags": [],
         "accepted_values": None, "meta": {}, "renamed_from": None},
    ]
    node = {
        "unique_id": "entity.shop.customer",
        "resource_type": "entity",
        "package": "shop",
        "name": "customer",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [{"name": "ck_customer_1", "expression": "length(email) > 3",
                    "enforcement": "auto"}],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/customer.yml",
    }
    d = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test-inv"},
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": node},
    }
    return manifest_types.manifest_from_dict(d)


def test_ac_dbtx_003_contracts_and_staging_sql():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    manifest = _build_manifest(manifest_types)
    dialect = dialect_core.BaseDialect()

    files = dbt_exporter.export(manifest, dialect, contracts=True)

    assert "models/core/_contracts.yml" in files, sorted(files)
    assert "models/core/stg_customer.sql" in files, sorted(files)

    doc = parse_yaml(files["models/core/_contracts.yml"])
    assert isinstance(doc, dict), doc
    models = doc["models"]
    matching = [m for m in models if m.get("name") == "stg_customer"]
    assert len(matching) == 1, models
    model = matching[0]

    assert model["config"]["contract"]["enforced"] is True

    cols = {c["name"]: c for c in model["columns"]}
    assert "email" in cols and "id" in cols, model["columns"]

    assert cols["email"]["constraints"] == [
        {"type": "not_null", "warn_unsupported": False},
        {"type": "check", "expression": "length(email) > 3", "warn_unsupported": False},
    ]
    assert {"type": "primary_key", "warn_unsupported": False} in cols["id"]["constraints"]

    assert files["models/core/stg_customer.sql"] == (
        "select\n    id,\n    email\nfrom {{ source('core', 'customer') }}\n"
    )