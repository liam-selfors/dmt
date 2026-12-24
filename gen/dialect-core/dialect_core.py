"""Dialect core: capabilities, enforcement resolution and the ANSI base dialect."""

import copy
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, modname):
    base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
        locations = [os.path.dirname(path)]
    real = os.path.realpath(path)
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=locations)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


_mt = _load("manifest-types", "manifest_types")
_ts = _load("type-system", "type_system")


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _l(obj, name):
    return _g(obj, name) or []


# ---------------------------------------------------------------------------
# Data types and errors
# ---------------------------------------------------------------------------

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
    not_valid: bool = False
    max_identifier_length: int = 63


@dataclass
class ResolvedEnforcement:
    modes: dict = field(default_factory=dict)
    kinds: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)


class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


# ---------------------------------------------------------------------------
# Module functions
# ---------------------------------------------------------------------------

def sql_string(value):
    return "'" + value.replace("'", "''") + "'"


def _render_value(v, literal):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, str):
        return literal(v)
    if isinstance(v, float):
        return repr(v)
    return str(v)


def accepted_value_checks(node, *, literal=sql_string, quote=None):
    q = quote if quote is not None else (lambda s: s)
    entity = _g(node, "name")
    out = []
    for c in _l(node, "columns"):
        values = _g(c, "accepted_values")
        if values is None:
            continue
        col = _g(c, "name")
        rendered = ", ".join(_render_value(v, literal) for v in values)
        out.append(_mt.Check(
            name=f"ck_{entity}_{col}_values",
            expression=f"{q(col)} IN ({rendered})",
            enforcement="auto"))
    return out


def _constraints(node, checks_extra):
    items = []
    pk = _g(node, "primary_key")
    if pk is not None:
        items.append(("primary_key", pk))
    for k in _l(node, "unique_keys"):
        items.append(("unique", k))
    for k in _l(node, "foreign_keys"):
        items.append(("foreign_key", k))
    for k in _l(node, "checks"):
        items.append(("check", k))
    for k in checks_extra:
        items.append(("check", k))
    return items


def resolve_enforcement(node, capabilities, *, strict=False):
    caps = capabilities
    result = ResolvedEnforcement()
    for kind, k in _constraints(node, accepted_value_checks(node)):
        name = _g(k, "name")
        requested = _g(k, "enforcement") or "auto"
        if requested == "auto":
            mode = caps.defaults[kind]
        elif requested in ("native", "informational"):
            if requested in caps.modes[kind]:
                mode = requested
            else:
                result.errors.append(
                    f"{name}: {requested} enforcement of {kind} is not supported on {caps.dialect}")
                mode = "test"
        else:
            mode = "test"
        if strict and mode == "test":
            result.errors.append(
                f"{name}: {kind} can only be enforced by dmt test on {caps.dialect} (strict_constraints)")
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_PLAIN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_CAST = re.compile(r"::[A-Za-z0-9_ ]+(?:\([^()]*\))?$")
_DEFAULT_KEYWORDS = {
    "current_timestamp": "CURRENT_TIMESTAMP",
    "current_date": "CURRENT_DATE",
    "true": "TRUE",
    "false": "FALSE",
}
_SIMPLE_TYPES = {
    "smallint": "SMALLINT", "integer": "INTEGER", "bigint": "BIGINT",
    "float32": "REAL", "float64": "DOUBLE PRECISION", "boolean": "BOOLEAN",
    "date": "DATE", "time": "TIME", "timestamp": "TIMESTAMP",
    "timestamp_tz": "TIMESTAMP WITH TIME ZONE", "json": "JSON", "uuid": "UUID",
}


def _enclosed(s):
    if not (s.startswith("(") and s.endswith(")")):
        return False
    depth = 0
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i < len(s) - 1:
                return False
    return True


def _yes(v):
    if isinstance(v, str):
        return v.strip().upper() == "YES"
    return bool(v)


def _validated(v):
    if v is None:
        return True
    return _yes(v)


def _action(v):
    if v is None:
        return "no_action"
    return str(v).lower().replace(" ", "_")


class BaseDialect:
    name = "ansi"
    variant = None
    capabilities = Capabilities()
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}
    RESERVED = frozenset(
        "SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY "
        "FOREIGN KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT "
        "UPDATE DELETE JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH "
        "VALUES INTO DESC ASC CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT "
        "GRANT UNIQUE".split())
    _stored_names = frozenset()

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self.manifest = None

    # -- binding and names ---------------------------------------------------

    def bind(self, manifest):
        self.manifest = manifest
        return self

    def fold_identifier(self, name):
        return name

    def with_stored_names(self, names):
        other = copy.copy(self)
        other._stored_names = self._stored_names | frozenset(names)
        return other

    def quote_identifier(self, name):
        if (not self.quoting and _PLAIN.match(name)
                and name.upper() not in self.RESERVED
                and name not in self._stored_names):
            return name
        return self.quote_open + name.replace(self.quote_close, self.quote_close * 2) + self.quote_close

    def relation(self, node):
        parts = []
        database = _g(node, "database")
        if database:
            parts.append(database)
        parts.append(_g(node, "schema"))
        parts.append(_g(node, "name"))
        return ".".join(self.quote_identifier(p) for p in parts)

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def _ref_relation(self, uid):
        nodes = _g(self.manifest, "nodes") or {}
        target = nodes.get(uid)
        if target is None:
            raise ValueError(f"foreign key target {uid} is not in the bound manifest")
        return self.relation(target)

    # -- types -----------------------------------------------------------------

    def render_type(self, type_text):
        t = _ts.parse_type(type_text)
        tname = _g(t, "name")
        length = _g(t, "length")
        if tname in _SIMPLE_TYPES:
            return _SIMPLE_TYPES[tname]
        if tname == "string":
            return "VARCHAR" if length is None else f"VARCHAR({length})"
        if tname == "char":
            return f"CHAR({length})"
        if tname == "binary":
            return "VARBINARY" if length is None else f"VARBINARY({length})"
        if tname == "decimal":
            return f"DECIMAL({_g(t, 'precision')},{_g(t, 'scale')})"
        raise UnsupportedOperation(f"type {type_text} is not supported on {self.name}")

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", text.strip()).upper()
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        norm = self.normalize_physical(physical)
        text = None
        for pattern, logical in self.physical_aliases.items():
            m = re.match(pattern, norm)
            if m:
                text = m.expand(logical)
                break
        if text is None:
            if norm == "DOUBLE PRECISION":
                text = "float64"
            elif norm == "TIMESTAMP WITH TIME ZONE":
                text = "timestamp_tz"
            else:
                text = norm.lower()
        return _ts.format_type(_ts.parse_type(text))

    # -- literals and defaults -------------------------------------------------

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        t = str(text)
        return _DEFAULT_KEYWORDS.get(t.lower(), t)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if _enclosed(s):
            s = s[1:-1].strip()
        s = _CAST.sub("", s).strip()
        if s.lower() in _DEFAULT_KEYWORDS:
            return s.lower()
        return s

    def _default_text(self, c):
        default = _g(c, "default")
        if _g(c, "default_sql", False):
            return str(default)
        return self.render_default(default)

    def identity_clause(self, column):
        return "GENERATED BY DEFAULT AS IDENTITY"

    def mode_suffix(self, kind, mode):
        return " NOT ENFORCED" if mode == "informational" else ""

    def table_options(self, node):
        return ""

    def validate_physical(self, options):
        return [f"unknown physical option {k}" for k in options]

    # -- renderers -------------------------------------------------------------

    def create_schema(self, schema, database=None):
        parts = [database, schema] if database else [schema]
        return ["CREATE SCHEMA IF NOT EXISTS " + ".".join(self.quote_identifier(p) for p in parts)]

    def column_definition(self, c):
        sql = f"{self.quote_identifier(_g(c, 'name'))} {self.render_type(_g(c, 'type'))}"
        if _g(c, "identity"):
            sql += " " + self.identity_clause(c)
        if _g(c, "default") is not None:
            sql += " DEFAULT " + self._default_text(c)
        if not _g(c, "nullable", True):
            sql += " NOT NULL"
        return sql

    def constraint_body(self, kind, k, mode="native"):
        cols = self._cols(_l(k, "columns"))
        if kind == "primary_key":
            return f"PRIMARY KEY ({cols})"
        if kind == "unique":
            return f"UNIQUE ({cols})"
        if kind == "check":
            return f"CHECK ({_g(k, 'expression')})"
        ref = self._ref_relation(_g(k, "ref_unique_id"))
        sql = f"FOREIGN KEY ({cols}) REFERENCES {ref} ({self._cols(_l(k, 'referenced_columns'))})"
        if self.capabilities.fk_actions and mode == "native":
            for label, attr in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                action = _g(k, attr) or "no_action"
                if action != "no_action":
                    sql += f" {label} {action.upper().replace('_', ' ')}"
        return sql

    def _constraint_item(self, kind, k, mode):
        return (f"CONSTRAINT {self.quote_identifier(_g(k, 'name'))} "
                f"{self.constraint_body(kind, k, mode)}{self.mode_suffix(kind, mode)}")

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        caps = self.capabilities
        items = [self.column_definition(c) for c in _l(n, "columns")]
        ordered = []
        pk = _g(n, "primary_key")
        if pk is not None:
            ordered.append(("primary_key", pk))
        ordered += [("unique", k) for k in _l(n, "unique_keys")]
        ordered += [("check", k) for k in _l(n, "checks")]
        ordered += [("check", k) for k in self.accepted_value_checks(n)]
        if foreign_keys:
            ordered += [("foreign_key", k) for k in _l(n, "foreign_keys")]
        after = []
        for kind, k in ordered:
            mode = modes.get(_g(k, "name"))
            if mode not in ("native", "informational"):
                continue
            if caps.inline[kind]:
                items.append(self._constraint_item(kind, k, mode))
            else:
                after += self.add_constraint(n, kind, k, mode)
        stmt = (f"CREATE TABLE {self.relation(n)} (\n  " + ",\n  ".join(items)
                + "\n)" + self.table_options(n))
        out = [stmt] + after
        out += self.comment_table(n)
        for c in _l(n, "columns"):
            out += self.comment_column(n, c)
        if indexes:
            for i in _l(n, "indexes"):
                out += self.create_index(n, i)
        return out

    def drop_table(self, n):
        return [f"DROP TABLE {self.relation(n)}"]

    def rename_table(self, n, new_name):
        if not self.capabilities.rename_table:
            raise UnsupportedOperation(f"rename_table is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"]

    def add_column(self, n, c):
        return [f"ALTER TABLE {self.relation(n)} ADD COLUMN {self.column_definition(c)}"]

    def drop_column(self, n, name):
        return [f"ALTER TABLE {self.relation(n)} DROP COLUMN {self.quote_identifier(name)}"]

    def rename_column(self, n, old, new):
        if not self.capabilities.rename_column:
            raise UnsupportedOperation(f"rename_column is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} RENAME COLUMN "
                f"{self.quote_identifier(old)} TO {self.quote_identifier(new)}"]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
            raise UnsupportedOperation(f"alter_column_type is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN {self.quote_identifier(_g(c, 'name'))} "
                f"SET DATA TYPE {self.render_type(_g(c, 'type'))}"]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _g(c, "nullable", True) else "SET NOT NULL"
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN {self.quote_identifier(_g(c, 'name'))} {action}"]

    def alter_column_default(self, n, c):
        if _g(c, "default") is None:
            action = "DROP DEFAULT"
        else:
            action = "SET DEFAULT " + self._default_text(c)
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN {self.quote_identifier(_g(c, 'name'))} {action}"]

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        if not self.capabilities.alter_add[kind]:
            raise UnsupportedOperation(f"adding a {kind} to an existing table is not supported on {self.name}")
        sql = f"ALTER TABLE {self.relation(n)} ADD {self._constraint_item(kind, k, m)}"
        if not_valid:
            sql += " NOT VALID"
        return [sql]

    def validate_constraint(self, n, kind, name):
        return [f"ALTER TABLE {self.relation(n)} VALIDATE CONSTRAINT {self.quote_identifier(name)}"]

    def drop_constraint(self, n, kind, name):
        if not self.capabilities.drop_constraint:
            raise UnsupportedOperation(f"drop_constraint is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} DROP CONSTRAINT {self.quote_identifier(name)}"]

    def add_constraint_warning(self, n, kind, k, m):
        return None

    def create_index(self, n, i):
        if not self.capabilities.indexes:
            return []
        unique = "UNIQUE " if _g(i, "unique") else ""
        return [f"CREATE {unique}INDEX {self.quote_identifier(_g(i, 'name'))} ON "
                f"{self.relation(n)} ({self._cols(_l(i, 'columns'))})"]

    def drop_index(self, n, name):
        if not self.capabilities.indexes:
            return []
        return [f"DROP INDEX {self.quote_identifier(_g(n, 'schema'))}.{self.quote_identifier(name)}"]

    def comment_table(self, n):
        description = _g(n, "description") or ""
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(description)}"]

    def comment_column(self, n, c):
        description = _g(c, "description") or ""
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON COLUMN {self.relation(n)}.{self.quote_identifier(_g(c, 'name'))} "
                f"IS {self.string_literal(description)}"]

    def _privilege(self, g):
        p = _g(g, "privilege")
        return "ALL PRIVILEGES" if p == "all" else p.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        return [f"GRANT {priv} ON TABLE {self.relation(n)} TO {self.quote_identifier(r)}"
                for r in _l(g, "to")]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        return [f"REVOKE {priv} ON TABLE {self.relation(n)} FROM {self.quote_identifier(r)}"
                for r in _l(g, "to")]

    def rebuild_table(self, old, new, modes):
        tmp = copy.copy(new)
        tmp.name = f"{_g(new, 'name')}__dmt_new"
        tmp.checks = list(_l(new, "checks")) + self.accepted_value_checks(new)
        columns = []
        for c in _l(new, "columns"):
            c2 = copy.copy(c)
            c2.accepted_values = None
            columns.append(c2)
        tmp.columns = columns
        out = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        old_names = {_g(c, "name") for c in _l(old, "columns")}
        shared = self._cols([_g(c, "name") for c in _l(new, "columns") if _g(c, "name") in old_names])
        tmp_rel = self.relation(tmp)
        out.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} FROM {self.relation(old)}")
        out += self.drop_table(old)
        out.append(f"ALTER TABLE {tmp_rel} RENAME TO {self.quote_identifier(_g(new, 'name'))}")
        for i in _l(new, "indexes"):
            out += self.create_index(new, i)
        return out

    # -- introspection ---------------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        isch = "information_schema"
        if database:
            isch = f"{self.quote_identifier(database)}.information_schema"
        in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
        return {
            "tables": (
                f"SELECT table_schema, table_name, NULL AS comment FROM {isch}.tables "
                f"WHERE LOWER(table_schema) IN ({in_list}) AND table_type = 'BASE TABLE' "
                f"ORDER BY table_schema, table_name"),
            "columns": (
                "SELECT table_schema, table_name, column_name, ordinal_position, "
                "CASE WHEN character_maximum_length IS NOT NULL THEN data_type || '(' || "
                "CAST(character_maximum_length AS VARCHAR(20)) || ')' "
                "WHEN UPPER(data_type) IN ('DECIMAL', 'NUMERIC') THEN data_type || '(' || "
                "CAST(numeric_precision AS VARCHAR(20)) || ',' || CAST(numeric_scale AS VARCHAR(20)) || ')' "
                "ELSE data_type END AS data_type, "
                "is_nullable, column_default, NULL AS comment, is_identity "
                f"FROM {isch}.columns WHERE LOWER(table_schema) IN ({in_list}) "
                "ORDER BY table_schema, table_name, ordinal_position"),
            "key_constraints": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, tc.constraint_type, "
                "kcu.column_name, kcu.ordinal_position "
                f"FROM {isch}.table_constraints tc JOIN {isch}.key_column_usage kcu "
                "ON kcu.constraint_schema = tc.constraint_schema AND kcu.constraint_name = tc.constraint_name "
                "AND kcu.table_schema = tc.table_schema AND kcu.table_name = tc.table_name "
                f"WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') AND LOWER(tc.table_schema) IN ({in_list}) "
                "ORDER BY tc.table_schema, tc.table_name, tc.constraint_name, kcu.ordinal_position"),
            "foreign_keys": (
                "SELECT kcu.table_schema, kcu.table_name, rc.constraint_name, kcu.column_name, "
                "kcu.ordinal_position, pk.table_schema AS ref_schema, pk.table_name AS ref_table, "
                "pk.column_name AS ref_column, rc.delete_rule AS on_delete, rc.update_rule AS on_update "
                f"FROM {isch}.referential_constraints rc JOIN {isch}.key_column_usage kcu "
                "ON kcu.constraint_schema = rc.constraint_schema AND kcu.constraint_name = rc.constraint_name "
                f"JOIN {isch}.key_column_usage pk ON pk.constraint_schema = rc.unique_constraint_schema "
                "AND pk.constraint_name = rc.unique_constraint_name "
                "AND pk.ordinal_position = kcu.position_in_unique_constraint "
                f"WHERE LOWER(kcu.table_schema) IN ({in_list}) "
                "ORDER BY kcu.table_schema, kcu.table_name, rc.constraint_name, kcu.ordinal_position"),
            "checks": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
                f"FROM {isch}.table_constraints tc JOIN {isch}.check_constraints cc "
                "ON cc.constraint_schema = tc.constraint_schema AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = 'CHECK' AND LOWER(tc.table_schema) IN ({in_list}) "
                "ORDER BY tc.table_schema, tc.table_name, tc.constraint_name"),
            "indexes": (
                "SELECT CAST(NULL AS VARCHAR(128)) AS table_schema, CAST(NULL AS VARCHAR(128)) AS table_name, "
                "CAST(NULL AS VARCHAR(128)) AS index_name, CAST(NULL AS BOOLEAN) AS is_unique, "
                "CAST(NULL AS VARCHAR(128)) AS column_name, CAST(NULL AS INTEGER) AS ordinal_position "
                f"FROM {isch}.tables WHERE 1 = 0"),
        }

    def build_catalog(self, rows):
        nodes = {}
        by_table = {}
        for r in rows.get("tables", []):
            node = _mt.Node(resource_type="table", name=r.get("table_name"),
                            schema=r.get("table_schema"),
                            description=r.get("comment") or "")
            node.unique_id = "table." + _mt.relation_key(node)
            nodes[node.unique_id] = node
            by_table[(r.get("table_schema"), r.get("table_name"))] = node

        def groups(name, keyf):
            out = {}
            for r in rows.get(name, []):
                node = by_table.get((r.get("table_schema"), r.get("table_name")))
                if node is None:
                    continue
                out.setdefault((node.unique_id,) + keyf(r), []).append(r)
            for g in out.values():
                g.sort(key=lambda r: r.get("ordinal_position") or 0)
            return out

        def node_of(key):
            return nodes[key[0]]

        for key, g in groups("columns", lambda r: ()).items():
            node = node_of(key)
            for r in g:
                data_type = r.get("data_type")
                physical = self.normalize_physical(data_type)
                try:
                    ltype = self.logical_type(data_type)
                except ValueError:
                    ltype = physical
                raw = r.get("column_default")
                node.columns.append(_mt.Column(
                    name=r.get("column_name"), type=ltype,
                    nullable=_yes(r.get("is_nullable")),
                    default=self.normalize_default(raw),
                    identity=_yes(r.get("is_identity")),
                    description=r.get("comment") or "",
                    meta={"physical_type": physical},
                    default_printed=None if raw is None else str(raw).strip()))

        for key, g in groups("key_constraints",
                             lambda r: (r.get("constraint_name"), r.get("constraint_id"))).items():
            node = node_of(key)
            k = _mt.KeyConstraint(name=key[1], columns=[r.get("column_name") for r in g])
            if g[0].get("constraint_type") == "PRIMARY KEY":
                node.primary_key = k
            else:
                node.unique_keys.append(k)

        unvalidated_fks = {}
        unvalidated_checks = {}
        for key, g in groups("foreign_keys",
                             lambda r: (r.get("constraint_name"), r.get("constraint_id"))).items():
            node = node_of(key)
            first = g[0]
            ref = _mt.Node(schema=first.get("ref_schema"), name=first.get("ref_table"))
            node.foreign_keys.append(_mt.ForeignKey(
                name=key[1], columns=[r.get("column_name") for r in g],
                ref_unique_id="table." + _mt.relation_key(ref),
                referenced_columns=[r.get("ref_column") for r in g],
                on_delete=_action(first.get("on_delete")),
                on_update=_action(first.get("on_update"))))
            if not _validated(first.get("is_validated")):
                unvalidated_fks.setdefault(node.unique_id, []).append(key[1])

        for r in rows.get("checks", []):
            node = by_table.get((r.get("table_schema"), r.get("table_name")))
            if node is None:
                continue
            node.checks.append(_mt.Check(name=r.get("constraint_name"),
                                         expression=r.get("check_clause")))
            if not _validated(r.get("is_validated")):
                unvalidated_checks.setdefault(node.unique_id, []).append(r.get("constraint_name"))

        for key, g in groups("indexes", lambda r: (r.get("index_name"),)).items():
            node = node_of(key)
            node.indexes.append(_mt.Index(name=key[1], columns=[r.get("column_name") for r in g],
                                          unique=_yes(g[0].get("is_unique"))))

        for uid in set(unvalidated_fks) | set(unvalidated_checks):
            nodes[uid].meta["unvalidated_constraints"] = (
                sorted(unvalidated_fks.get(uid, [])) + sorted(unvalidated_checks.get(uid, [])))

        return _mt.Manifest(project_name=None, nodes=nodes)

    # -- tests -----------------------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind == "not_null":
            return f"SELECT * FROM {rel} WHERE {self.quote_identifier(_g(k, 'name'))} IS NULL"
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_g(k, 'expression')})"
        cols = [self.quote_identifier(c) for c in _l(k, "columns")]
        col_list = ", ".join(cols)
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
        if kind == "foreign_key":
            ref = self._ref_relation(_g(k, "ref_unique_id"))
            refs = [self.quote_identifier(c) for c in _l(k, "referenced_columns")]
            join = " AND ".join(f"p.{rc} = c.{cc}" for rc, cc in zip(refs, cols))
            return (f"SELECT {col_list} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                    f"(SELECT 1 FROM {ref} p WHERE {join})")
        sql = (f"SELECT {col_list}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
               f"GROUP BY {col_list} HAVING COUNT(*) > 1")
        if kind == "primary_key":
            any_null = " OR ".join(f"{c} IS NULL" for c in cols)
            sql += f" UNION ALL SELECT {col_list}, 1 FROM {rel} WHERE {any_null}"
        return sql

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal, quote=self.quote_identifier)

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"


# ---------------------------------------------------------------------------
# Name alignment
# ---------------------------------------------------------------------------

def _catalog_names(cn):
    names = [_g(cn, "schema"), _g(cn, "name")]
    names += [_g(c, "name") for c in _l(cn, "columns")]
    pk = _g(cn, "primary_key")
    if pk is not None:
        names.append(_g(pk, "name"))
    for attr in ("unique_keys", "checks", "foreign_keys", "indexes"):
        names += [_g(x, "name") for x in _l(cn, attr)]
    return names


def align_names(manifest, catalog, dialect):
    if dialect.quoting:
        return manifest, dialect
    cat_nodes = list((_g(catalog, "nodes") or {}).values())
    stored = set()
    for cn in cat_nodes:
        for s in _catalog_names(cn):
            if s is not None and dialect.fold_identifier(s) != s:
                stored.add(s)
    if not stored:
        return manifest, dialect

    def match(name, candidates):
        if name is None:
            return None
        if name in candidates:
            return name
        ci = list(dict.fromkeys(c for c in candidates
                                if c is not None and c.lower() == name.lower()))
        if len(ci) == 1:
            return ci[0]
        if len(ci) > 1:
            raise ValueError(
                f"{name} matches several catalog names that differ only in case: {', '.join(ci)}")
        if name in stored:
            return dialect.fold_identifier(name)
        return name

    by_schema = {}
    for cn in cat_nodes:
        by_schema.setdefault(_g(cn, "schema"), []).append(cn)

    out = copy.deepcopy(manifest)
    nodes = _g(out, "nodes") or {}
    cat_of = {}
    for uid, n in nodes.items():
        schema = match(_g(n, "schema"), list(by_schema))
        tables = by_schema.get(schema, [])
        tnames = [_g(t, "name") for t in tables]
        name = match(_g(n, "name"), tnames)
        n.schema = schema
        n.name = name
        n.renamed_from = match(_g(n, "renamed_from"), tnames)
        cat_of[uid] = next((t for t in tables if _g(t, "name") == name), None)

    for uid, n in nodes.items():
        cn = cat_of[uid]
        ccols = [_g(c, "name") for c in _l(cn, "columns")]
        for c in _l(n, "columns"):
            c.name = match(_g(c, "name"), ccols)
            c.renamed_from = match(_g(c, "renamed_from"), ccols)
        cat_keys = list(_l(cn, "unique_keys"))
        cpk = _g(cn, "primary_key")
        if cpk is not None:
            cat_keys.insert(0, cpk)
        knames = [_g(k, "name") for k in cat_keys]
        keys = list(_l(n, "unique_keys"))
        pk = _g(n, "primary_key")
        if pk is not None:
            keys.insert(0, pk)
        for k in keys:
            k.name = match(_g(k, "name"), knames)
            k.columns = [match(x, ccols) for x in _l(k, "columns")]
        cnames = [_g(k, "name") for k in _l(cn, "checks")]
        for k in _l(n, "checks"):
            k.name = match(_g(k, "name"), cnames)
        fnames = [_g(k, "name") for k in _l(cn, "foreign_keys")]
        for k in _l(n, "foreign_keys"):
            k.name = match(_g(k, "name"), fnames)
            k.columns = [match(x, ccols) for x in _l(k, "columns")]
            rcols = [_g(c, "name") for c in _l(cat_of.get(_g(k, "ref_unique_id")), "columns")]
            k.referenced_columns = [match(x, rcols) for x in _l(k, "referenced_columns")]
        inames = [_g(i, "name") for t in by_schema.get(_g(n, "schema"), []) for i in _l(t, "indexes")]
        for i in _l(n, "indexes"):
            i.name = match(_g(i, "name"), inames)
            i.columns = [match(x, ccols) for x in _l(i, "columns")]

    return out, dialect.with_stored_names(stored)
