# hotdocs-criterion: sha256:9b57158f54d5b93707ba487b14ceaaad1eb4b907b263e08c603189b2fa69ceb1
import importlib.util
import json
import re
import sys
from pathlib import Path

import dbt_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return load_module(path, module_name)


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars). No third-party packages are used.
# ---------------------------------------------------------------------------

def _ws(s, p):
    while p < len(s) and s[p] in " \t":
        p += 1
    return p


def _plain_scalar(text):
    t = text.strip()
    if t in ("null", "Null", "NULL", "~", ""):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?[0-9]+", t):
        return int(t)
    if re.fullmatch(r"[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?", t):
        return float(t)
    return t


def _double_quoted_end(s, p):
    q = p + 1
    while q < len(s):
        if s[q] == "\\":
            q += 2
            continue
        if s[q] == '"':
            return q
        q += 1
    raise ValueError("unterminated double-quoted string")


def _single_quoted(s, p):
    q = p + 1
    out = []
    while q < len(s):
        if s[q] == "'":
            if q + 1 < len(s) and s[q + 1] == "'":
                out.append("'")
                q += 2
                continue
            return "".join(out), q + 1
        out.append(s[q])
        q += 1
    raise ValueError("unterminated single-quoted string")


def _flow_scalar(s, p, key):
    if s[p] == '"':
        end = _double_quoted_end(s, p)
        return json.loads(s[p:end + 1]), end + 1
    if s[p] == "'":
        return _single_quoted(s, p)
    q = p
    while q < len(s):
        c = s[q]
        if c in ",]}":
            break
        if key and c == ":" and (q + 1 >= len(s) or s[q + 1] in " ,}"):
            break
        q += 1
    return _plain_scalar(s[p:q]), q


def _flow(s, p):
    p = _ws(s, p)
    c = s[p]
    if c == "[":
        out = []
        p = _ws(s, p + 1)
        if s[p] == "]":
            return out, p + 1
        while True:
            v, p = _flow(s, p)
            out.append(v)
            p = _ws(s, p)
            if s[p] == ",":
                p = _ws(s, p + 1)
                if s[p] == "]":
                    return out, p + 1
                continue
            if s[p] == "]":
                return out, p + 1
            raise ValueError("bad flow sequence: " + s)
    if c == "{":
        out = {}
        p = _ws(s, p + 1)
        if s[p] == "}":
            return out, p + 1
        while True:
            k, p = _flow_scalar(s, p, key=True)
            p = _ws(s, p)
            if s[p] != ":":
                raise ValueError("bad flow mapping: " + s)
            p = _ws(s, p + 1)
            if s[p] in ",}":
                v = None
            else:
                v, p = _flow(s, p)
            out[k] = v
            p = _ws(s, p)
            if s[p] == ",":
                p = _ws(s, p + 1)
                if s[p] == "}":
                    return out, p + 1
                continue
            if s[p] == "}":
                return out, p + 1
            raise ValueError("bad flow mapping: " + s)
    return _flow_scalar(s, p, key=False)


def _value(text):
    t = text.strip()
    if t.startswith("[") or t.startswith("{"):
        v, _ = _flow(t, 0)
        return v
    if t.startswith('"'):
        end = _double_quoted_end(t, 0)
        return json.loads(t[:end + 1])
    if t.startswith("'"):
        v, _ = _single_quoted(t, 0)
        return v
    return _plain_scalar(t)


def _split_key(s):
    if s.startswith("[") or s.startswith("{"):
        return None
    if s.startswith('"'):
        end = _double_quoted_end(s, 0)
        key = json.loads(s[:end + 1])
        rest = s[end + 1:]
        if rest == ":" or rest.startswith(": "):
            return key, rest[1:].strip()
        return None
    if s.startswith("'"):
        key, end = _single_quoted(s, 0)
        rest = s[end:]
        if rest == ":" or rest.startswith(": "):
            return key, rest[1:].strip()
        return None
    idx = s.find(": ")
    if idx >= 0:
        return s[:idx], s[idx + 2:].strip()
    if s.endswith(":"):
        return s[:-1], ""
    return None


def _scalar_lines(items, i, rest, parent_ind):
    parts = [rest]
    i += 1
    while i < len(items) and items[i][0] > parent_ind:
        parts.append(items[i][1])
        i += 1
    return _value(" ".join(parts)), i


def _is_seq_line(content):
    return content == "-" or content.startswith("- ")


def _block(items, i, ind):
    if _is_seq_line(items[i][1]):
        return _seq(items, i, ind)
    return _map(items, i, ind)


def _seq(items, i, ind):
    result = []
    while i < len(items) and items[i][0] == ind and _is_seq_line(items[i][1]):
        content = items[i][1]
        rest = content[1:].lstrip(" ")
        offset = ind + (len(content) - len(rest))
        if rest == "":
            i += 1
            if i < len(items) and items[i][0] > ind:
                val, i = _block(items, i, items[i][0])
            else:
                val = None
        elif _is_seq_line(rest):
            items[i] = (offset, rest)
            val, i = _seq(items, i, offset)
        elif _split_key(rest) is not None:
            items[i] = (offset, rest)
            val, i = _map(items, i, offset)
        else:
            val, i = _scalar_lines(items, i, rest, ind)
        result.append(val)
    return result, i


def _map(items, i, ind):
    result = {}
    while i < len(items) and items[i][0] == ind:
        content = items[i][1]
        if _is_seq_line(content):
            break
        kv = _split_key(content)
        if kv is None:
            raise ValueError("cannot parse YAML line: " + content)
        key, rest = kv
        if rest == "":
            i += 1
            if i < len(items) and (
                items[i][0] > ind or (items[i][0] == ind and _is_seq_line(items[i][1]))
            ):
                val, i = _block(items, i, items[i][0])
            else:
                val = None
        else:
            val, i = _scalar_lines(items, i, rest, ind)
        result[key] = val
    return result, i


def parse_yaml(text):
    items = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped == "---":
            continue
        indent = len(line) - len(line.lstrip(" "))
        items.append((indent, line.strip()))
    if not items:
        return None
    value, _ = _block(items, 0, items[0][0])
    return value


# ---------------------------------------------------------------------------


def _customer_manifest(manifest_types):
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
            {
                "name": "id", "type": "bigint", "nullable": False, "default": None,
                "identity": False, "description": "", "classification": None,
                "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
            },
            {
                "name": "email", "type": "string(320)", "nullable": False, "default": None,
                "identity": False, "description": "", "classification": None,
                "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
            },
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
    manifest = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": node},
    }
    return manifest_types.manifest_from_dict(manifest)


def test_ac_dbtx_003_contracts_yaml_and_staging_sql():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    manifest = _customer_manifest(manifest_types)
    dialect = dialect_core.BaseDialect()

    files = dbt_exporter.export(manifest, dialect, contracts=True)

    assert "models/core/_contracts.yml" in files
    assert "models/core/stg_customer.sql" in files

    assert files["models/core/stg_customer.sql"] == (
        "select\n    id,\n    email\nfrom {{ source('core', 'customer') }}\n"
    )

    doc = parse_yaml(files["models/core/_contracts.yml"])
    assert isinstance(doc, dict)
    models = doc["models"]
    matching = [m for m in models if m.get("name") == "stg_customer"]
    assert len(matching) == 1
    model = matching[0]

    assert model["config"]["contract"]["enforced"] is True

    email_cols = [c for c in model["columns"] if c.get("name") == "email"]
    assert len(email_cols) == 1
    assert email_cols[0]["constraints"] == [
        {"type": "not_null"},
        {"type": "check", "expression": "length(email) > 3"},
    ]