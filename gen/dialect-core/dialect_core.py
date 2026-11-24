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

def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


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
    cached = sys.modules.get(modname)
    if cached is not None:
        cached_file = getattr(cached, "__file__", None) or ""
        if os.path.abspath(cached_file) == os.path.abspath(path):
            return cached
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=locations)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _mt():
    return _load("manifest-types", "manifest_types")


def _ts():
    return _load("type-system", "type_system")


# ---------------------------------------------------------------------------
# Errors and data
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


def _kinds(value):
    return lambda: {"primary_key": value, "unique": value,
                    "foreign_key": value, "check": value}


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: dict = field(default_factory=lambda: {
        "primary_key": ["native"], "unique": ["native"],
        "foreign_key": ["native"], "check": ["native"]})
    defaults: dict = field(default_factory=_kinds("native"))
    inline: dict = field(default_factory=_kinds(True))
    alter_add: dict = field(default_factory=_kinds(True))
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
    max_identifier_length: int = 63


@dataclass
class ResolvedEnforcement:
    modes: dict = field(default_factory=dict)
    kinds: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Library functions
# ---------------------------------------------------------------------------

def sql_string(value):
    return "'" + value.replace("'", "''") + "'"


def _literal(v):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, str):
        return sql_string(v)
    if isinstance(v, float):
        return repr(v)
    return str(v)


def accepted_value_checks(node):
    mt = _mt()
    entity = _get(node, "name")
    out = []
    for c in _get(node, "columns") or []:
        values = _get(c, "accepted_values")
        if values is None:
            continue
        col = _get(c, "name")
        expr = "%s IN (%s)" % (col, ", ".join(_literal(v) for v in values))
        out.append(mt.Check(name="ck_%s_%s_values" % (entity, col),
                            expression=expr, enforcement="auto"))
    return out


def _constraint_groups(node):
    pk = _get(node, "primary_key")
    pks = [("primary_key", pk)] if pk is not None else []
    uqs = [("unique", k) for k in _get(node, "unique_keys") or []]
    fks = [("foreign_key", k) for k in _get(node, "foreign_keys") or []]
    cks = [("check", k) for k in _get(node, "checks") or []]
    cks += [("check", k) for k in accepted_value_checks(node)]
    return pks, uqs, fks, cks


def resolve_enforcement(node, capabilities, *, strict=False):
    pks, uqs, fks, cks = _constraint_groups(node)
    dialect = capabilities.dialect
    result = ResolvedEnforcement()
    for kind, k in pks + uqs + fks + cks:
        name = _get(k, "name")
        requested = _get(k, "enforcement")
        if requested == "auto":
            mode = capabilities.defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in capabilities.modes[kind]:
            mode = requested
        else:
            result.errors.append(
                "%s: %s enforcement of %s is not supported on %s"
                % (name, requested, kind, dialect))
            mode = "test"
        if strict and mode == "test":
            result.errors.append(
                "%s: %s can only be enforced by dmt test on %s (strict_constraints)"
                % (name, kind, dialect))
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


def _flag(v):
    if isinstance(v, str):
        return v.upper() == "YES"
    return bool(v)


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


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
    TYPE_NAMES = {
        "string": "VARCHAR", "char": "CHAR", "smallint": "SMALLINT",
        "integer": "INTEGER", "bigint": "BIGINT", "decimal": "DECIMAL",
        "float32": "REAL", "float64": "DOUBLE PRECISION",
        "boolean": "BOOLEAN", "date": "DATE", "time": "TIME",
        "timestamp": "TIMESTAMP", "timestamp_tz": "TIMESTAMP WITH TIME ZONE",
        "binary": "VARBINARY", "json": "JSON", "uuid": "UUID",
    }
    DEFAULT_KEYWORDS = {
        "current_timestamp": "CURRENT_TIMESTAMP",
        "current_date": "CURRENT_DATE",
        "true": "TRUE",
        "false": "FALSE",
    }

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self._manifest = None

    # -- binding -----------------------------------------------------------

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _ref_relation(self, fk):
        uid = _get(fk, "ref_unique_id")
        if self._manifest is None:
            raise ValueError("cannot resolve foreign key target %s: no manifest bound" % uid)
        nodes = _get(self._manifest, "nodes") or {}
        if uid not in nodes:
            raise ValueError("foreign key target %s is not in the bound manifest" % uid)
        return self.relation(nodes[uid])

    # -- hooks -------------------------------------------------------------

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT_RE.match(name)
                and name.upper() not in self.RESERVED):
            return name
        return (self.quote_open
                + name.replace(self.quote_close, self.quote_close * 2)
                + self.quote_close)

    def relation(self, node):
        parts = []
        database = _get(node, "database")
        if database:
            parts.append(database)
        parts.append(_get(node, "schema"))
        parts.append(_get(node, "name"))
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = _ts().parse_type(type_text)
        tname = _get(t, "name")
        if tname not in self.TYPE_NAMES:
            raise UnsupportedOperation(
                "type %s is not supported on %s" % (type_text, self.name))
        base = self.TYPE_NAMES[tname]
        if tname == "decimal":
            return "%s(%s,%s)" % (base, _get(t, "precision"), _get(t, "scale"))
        length = _get(t, "length")
        if length is not None:
            return "%s(%s)" % (base, length)
        return base

    def normalize_physical(self, text):
        s = " ".join(text.upper().split())
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        norm = self.normalize_physical(physical)
        text = None
        for pattern, logical in self.physical_aliases.items():
            m = re.fullmatch(pattern, norm)
            if m:
                text = m.expand(logical)
                break
        if text is None:
            text = norm
            m = re.fullmatch(r"([A-Z ]+?)(\(.*\))?", norm)
            reverse = {v: k for k, v in self.TYPE_NAMES.items()}
            if m and m.group(1) in reverse:
                text = reverse[m.group(1)] + (m.group(2) or "")
        ts = _ts()
        return ts.format_type(ts.parse_type(text))

    def render_default(self, text):
        return self.DEFAULT_KEYWORDS.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw)
        if s.startswith("(") and s.endswith(")"):
            s = s[1:-1]
        s = re.sub(r"::[A-Za-z][A-Za-z0-9_ ()]*$", "", s)
        if s.lower() in self.DEFAULT_KEYWORDS:
            return s.lower()
        return s

    def identity_clause(self, column):
        return "GENERATED BY DEFAULT AS IDENTITY"

    def mode_suffix(self, kind, mode):
        return " NOT ENFORCED" if mode == "informational" else ""

    def table_options(self, node):
        return ""

    def validate_physical(self, options):
        return ["unknown physical option %s" % k for k in options]

    # -- renderers ---------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def create_schema(self, schema, database=None):
        target = self.quote_identifier(schema)
        if database is not None:
            target = self.quote_identifier(database) + "." + target
        return ["CREATE SCHEMA IF NOT EXISTS %s" % target]

    def column_definition(self, c):
        sql = "%s %s" % (self.quote_identifier(_get(c, "name")),
                         self.render_type(_get(c, "type")))
        if _get(c, "identity"):
            sql += " " + self.identity_clause(c)
        default = _get(c, "default")
        if default is not None:
            sql += " DEFAULT %s" % self.render_default(default)
        if not _get(c, "nullable"):
            sql += " NOT NULL"
        return sql

    def constraint_body(self, kind, k, mode="native"):
        if kind == "check":
            return "CHECK (%s)" % _get(k, "expression")
        cols = self._cols(_get(k, "columns"))
        if kind == "foreign_key":
            sql = "FOREIGN KEY (%s) REFERENCES %s (%s)" % (
                cols, self._ref_relation(k), self._cols(_get(k, "referenced_columns")))
            if self.capabilities.fk_actions and mode == "native":
                for label, attr in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                    action = _get(k, attr)
                    if action != "no_action":
                        sql += " %s %s" % (label, action.upper().replace("_", " "))
            return sql
        prefix = "PRIMARY KEY" if kind == "primary_key" else "UNIQUE"
        return "%s (%s)" % (prefix, cols)

    def create_table(self, n, modes, *, foreign_keys=True):
        pks, uqs, fks, cks = _constraint_groups(n)
        items = [self.column_definition(c) for c in _get(n, "columns") or []]
        deferred = []
        for kind, k in pks + uqs + cks + fks:
            if kind == "foreign_key" and not foreign_keys:
                continue
            kname = _get(k, "name")
            mode = modes.get(kname)
            if mode not in ("native", "informational"):
                continue
            if self.capabilities.inline[kind]:
                items.append("CONSTRAINT %s %s%s" % (
                    self.quote_identifier(kname),
                    self.constraint_body(kind, k, mode),
                    self.mode_suffix(kind, mode)))
            else:
                deferred.extend(self.add_constraint(n, kind, k, mode))
        stmt = ("CREATE TABLE %s (\n" % self.relation(n)
                + ",\n".join("  " + i for i in items)
                + "\n)" + self.table_options(n))
        out = [stmt] + deferred
        out.extend(self.comment_table(n))
        for c in _get(n, "columns") or []:
            out.extend(self.comment_column(n, c))
        for i in _get(n, "indexes") or []:
            out.extend(self.create_index(n, i))
        return out

    def drop_table(self, n):
        return ["DROP TABLE %s" % self.relation(n)]

    def rename_table(self, n, new_name):
        if not self.capabilities.rename_table:
            raise UnsupportedOperation("rename_table is not supported on %s" % self.name)
        return ["ALTER TABLE %s RENAME TO %s" % (self.relation(n), self.quote_identifier(new_name))]

    def add_column(self, n, c):
        return ["ALTER TABLE %s ADD COLUMN %s" % (self.relation(n), self.column_definition(c))]

    def drop_column(self, n, name):
        return ["ALTER TABLE %s DROP COLUMN %s" % (self.relation(n), self.quote_identifier(name))]

    def rename_column(self, n, old, new):
        if not self.capabilities.rename_column:
            raise UnsupportedOperation("rename_column is not supported on %s" % self.name)
        return ["ALTER TABLE %s RENAME COLUMN %s TO %s" % (
            self.relation(n), self.quote_identifier(old), self.quote_identifier(new))]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
            raise UnsupportedOperation("alter_column_type is not supported on %s" % self.name)
        return ["ALTER TABLE %s ALTER COLUMN %s SET DATA TYPE %s" % (
            self.relation(n), self.quote_identifier(_get(c, "name")),
            self.render_type(_get(c, "type")))]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _get(c, "nullable") else "SET NOT NULL"
        return ["ALTER TABLE %s ALTER COLUMN %s %s" % (
            self.relation(n), self.quote_identifier(_get(c, "name")), action)]

    def alter_column_default(self, n, c):
        default = _get(c, "default")
        if default is None:
            action = "DROP DEFAULT"
        else:
            action = "SET DEFAULT %s" % self.render_default(default)
        return ["ALTER TABLE %s ALTER COLUMN %s %s" % (
            self.relation(n), self.quote_identifier(_get(c, "name")), action)]

    def add_constraint(self, n, kind, k, m):
        if not self.capabilities.alter_add[kind]:
            raise UnsupportedOperation(
                "adding a %s constraint is not supported on %s" % (kind, self.name))
        return ["ALTER TABLE %s ADD CONSTRAINT %s %s%s" % (
            self.relation(n), self.quote_identifier(_get(k, "name")),
            self.constraint_body(kind, k, m), self.mode_suffix(kind, m))]

    def drop_constraint(self, n, kind, name):
        if not self.capabilities.drop_constraint:
            raise UnsupportedOperation("drop_constraint is not supported on %s" % self.name)
        return ["ALTER TABLE %s DROP CONSTRAINT %s" % (self.relation(n), self.quote_identifier(name))]

    def create_index(self, n, i):
        if not self.capabilities.indexes:
            return []
        unique = "UNIQUE " if _get(i, "unique") else ""
        return ["CREATE %sINDEX %s ON %s (%s)" % (
            unique, self.quote_identifier(_get(i, "name")), self.relation(n),
            self._cols(_get(i, "columns")))]

    def drop_index(self, n, name):
        if not self.capabilities.indexes:
            return []
        return ["DROP INDEX %s.%s" % (self.quote_identifier(_get(n, "schema")),
                                      self.quote_identifier(name))]

    def comment_table(self, n):
        description = _get(n, "description")
        if not self.capabilities.comments or not description:
            return []
        return ["COMMENT ON TABLE %s IS %s" % (self.relation(n), sql_string(description))]

    def comment_column(self, n, c):
        description = _get(c, "description")
        if not self.capabilities.comments or not description:
            return []
        return ["COMMENT ON COLUMN %s.%s IS %s" % (
            self.relation(n), self.quote_identifier(_get(c, "name")), sql_string(description))]

    def _privilege(self, g):
        privilege = _get(g, "privilege")
        return "ALL PRIVILEGES" if privilege == "all" else privilege.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return ["GRANT %s ON TABLE %s TO %s" % (priv, rel, self.quote_identifier(r))
                for r in _get(g, "to") or []]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return ["REVOKE %s ON TABLE %s FROM %s" % (priv, rel, self.quote_identifier(r))
                for r in _get(g, "to") or []]

    def rebuild_table(self, old, new, modes):
        tmp = copy.copy(new)
        tmp.name = _get(new, "name") + "__dmt_new"
        old_names = {_get(c, "name") for c in _get(old, "columns") or []}
        shared = self._cols([_get(c, "name") for c in _get(new, "columns") or []
                             if _get(c, "name") in old_names])
        tmp_rel = self.relation(tmp)
        out = self.create_table(tmp, modes, foreign_keys=False)
        out.append("INSERT INTO %s (%s) SELECT %s FROM %s" % (
            tmp_rel, shared, shared, self.relation(old)))
        out.extend(self.drop_table(old))
        out.append("ALTER TABLE %s RENAME TO %s" % (
            tmp_rel, self.quote_identifier(_get(new, "name"))))
        return out

    # -- introspection -----------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        isch = "information_schema"
        if database is not None:
            isch = self.quote_identifier(database) + "." + isch
        in_list = ", ".join(sql_string(s.lower()) for s in schemas)

        def where(alias):
            return "LOWER(%stable_schema) IN (%s)" % (alias, in_list)

        return {
            "tables": (
                "SELECT table_schema, table_name, NULL AS comment "
                "FROM %s.tables WHERE table_type = 'BASE TABLE' AND %s" % (isch, where(""))),
            "columns": (
                "SELECT table_schema, table_name, column_name, ordinal_position, "
                "CASE WHEN character_maximum_length IS NOT NULL "
                "THEN data_type || '(' || CAST(character_maximum_length AS VARCHAR) || ')' "
                "WHEN UPPER(data_type) IN ('DECIMAL', 'NUMERIC') "
                "THEN data_type || '(' || CAST(numeric_precision AS VARCHAR) || ',' "
                "|| CAST(numeric_scale AS VARCHAR) || ')' "
                "ELSE data_type END AS data_type, "
                "is_nullable, column_default, NULL AS comment, is_identity "
                "FROM %s.columns WHERE %s" % (isch, where(""))),
            "key_constraints": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, "
                "tc.constraint_type, kcu.column_name, kcu.ordinal_position "
                "FROM %s.table_constraints tc "
                "JOIN %s.key_column_usage kcu "
                "ON kcu.constraint_schema = tc.constraint_schema "
                "AND kcu.constraint_name = tc.constraint_name "
                "AND kcu.table_schema = tc.table_schema "
                "AND kcu.table_name = tc.table_name "
                "WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') AND %s"
                % (isch, isch, where("tc."))),
            "foreign_keys": (
                "SELECT kcu.table_schema, kcu.table_name, kcu.constraint_name, "
                "kcu.column_name, kcu.ordinal_position, "
                "pk.table_schema AS ref_schema, pk.table_name AS ref_table, "
                "pk.column_name AS ref_column, "
                "rc.delete_rule AS on_delete, rc.update_rule AS on_update "
                "FROM %s.referential_constraints rc "
                "JOIN %s.key_column_usage kcu "
                "ON kcu.constraint_schema = rc.constraint_schema "
                "AND kcu.constraint_name = rc.constraint_name "
                "JOIN %s.key_column_usage pk "
                "ON pk.constraint_schema = rc.unique_constraint_schema "
                "AND pk.constraint_name = rc.unique_constraint_name "
                "AND pk.ordinal_position = kcu.position_in_unique_constraint "
                "WHERE %s" % (isch, isch, isch, where("kcu."))),
            "checks": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
                "FROM %s.table_constraints tc "
                "JOIN %s.check_constraints cc "
                "ON cc.constraint_schema = tc.constraint_schema "
                "AND cc.constraint_name = tc.constraint_name "
                "WHERE tc.constraint_type = 'CHECK' AND %s" % (isch, isch, where("tc."))),
            "indexes": (
                "SELECT NULL AS table_schema, NULL AS table_name, NULL AS index_name, "
                "NULL AS is_unique, NULL AS column_name, NULL AS ordinal_position "
                "WHERE 1 = 0"),
        }

    def build_catalog(self, rows):
        mt = _mt()

        def key(schema, table):
            return (schema.lower(), table.lower())

        def grouped(query, name_field):
            groups = {}
            for r in rows.get(query, []):
                k = key(r["table_schema"], r["table_name"])
                groups.setdefault(k, {}).setdefault(r[name_field], []).append(r)
            for by_name in groups.values():
                for lst in by_name.values():
                    lst.sort(key=lambda r: int(r["ordinal_position"]))
            return groups

        columns = {}
        for r in rows.get("columns", []):
            columns.setdefault(key(r["table_schema"], r["table_name"]), []).append(r)
        keys = grouped("key_constraints", "constraint_name")
        fks = grouped("foreign_keys", "constraint_name")
        idx = grouped("indexes", "index_name")
        checks = {}
        for r in rows.get("checks", []):
            checks.setdefault(key(r["table_schema"], r["table_name"]), []).append(r)

        nodes = {}
        for t in rows.get("tables", []):
            node = mt.Node(resource_type="table", name=t["table_name"],
                           schema=t["table_schema"], description=t.get("comment") or "")
            node.unique_id = "table." + mt.relation_key(node)
            tk = key(t["table_schema"], t["table_name"])

            for r in sorted(columns.get(tk, []), key=lambda r: int(r["ordinal_position"])):
                data_type = r["data_type"]
                physical = self.normalize_physical(data_type)
                try:
                    logical = self.logical_type(data_type)
                except ValueError:
                    logical = physical
                node.columns.append(mt.Column(
                    name=r["column_name"], type=logical,
                    nullable=_flag(r["is_nullable"]),
                    default=self.normalize_default(r.get("column_default")),
                    identity=_flag(r.get("is_identity")),
                    description=r.get("comment") or "",
                    meta={"physical_type": physical}))

            for cname, lst in keys.get(tk, {}).items():
                kc = mt.KeyConstraint(name=cname, columns=[r["column_name"] for r in lst])
                if lst[0]["constraint_type"] == "PRIMARY KEY":
                    node.primary_key = kc
                else:
                    node.unique_keys.append(kc)

            for cname, lst in fks.get(tk, {}).items():
                first = lst[0]
                ref = mt.Node(name=first["ref_table"], schema=first["ref_schema"])
                node.foreign_keys.append(mt.ForeignKey(
                    name=cname,
                    columns=[r["column_name"] for r in lst],
                    ref_unique_id="table." + mt.relation_key(ref),
                    referenced_columns=[r["ref_column"] for r in lst],
                    on_delete=(first.get("on_delete") or "no_action").lower().replace(" ", "_"),
                    on_update=(first.get("on_update") or "no_action").lower().replace(" ", "_")))

            for r in checks.get(tk, []):
                node.checks.append(mt.Check(name=r["constraint_name"],
                                            expression=r["check_clause"]))

            for iname, lst in idx.get(tk, {}).items():
                node.indexes.append(mt.Index(name=iname,
                                             columns=[r["column_name"] for r in lst],
                                             unique=_flag(lst[0]["is_unique"])))

            nodes[node.unique_id] = node
        return mt.Manifest(project_name=None, nodes=nodes)

    # -- integrity tests ---------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind == "not_null":
            return "SELECT * FROM %s WHERE %s IS NULL" % (
                rel, self.quote_identifier(_get(k, "name")))
        if kind == "check":
            return "SELECT * FROM %s WHERE NOT (%s)" % (rel, _get(k, "expression"))
        cols = [self.quote_identifier(c) for c in _get(k, "columns")]
        col_list = ", ".join(cols)
        not_null = " AND ".join("%s IS NOT NULL" % c for c in cols)
        if kind == "foreign_key":
            refs = [self.quote_identifier(c) for c in _get(k, "referenced_columns")]
            join = " AND ".join("p.%s = c.%s" % (rc, cc) for rc, cc in zip(refs, cols))
            return ("SELECT %s FROM %s c WHERE %s AND NOT EXISTS "
                    "(SELECT 1 FROM %s p WHERE %s)"
                    % (col_list, rel, not_null, self._ref_relation(k), join))
        sql = ("SELECT %s, COUNT(*) AS dmt_count FROM %s WHERE %s GROUP BY %s "
               "HAVING COUNT(*) > 1" % (col_list, rel, not_null, col_list))
        if kind == "primary_key":
            any_null = " OR ".join("%s IS NULL" % c for c in cols)
            sql += " UNION ALL SELECT %s, 1 FROM %s WHERE %s" % (col_list, rel, any_null)
        return sql

    def count_query(self, sql):
        return "SELECT COUNT(*) AS dmt_count FROM (%s) dmt_c" % sql

    def limit_query(self, sql, n):
        return "SELECT * FROM (%s) dmt_s LIMIT %s" % (sql, n)
