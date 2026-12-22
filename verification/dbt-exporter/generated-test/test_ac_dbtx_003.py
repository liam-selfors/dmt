# hotdocs-criterion: sha256:b1219eec859c97a582b191e91f53c4284e6d7e74a5d8cc324fe94d2792aa697c
"""AC-DBTX-003: with contracts=True, export returns contract YAML and staging SQL."""

import importlib.util
import json
import os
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


def _candidate_gens():
    seen = []
    starts = []
    try:
        starts.append(Path(dbt_exporter.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep(slug):
    name = slug.replace("-", "_")
    for gen in _candidate_gens():
        base = gen / slug
        flat = base / (name + ".py")
        pkg = base / name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        existing = sys.modules.get(name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and Path(existing_file).resolve() == path.resolve():
                return existing
        return load_module(str(path), name)
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    return None


# ---------------------------------------------------------------------------
# Minimal YAML reader (no third-party packages)
# ---------------------------------------------------------------------------

def _end_quote(s, start):
    q = s[start]
    i = start + 1
    while i < len(s):
        ch = s[i]
        if q == "'" and ch == "'":
            if i + 1 < len(s) and s[i + 1] == "'":
                i += 2
                continue
            return i
        if q == '"' and ch == "\\":
            i += 2
            continue
        if q == '"' and ch == '"':
            return i
        i += 1
    raise ValueError("unterminated quote in " + repr(s))


def _unquote(tok):
    if tok.startswith('"'):
        return json.loads(tok)
    return tok[1:-1].replace("''", "'")


def _plain(tok):
    t = tok.strip()
    if t in ("", "null", "Null", "NULL", "~"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?[0-9]+", t):
        return int(t)
    if re.fullmatch(r"[-+]?[0-9]*\.[0-9]+([eE][-+]?[0-9]+)?", t):
        return float(t)
    return t


def _balanced(s):
    depth = 0
    q = None
    for ch in s:
        if q:
            if ch == q:
                q = None
            continue
        if ch in "\"'":
            q = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
    return depth == 0 and q is None


def _ws(s, p):
    while p < len(s) and s[p] in " \t\n":
        p += 1
    return p


def _flow_plain(s, p, stops):
    depth = 0
    start = p
    while p < len(s):
        ch = s[p]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth <= 0 and ch in stops:
            break
        p += 1
    return s[start:p], p


def _fv(s, p):
    p = _ws(s, p)
    c = s[p]
    if c == "{":
        p += 1
        d = {}
        while True:
            p = _ws(s, p)
            if s[p] == "}":
                return d, p + 1
            if s[p] in "\"'":
                e = _end_quote(s, p)
                k = _unquote(s[p:e + 1])
                p = e + 1
            else:
                raw, p = _flow_plain(s, p, ":,}")
                k = raw.strip()
            p = _ws(s, p)
            if s[p] == ":":
                p += 1
                v, p = _fv(s, p)
            else:
                v = None
            d[k] = v
            p = _ws(s, p)
            if s[p] == ",":
                p += 1
                continue
            if s[p] == "}":
                return d, p + 1
            raise ValueError("bad flow mapping " + repr(s))
    if c == "[":
        p += 1
        out = []
        while True:
            p = _ws(s, p)
            if s[p] == "]":
                return out, p + 1
            v, p = _fv(s, p)
            out.append(v)
            p = _ws(s, p)
            if s[p] == ",":
                p += 1
                continue
            if s[p] == "]":
                return out, p + 1
            raise ValueError("bad flow sequence " + repr(s))
    if c in "\"'":
        e = _end_quote(s, p)
        return _unquote(s[p:e + 1]), e + 1
    raw, p = _flow_plain(s, p, ",]}")
    return _plain(raw), p


def _scalar(text):
    t = text.strip()
    if t.startswith("[") or t.startswith("{"):
        v, _ = _fv(t, 0)
        return v
    if t.startswith('"') or t.startswith("'"):
        return _unquote(t)
    return _plain(t)


def _is_item(text):
    return text == "-" or text.startswith("- ")


def _split_key(text):
    if not text:
        return None
    if text[0] in "\"'":
        end = _end_quote(text, 0)
        rest = text[end + 1:]
        if rest.startswith(":") and (len(rest) == 1 or rest[1] == " "):
            return _unquote(text[:end + 1]), rest[1:].strip()
        return None
    if text[0] in "[{":
        return None
    idx = text.find(": ")
    if idx == -1 and text.endswith(":"):
        idx = len(text) - 1
    if idx == -1:
        return None
    return text[:idx].strip(), text[idx + 1:].strip()


def _lines(text):
    out = []
    for raw in text.splitlines():
        s = raw.rstrip()
        st = s.lstrip(" ")
        if not st or st.startswith("#") or st in ("---", "..."):
            continue
        out.append([len(s) - len(st), st])
    return out


def _node(L, i, ind):
    text = L[i][1]
    if _is_item(text):
        return _seq(L, i, ind)
    if _split_key(text) is not None:
        return _map(L, i, ind)
    i += 1
    if text[0] in "[{":
        while i < len(L) and not _balanced(text):
            text = text + " " + L[i][1]
            i += 1
    return _scalar(text), i


def _seq(L, i, ind):
    out = []
    while i < len(L) and L[i][0] == ind and _is_item(L[i][1]):
        rest = L[i][1][1:]
        if rest.strip() == "":
            i += 1
            if i < len(L) and L[i][0] > ind:
                v, i = _node(L, i, L[i][0])
            else:
                v = None
        else:
            sp = len(rest) - len(rest.lstrip(" "))
            L[i] = [ind + 1 + sp, rest.lstrip(" ")]
            v, i = _node(L, i, ind + 1 + sp)
        out.append(v)
    return out, i


def _map(L, i, ind):
    d = {}
    while i < len(L) and L[i][0] == ind:
        text = L[i][1]
        if _is_item(text):
            break
        kv = _split_key(text)
        if kv is None:
            break
        k, v = kv
        i += 1
        if v == "":
            if i < len(L) and (L[i][0] > ind or (L[i][0] == ind and _is_item(L[i][1]))):
                val, i = _node(L, i, L[i][0])
            else:
                val = None
        elif v in ("|", "|-", ">", ">-"):
            block = []
            while i < len(L) and L[i][0] > ind:
                block.append(L[i])
                i += 1
            if block:
                m = min(b[0] for b in block)
                joiner = "\n" if v.startswith("|") else " "
                val = joiner.join(" " * (b[0] - m) + b[1] for b in block)
                if v in ("|", ">"):
                    val += "\n"
            else:
                val = ""
        elif v[0] in "[{" and not _balanced(v):
            while i < len(L) and not _balanced(v):
                v = v + " " + L[i][1]
                i += 1
            val = _scalar(v)
        else:
            val = _scalar(v)
        d[k] = val
    return d, i


def parse_yaml(text):
    L = _lines(text)
    if not L:
        return None
    v, _ = _node(L, 0, L[0][0])
    return v


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------

def _manifest_dict(mt):
    metadata = mt.new_metadata() if hasattr(mt, "new_metadata") else {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }

    def col(name, typ):
        return {
            "name": name, "type": typ, "nullable": False, "default": None,
            "identity": False, "description": "", "classification": None,
            "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
        }

    node = {
        "unique_id": "entity.shop.customer", "resource_type": "entity",
        "package": "shop", "name": "customer", "database": None,
        "schema": "core", "source_name": None, "description": "",
        "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [col("id", "bigint"), col("email", "string(320)")],
        "primary_key": {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [], "foreign_keys": [],
        "checks": [{"name": "ck_customer_email", "expression": "length(email) > 3",
                    "enforcement": "auto"}],
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/customer.yml",
    }
    return {
        "metadata": metadata, "project_name": "shop", "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": node},
    }


def test_ac_dbtx_003_contracts_yaml_and_staging_sql():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")
    assert mt is not None, "manifest-types not found"
    assert dc is not None, "dialect-core not found"
    manifest = mt.manifest_from_dict(_manifest_dict(mt))
    dialect = dc.BaseDialect()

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

    columns = {c["name"]: c for c in model["columns"]}
    assert "email" in columns and "id" in columns, columns

    assert columns["email"]["constraints"] == [
        {"type": "not_null", "warn_unsupported": False},
        {"type": "check", "expression": "length(email) > 3", "warn_unsupported": False},
    ]
    assert {"type": "primary_key", "warn_unsupported": False} in columns["id"]["constraints"]

    assert files["models/core/stg_customer.sql"] == (
        "select\n    id,\n    email\nfrom {{ source('core', 'customer') }}\n"
    )