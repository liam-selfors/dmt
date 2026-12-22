# hotdocs-criterion: sha256:a4b6ca42531aef4d0956a99d72b958d6f22e628bea9739e98e711aa78be91ccb
"""AC-DBTX-003: with contracts=True, export returns the contract YAML and
staging SQL for every entity (R-DBTX-003)."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import dbt_exporter


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


# --------------------------------------------------------------------------
# minimal YAML reader (no third-party packages)
# --------------------------------------------------------------------------

def _resolve_plain(text):
    t = text.strip()
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if t in ("null", "Null", "NULL", "~", ""):
        return None
    try:
        return int(t)
    except ValueError:
        pass
    try:
        if any(ch.isdigit() for ch in t) and all(ch in "0123456789.eE+-" for ch in t):
            return float(t)
    except ValueError:
        pass
    return t


def _read_quoted(s, pos):
    """s[pos] is a quote char; return (string, new_pos after closing quote)."""
    q = s[pos]
    i = pos + 1
    if q == "'":
        out = []
        while i < len(s):
            ch = s[i]
            if ch == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                return "".join(out), i + 1
            out.append(ch)
            i += 1
        raise ValueError("unterminated single-quoted string: " + repr(s))
    # double-quoted
    while i < len(s):
        ch = s[i]
        if ch == "\\":
            i += 2
            continue
        if ch == '"':
            raw = s[pos:i + 1]
            return json.loads(raw), i + 1
        i += 1
    raise ValueError("unterminated double-quoted string: " + repr(s))


def _skip_ws(s, pos):
    while pos < len(s) and s[pos] in " \t\r\n":
        pos += 1
    return pos


def _parse_flow(s, pos):
    pos = _skip_ws(s, pos)
    ch = s[pos]
    if ch == "{":
        result = {}
        pos = _skip_ws(s, pos + 1)
        if s[pos] == "}":
            return result, pos + 1
        while True:
            pos = _skip_ws(s, pos)
            if s[pos] in "'\"":
                key, pos = _read_quoted(s, pos)
                pos = _skip_ws(s, pos)
                if s[pos] != ":":
                    raise ValueError("expected ':' in flow mapping: " + repr(s))
                pos += 1
            else:
                start = pos
                while pos < len(s):
                    if s[pos] == ":" and (pos + 1 >= len(s) or s[pos + 1] in " ,}"):
                        break
                    pos += 1
                key = _resolve_plain(s[start:pos])
                pos += 1
            pos = _skip_ws(s, pos)
            if s[pos] in ",}":
                value = None
            else:
                value, pos = _parse_flow(s, pos)
            result[key] = value
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos += 1
                continue
            if s[pos] == "}":
                return result, pos + 1
            raise ValueError("bad flow mapping: " + repr(s))
    if ch == "[":
        result = []
        pos = _skip_ws(s, pos + 1)
        if s[pos] == "]":
            return result, pos + 1
        while True:
            value, pos = _parse_flow(s, pos)
            result.append(value)
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos += 1
                continue
            if s[pos] == "]":
                return result, pos + 1
            raise ValueError("bad flow sequence: " + repr(s))
    if ch in "'\"":
        return _read_quoted(s, pos)
    start = pos
    while pos < len(s) and s[pos] not in ",]}":
        pos += 1
    return _resolve_plain(s[start:pos]), pos


def _parse_inline(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "{[":
        value, _ = _parse_flow(t, 0)
        return value
    if t[0] in "'\"":
        value, _ = _read_quoted(t, 0)
        return value
    return _resolve_plain(t)


def _split_key(text):
    """Return (key, rest) if text is a 'key: value' mapping line, else None."""
    if text[0] in "'\"":
        try:
            key, pos = _read_quoted(text, 0)
        except ValueError:
            return None
        if pos < len(text) and text[pos] == ":" and (pos + 1 == len(text) or text[pos + 1] == " "):
            return key, text[pos + 1:]
        return None
    if text[0] in "{[":
        return None
    idx = 0
    while True:
        idx = text.find(":", idx)
        if idx < 0:
            return None
        if idx + 1 == len(text) or text[idx + 1] == " ":
            return _resolve_plain(text[:idx]), text[idx + 1:]
        idx += 1


def _parse_block(lines, i, indent):
    text = lines[i][1]
    if text == "-" or text.startswith("- "):
        return _parse_seq(lines, i, indent)
    if _split_key(text) is not None:
        return _parse_map(lines, i, indent)
    return _parse_inline(text), i + 1


def _parse_seq(lines, i, indent):
    result = []
    while i < len(lines) and lines[i][0] == indent and (lines[i][1] == "-" or lines[i][1].startswith("- ")):
        text = lines[i][1]
        rest = text[1:].lstrip()
        if not rest:
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                value, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                value, i = None, i + 1
        else:
            new_indent = indent + (len(text) - len(rest))
            lines[i] = (new_indent, rest)
            value, i = _parse_block(lines, i, new_indent)
        result.append(value)
    return result, i


def _parse_map(lines, i, indent):
    result = {}
    while i < len(lines) and lines[i][0] == indent:
        text = lines[i][1]
        if text == "-" or text.startswith("- "):
            break
        split = _split_key(text)
        if split is None:
            raise ValueError("expected mapping entry: " + repr(text))
        key, rest = split
        if rest.strip():
            result[key] = _parse_inline(rest)
            i += 1
            continue
        i += 1
        if i < len(lines) and lines[i][0] > indent:
            result[key], i = _parse_block(lines, i, lines[i][0])
        elif i < len(lines) and lines[i][0] == indent and (lines[i][1] == "-" or lines[i][1].startswith("- ")):
            result[key], i = _parse_seq(lines, i, indent)
        else:
            result[key] = None
    return result, i


def parse_yaml(text):
    stripped = text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        value, _ = _parse_flow(stripped, 0)
        return value
    lines = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        content = raw.rstrip()
        body = content.lstrip(" ")
        if body.startswith("#") or body in ("---", "..."):
            continue
        lines.append((len(content) - len(body), body))
    if not lines:
        return None
    value, _ = _parse_block(lines, 0, lines[0][0])
    return value


# --------------------------------------------------------------------------
# fixture
# --------------------------------------------------------------------------

def _build_manifest(manifest_types):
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
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None, "tags": [],
             "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "email", "type": "string(320)", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None, "tags": [],
             "accepted_values": None, "meta": {}, "renamed_from": None},
        ],
        "primary_key": {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [
            {"name": "ck_customer_1", "expression": "length(email) > 3", "enforcement": "auto"},
        ],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/customer.yml",
    }
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": node},
    }
    return manifest_types.manifest_from_dict(d)


# --------------------------------------------------------------------------
# test
# --------------------------------------------------------------------------

def test_ac_dbtx_003_contracts_yaml_and_staging_sql():
    manifest_types = _dependency("manifest-types")
    dialect_core = _dependency("dialect-core")

    manifest = _build_manifest(manifest_types)
    dialect = dialect_core.BaseDialect()

    files = dbt_exporter.export(manifest, dialect, contracts=True)

    assert "models/core/_contracts.yml" in files, sorted(files)
    assert "models/core/stg_customer.sql" in files, sorted(files)

    # Staging SQL is exact.
    assert files["models/core/stg_customer.sql"] == (
        "select\n    id,\n    email\nfrom {{ source('core', 'customer') }}\n"
    )

    contracts = parse_yaml(files["models/core/_contracts.yml"])
    assert isinstance(contracts, dict), contracts
    models = contracts["models"]
    matching = [m for m in models if m.get("name") == "stg_customer"]
    assert len(matching) == 1, models
    model = matching[0]

    config = model["config"]
    assert config["contract"]["enforced"] is True

    columns = {c["name"]: c for c in model["columns"]}
    assert "id" in columns and "email" in columns, model["columns"]

    assert columns["email"]["constraints"] == [
        {"type": "not_null", "warn_unsupported": False},
        {"type": "check", "expression": "length(email) > 3", "warn_unsupported": False},
    ]

    assert {"type": "primary_key", "warn_unsupported": False} in columns["id"]["constraints"]