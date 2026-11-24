# hotdocs-criterion: sha256:c80cee1f540cfa1a565770e53d329cbf005ac19c0fe49abfb27be8e9908cd40b
import importlib.util
import json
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


# ---------------------------------------------------------------------------
# Minimal YAML reader (block mappings/sequences, flow collections, scalars)
# ---------------------------------------------------------------------------

def _parse_scalar(s):
    s = s.strip()
    if s == "" or s in ("~", "null", "Null", "NULL"):
        return None
    if s.startswith('"') and s.endswith('"') and len(s) >= 2:
        return json.loads(s)
    if s.startswith("'") and s.endswith("'") and len(s) >= 2:
        return s[1:-1].replace("''", "'")
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s


class _Flow:
    def __init__(self, text):
        self.t = text
        self.p = 0

    def ws(self):
        while self.p < len(self.t) and self.t[self.p] in " \t\r\n":
            self.p += 1

    def quoted(self):
        q = self.t[self.p]
        start = self.p
        self.p += 1
        while self.p < len(self.t):
            c = self.t[self.p]
            if q == '"' and c == "\\":
                self.p += 2
                continue
            if c == q:
                if q == "'" and self.p + 1 < len(self.t) and self.t[self.p + 1] == "'":
                    self.p += 2
                    continue
                self.p += 1
                break
            self.p += 1
        return _parse_scalar(self.t[start:self.p])

    def plain(self, stops):
        start = self.p
        depth = 0
        while self.p < len(self.t):
            c = self.t[self.p]
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            elif depth <= 0 and c in stops:
                if c == ":":
                    nxt = self.t[self.p + 1] if self.p + 1 < len(self.t) else " "
                    if nxt in " \t,}]":
                        break
                else:
                    break
            self.p += 1
        return _parse_scalar(self.t[start:self.p])

    def value(self, stops=",]}"):
        self.ws()
        c = self.t[self.p] if self.p < len(self.t) else ""
        if c == "{":
            return self.mapping()
        if c == "[":
            return self.sequence()
        if c in "\"'":
            return self.quoted()
        return self.plain(stops)

    def mapping(self):
        self.p += 1
        out = {}
        while True:
            self.ws()
            if self.t[self.p] == "}":
                self.p += 1
                return out
            key = self.value(stops=":,}")
            self.ws()
            if self.p < len(self.t) and self.t[self.p] == ":":
                self.p += 1
                val = self.value()
            else:
                val = None
            out[key] = val
            self.ws()
            if self.t[self.p] == ",":
                self.p += 1

    def sequence(self):
        self.p += 1
        out = []
        while True:
            self.ws()
            if self.t[self.p] == "]":
                self.p += 1
                return out
            out.append(self.value())
            self.ws()
            if self.t[self.p] == ",":
                self.p += 1


def _parse_inline(v):
    v = v.strip()
    if v.startswith("{") or v.startswith("["):
        return _Flow(v).value()
    return _parse_scalar(v)


def _split_key(text):
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == quote:
                quote = None
        elif c in "\"'" and i == 0:
            quote = c
        elif c == ":" and (i + 1 == len(text) or text[i + 1] in " \t"):
            return _parse_scalar(text[:i]), text[i + 1:].strip()
        i += 1
    return None


def _is_seq(text):
    return text == "-" or text.startswith("- ")


def yaml_load(text):
    if text.strip().startswith("{"):
        return json.loads(text)
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        lines.append([len(raw) - len(raw.lstrip(" ")), raw.strip()])

    def node(i, indent):
        if _is_seq(lines[i][1]):
            return seq(i, indent)
        return mapping(i, indent)

    def child(i, indent):
        if i < len(lines) and (
            lines[i][0] > indent or (lines[i][0] == indent and _is_seq(lines[i][1]))
        ):
            return node(i, lines[i][0])
        return None, i

    def seq(i, indent):
        items = []
        while i < len(lines) and lines[i][0] == indent and _is_seq(lines[i][1]):
            text = lines[i][1]
            rest = text[1:].lstrip()
            if rest == "":
                if i + 1 < len(lines) and lines[i + 1][0] > indent:
                    val, i = node(i + 1, lines[i + 1][0])
                else:
                    val, i = None, i + 1
            elif rest[0] not in "{[" and _split_key(rest) is not None:
                new_indent = indent + (len(text) - len(rest))
                lines[i] = [new_indent, rest]
                val, i = mapping(i, new_indent)
            else:
                val, i = _parse_inline(rest), i + 1
            items.append(val)
        return items, i

    def mapping(i, indent):
        out = {}
        while i < len(lines) and lines[i][0] == indent and not _is_seq(lines[i][1]):
            kv = _split_key(lines[i][1])
            assert kv is not None, "unparseable YAML line: " + repr(lines[i][1])
            key, val = kv
            if val == "":
                out[key], i = child(i + 1, indent)
            else:
                out[key] = _parse_inline(val)
                i += 1
        return out, i

    if not lines:
        return None
    result, _ = node(0, lines[0][0])
    return result


# ---------------------------------------------------------------------------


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
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "email", "type": "string(320)", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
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


def test_ac_dbtx_003_contracts_yaml_and_staging_sql():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    manifest = _build_manifest(manifest_types)
    dialect = dialect_core.BaseDialect()

    files = dbt_exporter.export(manifest, dialect, contracts=True)

    assert isinstance(files, dict)
    assert "models/core/_contracts.yml" in files, sorted(files)
    assert "models/core/stg_customer.sql" in files, sorted(files)

    assert files["models/core/stg_customer.sql"] == (
        "select\n    id,\n    email\nfrom {{ source('core', 'customer') }}\n"
    )

    doc = yaml_load(files["models/core/_contracts.yml"])
    assert isinstance(doc, dict)
    models = doc["models"]
    matching = [m for m in models if m.get("name") == "stg_customer"]
    assert len(matching) == 1, models
    model = matching[0]

    assert model["config"]["contract"]["enforced"] is True

    columns = {c["name"]: c for c in model["columns"]}
    assert "email" in columns, model["columns"]
    assert columns["email"]["constraints"] == [
        {"type": "not_null"},
        {"type": "check", "expression": "length(email) > 3"},
    ]