# hotdocs-criterion: sha256:c84c7c0bee404bfbebac41fab324081bc426ee8e9bb6b57b036db33e82267212
import importlib.util
import sys
import types
from pathlib import Path

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FAKE_TYPE_SYSTEM = '''
import re
from dataclasses import dataclass


class TypeParseError(ValueError):
    pass


@dataclass(frozen=True)
class LogicalType:
    name: str = None
    length: int = None
    precision: int = None
    scale: int = None
    element: object = None
    fields: tuple = None


_SIMPLE = ("string", "char", "smallint", "integer", "bigint", "decimal",
           "float32", "float64", "boolean", "date", "time", "timestamp",
           "timestamp_tz", "binary", "json", "uuid", "geography")
_ALIASES = {"varchar": "string", "int": "integer", "bool": "boolean",
            "real": "float32", "double precision": "float64",
            "double": "float64", "numeric": "decimal", "varbinary": "binary",
            "timestamp with time zone": "timestamp_tz"}


def parse_type(text):
    if not isinstance(text, str):
        raise TypeParseError(repr(text))
    t = " ".join(text.strip().lower().split())
    m = re.match(r"^([a-z_ ]+?)\\s*(?:\\(\\s*(\\d+)\\s*(?:,\\s*(\\d+)\\s*)?\\))?$", t)
    if not m:
        raise TypeParseError(text)
    name = _ALIASES.get(m.group(1).strip(), m.group(1).strip())
    if name not in _SIMPLE:
        raise TypeParseError(text)
    a = int(m.group(2)) if m.group(2) is not None else None
    b = int(m.group(3)) if m.group(3) is not None else None
    if name == "decimal":
        return LogicalType(name="decimal", precision=a if a is not None else 18,
                           scale=b if b is not None else 0)
    if name in ("string", "char", "binary"):
        if b is not None:
            raise TypeParseError(text)
        return LogicalType(name=name, length=a)
    if a is not None:
        raise TypeParseError(text)
    return LogicalType(name=name)


def format_type(t):
    if t.name == "decimal":
        return "decimal(" + str(t.precision) + "," + str(t.scale) + ")"
    if t.name in ("string", "char", "binary") and t.length is not None:
        return t.name + "(" + str(t.length) + ")"
    if t.name == "array":
        return "array<" + format_type(t.element) + ">"
    if t.name == "struct":
        return "struct<" + ",".join(n + " " + format_type(v) for n, v in t.fields) + ">"
    return t.name


_INT_ORDER = ["smallint", "integer", "bigint"]


def classify_change(old, new):
    if old == new:
        return "identical"
    if old.name in _INT_ORDER and new.name in _INT_ORDER:
        return "widening" if _INT_ORDER.index(new.name) > _INT_ORDER.index(old.name) else "narrowing"
    if old.name == new.name and old.name in ("string", "char", "binary"):
        if new.length is None:
            return "widening"
        if old.length is None:
            return "narrowing"
        return "widening" if new.length > old.length else "narrowing"
    if old.name == new.name == "decimal":
        if new.scale >= old.scale and (new.precision - new.scale) >= (old.precision - old.scale):
            return "widening"
        return "narrowing"
    if old.name == "float32" and new.name == "float64":
        return "widening"
    if old.name == "float64" and new.name == "float32":
        return "narrowing"
    return "incompatible"


def fk_compatible(child, parent):
    if child == parent:
        return True
    if child.name in _INT_ORDER and parent.name in _INT_ORDER:
        return True
    return child.name == parent.name
'''


FAKE_MANIFEST_TYPES = '''
import hashlib
import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone


class ManifestFormatError(ValueError):
    pass


@dataclass
class Check:
    name: str = None
    expression: str = None
    enforcement: str = "auto"


@dataclass
class Column:
    name: str = None
    type: str = None
    nullable: bool = True
    default: object = None
    identity: bool = False
    description: str = ""
    classification: object = None
    tags: list = field(default_factory=list)
    accepted_values: object = None
    meta: dict = field(default_factory=dict)
    renamed_from: object = None


@dataclass
class ForeignKey:
    name: str = None
    columns: list = field(default_factory=list)
    ref_unique_id: str = None
    referenced_columns: list = field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass
class Grant:
    privilege: str = None
    to: list = field(default_factory=list)


@dataclass
class Index:
    name: str = None
    columns: list = field(default_factory=list)
    unique: bool = False


@dataclass
class KeyConstraint:
    name: str = None
    columns: list = field(default_factory=list)
    enforcement: str = "auto"


@dataclass
class Node:
    unique_id: str = None
    resource_type: str = None
    package: str = None
    name: str = None
    database: str = None
    schema: str = None
    source_name: str = None
    description: str = ""
    subject_area: str = None
    tags: list = field(default_factory=list)
    owner: str = None
    meta: dict = field(default_factory=dict)
    columns: list = field(default_factory=list)
    primary_key: object = None
    unique_keys: list = field(default_factory=list)
    foreign_keys: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    indexes: list = field(default_factory=list)
    physical: dict = field(default_factory=dict)
    grants: list = field(default_factory=list)
    renamed_from: str = None
    original_file_path: str = None


@dataclass
class Manifest:
    metadata: dict = field(default_factory=dict)
    project_name: str = None
    target_name: str = None
    adapter_type: str = None
    defaults: dict = field(default_factory=dict)
    nodes: dict = field(default_factory=dict)


def dmt_version():
    return "0.1.0"


def new_metadata():
    return {"dmt_schema_version": 1, "dmt_version": dmt_version(),
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "invocation_id": str(uuid.uuid4())}


def _node_from_dict(d):
    d = dict(d)
    d["columns"] = [Column(**c) for c in d.get("columns", [])]
    pk = d.get("primary_key")
    d["primary_key"] = KeyConstraint(**pk) if pk is not None else None
    d["unique_keys"] = [KeyConstraint(**k) for k in d.get("unique_keys", [])]
    d["foreign_keys"] = [ForeignKey(**k) for k in d.get("foreign_keys", [])]
    d["checks"] = [Check(**k) for k in d.get("checks", [])]
    d["indexes"] = [Index(**k) for k in d.get("indexes", [])]
    d["grants"] = [Grant(**k) for k in d.get("grants", [])]
    return Node(**d)


def manifest_from_dict(d):
    if not isinstance(d, dict):
        raise ManifestFormatError("manifest must be an object")
    try:
        return Manifest(
            metadata=dict(d.get("metadata", {})),
            project_name=d.get("project_name"),
            target_name=d.get("target_name"),
            adapter_type=d.get("adapter_type"),
            defaults=dict(d.get("defaults", {})),
            nodes={k: _node_from_dict(v) for k, v in d.get("nodes", {}).items()},
        )
    except TypeError as e:
        raise ManifestFormatError(str(e))


def manifest_to_dict(m):
    return asdict(m)


def write_manifest(m, path):
    with open(path, "w") as f:
        json.dump(manifest_to_dict(m), f, indent=2, sort_keys=True)


def read_manifest(path):
    with open(path) as f:
        return manifest_from_dict(json.load(f))


def node_checksum(n):
    return hashlib.sha256(json.dumps(asdict(n), sort_keys=True).encode()).hexdigest()


def relation_key(n):
    parts = [p for p in (n.database, n.schema, n.name) if p]
    return ".".join(parts).lower()
'''


FAKE_DIALECT_CORE = '''
import re
from dataclasses import dataclass, field


class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


_KINDS = ("primary_key", "unique", "foreign_key", "check")


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: dict = field(default_factory=lambda: {k: ["native"] for k in _KINDS})
    defaults: dict = field(default_factory=lambda: {k: "native" for k in _KINDS})
    inline: dict = field(default_factory=lambda: {k: True for k in _KINDS})
    alter_add: dict = field(default_factory=lambda: {k: True for k in _KINDS})
    fk_actions: bool = True
    transactional_ddl: bool = True
    indexes: bool = True
    identity: bool = True
    comments: bool = True
    grants: bool = True
    rename_column: bool = True
    rename_table: bool = True
    alter_type: bool = True
    constraint_names: bool = True
    drop_constraint: bool = True
    index_blocks_alter: bool = False
    max_identifier_length: int = 63


@dataclass
class ResolvedEnforcement:
    modes: dict = field(default_factory=dict)
    kinds: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)


def sql_string(value):
    return "'" + str(value).replace("'", "''") + "'"


def accepted_value_checks(node, *, literal=sql_string):
    return []


def resolve_enforcement(node, capabilities, *, strict=False):
    r = ResolvedEnforcement()
    items = []
    if node.primary_key is not None:
        items.append(("primary_key", node.primary_key))
    items += [("unique", k) for k in node.unique_keys]
    items += [("foreign_key", k) for k in node.foreign_keys]
    items += [("check", k) for k in node.checks]
    for kind, k in items:
        mode = k.enforcement
        if mode == "auto":
            mode = capabilities.defaults[kind]
        r.modes[k.name] = mode
        r.kinds[k.name] = kind
    return r


_TYPES = {"string": "VARCHAR", "smallint": "SMALLINT", "integer": "INTEGER",
          "bigint": "BIGINT", "float32": "REAL", "float64": "DOUBLE PRECISION",
          "boolean": "BOOLEAN", "date": "DATE", "time": "TIME",
          "timestamp": "TIMESTAMP", "timestamp_tz": "TIMESTAMP WITH TIME ZONE",
          "binary": "VARBINARY", "json": "JSON", "uuid": "UUID"}
_PHYS = {"VARCHAR": "string", "SMALLINT": "smallint", "INTEGER": "integer",
         "BIGINT": "bigint", "REAL": "float32", "DOUBLE PRECISION": "float64",
         "BOOLEAN": "boolean", "DATE": "date", "TIME": "time",
         "TIMESTAMP": "timestamp", "TIMESTAMP WITH TIME ZONE": "timestamp_tz",
         "VARBINARY": "binary", "JSON": "json", "UUID": "uuid",
         "DECIMAL": "decimal", "CHAR": "char"}


class BaseDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'
    RESERVED = {"select", "from", "where", "table", "order", "group", "user"}
    physical_aliases = {}

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self.capabilities = Capabilities()
        self._bound = None

    def bind(self, manifest):
        self._bound = manifest
        return self

    def quote_identifier(self, name):
        if (not self.quoting and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name)
                and name.lower() not in self.RESERVED):
            return name
        return self.quote_open + name.replace(self.quote_close, self.quote_close * 2) + self.quote_close

    def relation(self, node):
        parts = [p for p in (node.database, node.schema, node.name) if p]
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = type_text.strip().lower()
        m = re.match(r"^([a-z_0-9]+)(\\((.*)\\))?$", t)
        base = m.group(1) if m else t
        args = m.group(3) if m else None
        if base in ("geography", "array", "struct"):
            raise UnsupportedOperation(type_text)
        if base == "decimal":
            return "DECIMAL(" + (args or "18,2").replace(" ", "") + ")"
        if base == "char":
            return "CHAR(" + (args or "1") + ")"
        if base in ("string", "binary") and args:
            return _TYPES[base] + "(" + args + ")"
        return _TYPES.get(base, type_text.upper())

    def normalize_physical(self, text):
        t = " ".join(str(text).upper().split())
        t = re.sub(r"\\s*([(),])\\s*", r"\\1", t)
        return t

    def logical_type(self, physical):
        t = self.normalize_physical(physical)
        for pattern, logical in self.physical_aliases.items():
            if re.search(pattern, t):
                return logical
        m = re.match(r"^([A-Z ]+?)(\\((.*)\\))?$", t)
        if not m or m.group(1) not in _PHYS:
            raise ValueError(physical)
        name = _PHYS[m.group(1)]
        if m.group(3):
            return name + "(" + m.group(3) + ")"
        return name

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        mapping = {"current_timestamp": "CURRENT_TIMESTAMP",
                   "current_date": "CURRENT_DATE", "true": "TRUE", "false": "FALSE"}
        return mapping.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        t = str(raw).strip()
        if t.startswith("(") and t.endswith(")"):
            t = t[1:-1]
        t = re.sub(r"::[A-Za-z_ ]+$", "", t)
        if t.lower() in ("current_timestamp", "current_date", "true", "false"):
            return t.lower()
        return t

    def identity_clause(self, column):
        return "GENERATED BY DEFAULT AS IDENTITY"

    def mode_suffix(self, kind, mode):
        return " NOT ENFORCED" if mode == "informational" else ""

    def table_options(self, node):
        return ""

    def validate_physical(self, options):
        return ["unknown physical option " + k for k in options]

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal)

    def column_definition(self, c):
        s = self.quote_identifier(c.name) + " " + self.render_type(c.type)
        if c.identity:
            s += " " + self.identity_clause(c)
        if c.default is not None:
            s += " DEFAULT " + self.render_default(c.default)
        if not c.nullable:
            s += " NOT NULL"
        return s

    def create_schema(self, schema, database=None):
        prefix = self.quote_identifier(database) + "." if database else ""
        return ["CREATE SCHEMA IF NOT EXISTS " + prefix + self.quote_identifier(schema)]

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        items = [self.column_definition(c) for c in n.columns]
        return ["CREATE TABLE " + self.relation(n) + " (\\n  " + ",\\n  ".join(items) + "\\n)" + self.table_options(n)]

    def drop_table(self, n):
        return ["DROP TABLE " + self.relation(n)]

    def rename_table(self, n, new_name):
        return ["ALTER TABLE " + self.relation(n) + " RENAME TO " + self.quote_identifier(new_name)]

    def add_column(self, n, c):
        return ["ALTER TABLE " + self.relation(n) + " ADD COLUMN " + self.column_definition(c)]

    def drop_column(self, n, name):
        return ["ALTER TABLE " + self.relation(n) + " DROP COLUMN " + self.quote_identifier(name)]

    def rename_column(self, n, old, new):
        return ["ALTER TABLE " + self.relation(n) + " RENAME COLUMN " + self.quote_identifier(old) + " TO " + self.quote_identifier(new)]

    def alter_column_type(self, n, c, *, old=None):
        return ["ALTER TABLE " + self.relation(n) + " ALTER COLUMN " + self.quote_identifier(c.name) + " SET DATA TYPE " + self.render_type(c.type)]

    def alter_column_nullable(self, n, c):
        tail = " DROP NOT NULL" if c.nullable else " SET NOT NULL"
        return ["ALTER TABLE " + self.relation(n) + " ALTER COLUMN " + self.quote_identifier(c.name) + tail]

    def alter_column_default(self, n, c):
        tail = " DROP DEFAULT" if c.default is None else " SET DEFAULT " + self.render_default(c.default)
        return ["ALTER TABLE " + self.relation(n) + " ALTER COLUMN " + self.quote_identifier(c.name) + tail]

    def drop_constraint(self, n, kind, name):
        return ["ALTER TABLE " + self.relation(n) + " DROP CONSTRAINT " + self.quote_identifier(name)]

    def drop_index(self, n, name):
        return ["DROP INDEX " + self.quote_identifier(n.schema) + "." + self.quote_identifier(name)]

    def comment_table(self, n):
        if not n.description:
            return []
        return ["COMMENT ON TABLE " + self.relation(n) + " IS " + self.string_literal(n.description)]

    def comment_column(self, n, c):
        if not c.description:
            return []
        return ["COMMENT ON COLUMN " + self.relation(n) + "." + self.quote_identifier(c.name) + " IS " + self.string_literal(c.description)]

    def _priv(self, p):
        return "ALL PRIVILEGES" if p.lower() == "all" else p.upper()

    def grant(self, n, g):
        return ["GRANT " + self._priv(g.privilege) + " ON TABLE " + self.relation(n) + " TO " + self.quote_identifier(r) for r in g.to]

    def revoke(self, n, g):
        return ["REVOKE " + self._priv(g.privilege) + " ON TABLE " + self.relation(n) + " FROM " + self.quote_identifier(r) for r in g.to]

    def count_query(self, sql):
        return "SELECT COUNT(*) AS dmt_count FROM (" + sql + ") dmt_c"

    def limit_query(self, sql, n):
        return "SELECT * FROM (" + sql + ") dmt_s LIMIT " + str(n)
'''


def find_attached(marker):
    # Prefer a dependency module diff_engine already holds, so classes match.
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType) and hasattr(value, marker):
            return value
    return None


@pytest.fixture
def deps(tmp_path):
    mt = find_attached("manifest_from_dict")
    dc = find_attached("BaseDialect")
    if mt is not None and dc is not None:
        gens = [p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"]
        root = str(gens[0].parent) if gens else None
        return mt, dc, root

    repo_root = tmp_path / "repo"
    sources = [
        ("type-system", FAKE_TYPE_SYSTEM),
        ("manifest-types", FAKE_MANIFEST_TYPES),
        ("dialect-core", FAKE_DIALECT_CORE),
    ]
    loaded = {}
    for slug, source in sources:
        module_name = slug.replace("-", "_")
        d = repo_root / "gen" / slug
        d.mkdir(parents=True)
        path = d / (module_name + ".py")
        path.write_text(source)
        loaded[slug] = load_module(str(path), module_name)
    return loaded["manifest-types"], loaded["dialect-core"], str(repo_root)


def column(name, type_text, nullable, catalog=False):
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
        "meta": {"physical_type": type_text.upper()} if catalog else {},
        "renamed_from": None,
    }


def node(unique_id, resource_type, name, grants, catalog=False):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": None if catalog else "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [column("id", "bigint", False, catalog=catalog)],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": grants,
        "renamed_from": None,
        "original_file_path": None if catalog else "models/" + name + ".yml",
    }


def manifest(manifest_types, nodes, project_name="shop"):
    return manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def grant_pairs(changes, unique_id, kind):
    out = set()
    for c in changes:
        if field(c, "kind") == kind and field(c, "unique_id") == unique_id:
            d = field(c, "detail")
            out.add((str(field(d, "privilege")).lower(), field(d, "role")))
    return out


def test_ac_diff_010_grants_compared_as_sets_against_previous(deps):
    manifest_types, dialect_core, repo_root = deps
    existing_id = "entity.shop.orders"
    new_id = "entity.shop.customers"

    desired = manifest(
        manifest_types,
        [
            node(existing_id, "entity", "orders",
                 [{"privilege": "select", "to": ["analyst", "auditor"]}]),
            node(new_id, "entity", "customers",
                 [{"privilege": "select", "to": ["analyst"]}]),
        ],
    )
    previous = manifest(
        manifest_types,
        [
            node(existing_id, "entity", "orders",
                 [{"privilege": "select", "to": ["analyst", "intern"]}]),
        ],
    )
    catalog = manifest(
        manifest_types,
        [node("table.core.orders", "table", "orders", [], catalog=True)],
        project_name=None,
    )

    dialect = dialect_core.BaseDialect()
    assert field(dialect.capabilities, "grants") is True

    modes = {existing_id: {}, new_id: {}}
    result = diff_engine.diff(
        desired, catalog, dialect, modes,
        previous=previous, repo_root=repo_root,
    )
    changes = list(field(result, "changes"))

    # Existing entity: grant auditor, revoke intern, nothing for analyst.
    assert grant_pairs(changes, existing_id, "grant") == {("select", "auditor")}
    assert grant_pairs(changes, existing_id, "revoke") == {("select", "intern")}
    assert not any(
        field(c, "kind") == "create_table" and field(c, "unique_id") == existing_id
        for c in changes
    )

    # New entity: create_table plus grant select analyst.
    assert any(
        field(c, "kind") == "create_table" and field(c, "unique_id") == new_id
        for c in changes
    )
    assert grant_pairs(changes, new_id, "grant") == {("select", "analyst")}
    assert grant_pairs(changes, new_id, "revoke") == set()

    for c in changes:
        if field(c, "kind") in ("grant", "revoke"):
            assert field(c, "classification") == "safe"