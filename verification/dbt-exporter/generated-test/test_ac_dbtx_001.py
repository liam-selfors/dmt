# hotdocs-criterion: sha256:a144a7f6b3fd55cadb36f91b749918cca7914b9ac5c4e0dd66d2b9a5bca5bf45
"""AC-DBTX-001: export writes sources/<schema>.yml shaped per DbtFiles.md."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import dbt_exporter


# ---------------------------------------------------------------------------
# Dependency loading (shared copies, flat-first)
# ---------------------------------------------------------------------------

def _gen_dir():
    try:
        own = Path(dbt_exporter.__file__).resolve()
    except Exception:
        own = None
    if own is not None:
        for p in own.parents:
            if p.name == "gen" and (p / "manifest-types").is_dir():
                return p
        for p in own.parents:
            if p.name == "gen":
                return p
        for p in own.parents:
            if (p / "gen" / "manifest-types").is_dir():
                return p / "gen"
    starts = [Path.cwd().resolve(), Path(__file__).resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and (p / "manifest-types").is_dir():
                return p
            if (p / "gen" / "manifest-types").is_dir():
                return p / "gen"
    raise AssertionError("could not locate the gen directory holding the dependencies")


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dep_path(slug):
    name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (name + ".py")
    if flat.is_file():
        return flat
    return base / name / "__init__.py"


def _load_dep(slug):
    name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (no third-party packages)
# ---------------------------------------------------------------------------

def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _quoted(s, i):
    q = s[i]
    if q == "'":
        j = i + 1
        out = []
        while True:
            c = s[j]
            if c == "'":
                if j + 1 < len(s) and s[j + 1] == "'":
                    out.append("'")
                    j += 2
                    continue
                return "".join(out), j + 1
            out.append(c)
            j += 1
    j = i + 1
    while s[j] != '"':
        if s[j] == "\\":
            j += 2
        else:
            j += 1
    return json.loads(s[i:j + 1]), j + 1


def _plain(t):
    t = t.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?[0-9]+", t):
        return int(t)
    if re.fullmatch(r"[-+]?([0-9]*\.[0-9]+|[0-9]+\.[0-9]*)([eE][-+]?[0-9]+)?", t):
        return float(t)
    return t


def _skip_ws(s, i):
    while s[i] == " ":
        i += 1
    return i


def _flow(s, i):
    i = _skip_ws(s, i)
    c = s[i]
    if c == "[":
        out = []
        i += 1
        while True:
            i = _skip_ws(s, i)
            if s[i] == "]":
                return out, i + 1
            v, i = _flow(s, i)
            out.append(v)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
    if c == "{":
        out = {}
        i += 1
        while True:
            i = _skip_ws(s, i)
            if s[i] == "}":
                return out, i + 1
            if s[i] in "'\"":
                key, i = _quoted(s, i)
            else:
                j = i
                while not (s[j] == ":" and (j + 1 >= len(s) or s[j + 1] in " ,}")) and s[j] not in ",}":
                    j += 1
                key = s[i:j].strip()
                i = j
            i = _skip_ws(s, i)
            if s[i] == ":":
                i += 1
                i = _skip_ws(s, i)
                if s[i] in ",}":
                    value = None
                else:
                    value, i = _flow(s, i)
            else:
                value = None
            out[key] = value
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
    if c in "'\"":
        return _quoted(s, i)
    j = i
    while s[j] not in ",]}":
        j += 1
    return _plain(s[i:j]), j


def _split_key(c):
    if not c or c[0] in "[{":
        return None
    if c[0] in "'\"":
        try:
            k, j = _quoted(c, 0)
        except (IndexError, ValueError):
            return None
        rest = c[j:]
        if rest.startswith(":") and (len(rest) == 1 or rest[1] == " "):
            return k, rest[1:].strip()
        return None
    j = c.find(": ")
    if j == -1:
        if c.endswith(":"):
            return c[:-1].strip(), ""
        return None
    return c[:j].strip(), c[j + 2:].strip()


def _inline(lines, i, rest, ind):
    n = len(lines)
    if rest[0] in "|>":
        parts = []
        j = i + 1
        while j < n and _indent(lines[j]) > ind:
            parts.append(lines[j].strip())
            j += 1
        sep = "\n" if rest[0] == "|" else " "
        return sep.join(parts), j
    if rest[0] in "[{'\"":
        text = rest
        j = i
        while True:
            try:
                if rest[0] in "[{":
                    v, _ = _flow(text, 0)
                else:
                    v, _ = _quoted(text, 0)
                return v, j + 1
            except (IndexError, ValueError):
                if j + 1 >= n:
                    raise
                j += 1
                text = text + " " + lines[j].strip()
    parts = [rest]
    j = i + 1
    while j < n and _indent(lines[j]) > ind:
        parts.append(lines[j].strip())
        j += 1
    return _plain(" ".join(parts)), j


def _seq(lines, i, ind):
    out = []
    n = len(lines)
    while i < n and _indent(lines[i]) == ind and _is_seq_item(lines[i][ind:]):
        c = lines[i][ind:]
        rest = c[1:].lstrip()
        if not rest:
            if i + 1 < n and _indent(lines[i + 1]) > ind:
                v, i = _block(lines, i + 1, _indent(lines[i + 1]))
            else:
                v = None
                i += 1
        else:
            off = ind + len(c) - len(rest)
            if _is_seq_item(rest) or _split_key(rest) is not None:
                lines[i] = " " * off + rest
                v, i = _block(lines, i, off)
            else:
                v, i = _inline(lines, i, rest, off)
        out.append(v)
    return out, i


def _map(lines, i, ind):
    out = {}
    n = len(lines)
    while i < n and _indent(lines[i]) == ind:
        c = lines[i][ind:]
        if _is_seq_item(c):
            break
        kv = _split_key(c)
        if kv is None:
            raise ValueError("cannot parse YAML line: " + repr(lines[i]))
        key, rest = kv
        if rest == "":
            if i + 1 < n:
                ni = _indent(lines[i + 1])
                nc = lines[i + 1][ni:]
                if ni > ind or (ni == ind and _is_seq_item(nc)):
                    v, i = _block(lines, i + 1, ni)
                else:
                    v = None
                    i += 1
            else:
                v = None
                i += 1
        else:
            v, i = _inline(lines, i, rest, ind)
        out[key] = v
    return out, i


def _block(lines, i, ind):
    content = lines[i][ind:]
    if _is_seq_item(content):
        return _seq(lines, i, ind)
    if content[0] in "[{'\"" and _split_key(content) is None:
        return _inline(lines, i, content, ind)
    return _map(lines, i, ind)


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        lines.append(line)
    if not lines:
        return None
    value, _ = _block(lines, 0, _indent(lines[0]))
    return value


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

def _column(name, type_, *, nullable=True, classification=None, accepted_values=None):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": classification,
        "tags": [],
        "accepted_values": accepted_values,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, *, description="", tags=None, columns, primary_key, unique_keys=None, foreign_keys=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": list(tags or []),
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": list(unique_keys or []),
        "foreign_keys": list(foreign_keys or []),
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest(manifest_types):
    customer = _node(
        "customer",
        description="Customers",
        tags=["crm"],
        columns=[
            _column("id", "bigint", nullable=False),
            _column("email", "string(320)", nullable=False, classification="pii"),
        ],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_customer_email", "columns": ["email"], "enforcement": "auto"}],
    )
    orders = _node(
        "orders",
        columns=[
            _column("id", "bigint", nullable=False),
            _column("customer_id", "bigint", nullable=False),
            _column("status", "string", accepted_values=["new", "paid"]),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
    )
    data = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return manifest_types.manifest_from_dict(data)


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------

def test_ac_dbtx_001_sources_file_for_core_schema():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    manifest = _build_manifest(manifest_types)
    dialect = dialect_core.BaseDialect()

    result = dbt_exporter.export(manifest, dialect)

    assert "sources/core.yml" in result, sorted(result)
    text = result["sources/core.yml"]
    if isinstance(text, bytes):
        text = text.decode("utf-8")
    doc = parse_yaml(text)

    assert isinstance(doc, dict), text
    sources = doc["sources"]
    matching = [s for s in sources if s.get("name") == "core"]
    assert len(matching) == 1, text
    source = matching[0]

    tables = {t["name"]: t for t in source["tables"]}
    assert "customer" in tables, text
    customer = tables["customer"]

    assert customer["description"] == "Customers"
    assert customer["tags"] == ["crm"]
    assert customer["meta"]["dmt"]["unique_id"] == "entity.shop.customer"

    columns = {c["name"]: c for c in customer["columns"]}
    assert "id" in columns and "email" in columns, text

    id_col = columns["id"]
    assert id_col["data_type"] == "BIGINT"
    assert id_col["data_tests"] == ["not_null", "unique"]

    email_col = columns["email"]
    assert email_col["meta"]["dmt"]["classification"] == "pii"