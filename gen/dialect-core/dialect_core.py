"""Dialect core: capabilities, enforcement resolution and the ANSI base dialect."""

import copy
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen":
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return os.path.dirname(p)


def _load(slug, modname):
    base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    package = not os.path.isfile(path)
    if package:
        path = os.path.join(base, modname, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path,
        submodule_search_locations=[os.path.dirname(path)] if package else None)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _mt():
    return _load("manifest-types", "manifest_types")


def _ts():
    return _load("type-system", "type_system")


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _l(obj, key):
    return list(_g(obj, key) or [])


def _replace(obj, **kw):
    if isinstance(obj, dict):
        d = dict(obj)
        d.update(kw)
        return d
    c = copy.copy(obj)
    for k, v in kw.items():
        setattr(c, k, v)
    return c


# ---------------------------------------------------------------------------
# Errors and data
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


_KINDS = ("primary_key", "unique", "foreign_key", "check")


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: Dict[str, List[str]] = field(
        default_factory=lambda: {k: ["native"] for k in _KINDS})
    defaults: Dict[str, str] = field(
        default_factory=lambda: {k: "native" for k in _KINDS})
    inline: Dict[str, bool] = field(
        default_factory=lambda: {k: True for k in _KINDS})
    alter_add: Dict[str, bool] = field(
        default_factory=lambda: {k: True for k in _KINDS})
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
    modes: Dict[str, str] = field(default_factory=dict)
    kinds: Dict[str, str] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Module functions
# ---------------------------------------------------------------------------

def sql_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _value_text(v, literal):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, str):
        return literal(v)
    if isinstance(v, float):
        return repr(v)
    return str(v)


def accepted_value_checks(node, *, literal=sql_string) -> list:
    mt = _mt()
    entity = _g(node, "name")
    out = []
    for c in _l(node, "columns"):
        values = _g(c, "accepted_values")
        if values is None:
            continue
        col = _g(c, "name")
        expr = "%s IN (%s)" % (col, ", ".join(_value_text(v, literal) for v in values))
        out.append(mt.Check(name="ck_%s_%s_values" % (entity, col),
                            expression=expr, enforcement="auto"))
    return out


def _resolution_constraints(node, avc):
    items = []
    pk = _g(node, "primary_key")
    if pk is not None:
        items.append(("primary_key", pk))
    items += [("unique", k) for k in _l(node, "unique_keys")]
    items += [("foreign_key", k) for k in _l(node, "foreign_keys")]
    items += [("check", k) for k in _l(node, "checks")]
    items += [("check", k) for k in avc]
    return items


def resolve_enforcement(node, capabilities, *, strict: bool = False) -> ResolvedEnforcement:
    dialect = _g(capabilities, "dialect")
    supported = _g(capabilities, "modes")
    defaults = _g(capabilities, "defaults")
    result = ResolvedEnforcement()
    for kind, k in _resolution_constraints(node, accepted_value_checks(node)):
        name = _g(k, "name")
        requested = _g(k, "enforcement")
        if requested == "auto":
            mode = defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in supported[kind]:
            mode = requested
        else:
            result.errors.append("%s: %s enforcement of %s is not supported on %s"
                                 % (name, requested, kind, dialect))
            mode = "test"
        if strict and mode == "test":
            result.errors.append("%s: %s can only be enforced by dmt test on %s (strict_constraints)"
                                 % (name, kind, dialect))
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CAST_RE = re.compile(r"::[A-Za-z0-9_ ]+(?:\([^()]*\))?$")
_PORTABLE_DEFAULTS = ("current_timestamp", "current_date", "true", "false")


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
        return v.upper() == "YES"
    return bool(v)


def _validated(v):
    if v is None:
        return True
    return _yes(v)


def _action(v):
    if v is None:
        return "no_action"
    return v.lower().replace(" ", "_")


def _ordered(rows):
    return sorted(rows, key=lambda r: int(r["ordinal_position"]))


class BaseDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'
    capabilities = Capabilities()
    physical_aliases: Dict[str, str] = {}
    RESERVED = frozenset("""
        SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY
        FOREIGN KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT
        UPDATE DELETE JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH
        VALUES INTO DESC ASC CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT
        GRANT UNIQUE
    """.split())
    TYPE_NAMES = {
        "string": "VARCHAR", "char": "CHAR", "smallint": "SMALLINT",
        "integer": "INTEGER", "bigint": "BIGINT", "float32": "REAL",
        "float64": "DOUBLE PRECISION", "boolean": "BOOLEAN", "date": "DATE",
        "time": "TIME", "timestamp": "TIMESTAMP",
        "timestamp_tz": "TIMESTAMP WITH TIME ZONE", "binary": "VARBINARY",
        "json": "JSON", "uuid": "UUID",
    }
    DEFAULT_KEYWORDS = {
        "current_timestamp": "CURRENT_TIMESTAMP", "current_date": "CURRENT_DATE",
        "true": "TRUE", "false": "FALSE",
    }

    def __init__(self, *, quoting: bool = False):
        self.quoting = quoting
        self._manifest = None

    # -- binding -----------------------------------------------------------

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _ref_relation(self, fk):
        uid = _g(fk, "ref_unique_id")
        nodes = {} if self._manifest is None else (_g(self._manifest, "nodes") or {})
        if uid not in nodes:
            raise ValueError("foreign key target %s is not in the bound manifest" % uid)
        return self.relation(nodes[uid])

    # -- hooks -------------------------------------------------------------

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT_RE.match(name)
                and name.upper() not in self.RESERVED):
            return name
        return self.quote_open + name.replace(self.quote_close, self.quote_close * 2) + self.quote_close

    def relation(self, node):
        parts = []
        database = _g(node, "database")
        if database:
            parts.append(database)
        parts += [_g(node, "schema"), _g(node, "name")]
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = _ts().parse_type(type_text)
        name = _g(t, "name")
        if name in ("geography", "array", "struct"):
            raise UnsupportedOperation("type %s is not supported on %s" % (type_text, self.name))
        if name == "decimal":
            return "DECIMAL(%s,%s)" % (_g(t, "precision"), _g(t, "scale"))
        base = self.TYPE_NAMES[name]
        length = _g(t, "length")
        return base if length is None else "%s(%s)" % (base, length)

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", text.strip().upper())
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        text = None
        for pattern, logical in self.physical_aliases.items():
            m = re.fullmatch(pattern, p)
            if m:
                text = m.expand(logical)
                break
        if text is None:
            text = {"DOUBLE PRECISION": "float64",
                    "TIMESTAMP WITH TIME ZONE": "timestamp_tz"}.get(p, p.lower())
        ts = _ts()
        return ts.format_type(ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        return self.DEFAULT_KEYWORDS.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if _enclosed(s):
            s = s[1:-1].strip()
        s = _CAST_RE.sub("", s).strip()
        if s.lower() in _PORTABLE_DEFAULTS:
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

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal)

    # -- helpers -------------------------------------------------------------

    def _cols(self, cols):
        return ", ".join(self.quote_identifier(c) for c in cols)

    def _table_constraints(self, n, foreign_keys=True):
        items = []
        pk = _g(n, "primary_key")
        if pk is not None:
            items.append(("primary_key", pk))
        items += [("unique", k) for k in _l(n, "unique_keys")]
        items += [("check", k) for k in _l(n, "checks")]
        items += [("check", k) for k in self.accepted_value_checks(n)]
        if foreign_keys:
            items += [("foreign_key", k) for k in _l(n, "foreign_keys")]
        return items

    # -- renderers -----------------------------------------------------------

    def create_schema(self, schema, database=None):
        target = self.quote_identifier(schema)
        if database is not None:
            target = self.quote_identifier(database) + "." + target
        return ["CREATE SCHEMA IF NOT EXISTS %s" % target]

    def column_definition(self, c):
        sql = "%s %s" % (self.quote_identifier(_g(c, "name")), self.render_type(_g(c, "type")))
        if _g(c, "identity"):
            sql += " " + self.identity_clause(c)
        default = _g(c, "default")
        if default is not None:
            sql += " DEFAULT %s" % self.render_default(default)
        if not _g(c, "nullable"):
            sql += " NOT NULL"
        return sql

    def constraint_body(self, kind, k, mode="native"):
        if kind == "primary_key":
            return "PRIMARY KEY (%s)" % self._cols(_l(k, "columns"))
        if kind == "unique":
            return "UNIQUE (%s)" % self._cols(_l(k, "columns"))
        if kind == "check":
            return "CHECK (%s)" % _g(k, "expression")
        sql = "FOREIGN KEY (%s) REFERENCES %s (%s)" % (
            self._cols(_l(k, "columns")), self._ref_relation(k),
            self._cols(_l(k, "referenced_columns")))
        if self.capabilities.fk_actions and mode == "native":
            for label, attr in (("DELETE", "on_delete"), ("UPDATE", "on_update")):
                action = _g(k, attr)
                if action != "no_action":
                    sql += " ON %s %s" % (label, action.upper().replace("_", " "))
        return sql

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        rel = self.relation(n)
        items = [self.column_definition(c) for c in _l(n, "columns")]
        after = []
        for kind, k in self._table_constraints(n, foreign_keys):
            name = _g(k, "name")
            mode = modes.get(name)
            if mode is None or mode == "test":
                continue
            if self.capabilities.inline[kind]:
                items.append("CONSTRAINT %s %s%s" % (
                    self.quote_identifier(name), self.constraint_body(kind, k, mode),
                    self.mode_suffix(kind, mode)))
            else:
                after += self.add_constraint(n, kind, k, mode)
        stmts = ["CREATE TABLE %s (\n%s\n)%s" % (
            rel, ",\n".join("  " + i for i in items), self.table_options(n))]
        stmts += after
        stmts += self.comment_table(n)
        for c in _l(n, "columns"):
            stmts += self.comment_column(n, c)
        if indexes:
            for i in _l(n, "indexes"):
                stmts += self.create_index(n, i)
        return stmts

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
            self.relation(n), self.quote_identifier(_g(c, "name")),
            self.render_type(_g(c, "type")))]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _g(c, "nullable") else "SET NOT NULL"
        return ["ALTER TABLE %s ALTER COLUMN %s %s" % (
            self.relation(n), self.quote_identifier(_g(c, "name")), action)]

    def alter_column_default(self, n, c):
        default = _g(c, "default")
        action = ("DROP DEFAULT" if default is None
                  else "SET DEFAULT %s" % self.render_default(default))
        return ["ALTER TABLE %s ALTER COLUMN %s %s" % (
            self.relation(n), self.quote_identifier(_g(c, "name")), action)]

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        if not self.capabilities.alter_add[kind]:
            raise UnsupportedOperation("adding a %s to an existing table is not supported on %s"
                                       % (kind, self.name))
        sql = "ALTER TABLE %s ADD CONSTRAINT %s %s%s" % (
            self.relation(n), self.quote_identifier(_g(k, "name")),
            self.constraint_body(kind, k, m), self.mode_suffix(kind, m))
        if not_valid:
            sql += " NOT VALID"
        return [sql]

    def validate_constraint(self, n, kind, name):
        return ["ALTER TABLE %s VALIDATE CONSTRAINT %s" % (
            self.relation(n), self.quote_identifier(name))]

    def drop_constraint(self, n, kind, name):
        if not self.capabilities.drop_constraint:
            raise UnsupportedOperation("drop_constraint is not supported on %s" % self.name)
        return ["ALTER TABLE %s DROP CONSTRAINT %s" % (
            self.relation(n), self.quote_identifier(name))]

    def add_constraint_warning(self, n, kind, k, m):
        return None

    def create_index(self, n, i):
        if not self.capabilities.indexes:
            return []
        unique = "UNIQUE " if _g(i, "unique") else ""
        return ["CREATE %sINDEX %s ON %s (%s)" % (
            unique, self.quote_identifier(_g(i, "name")), self.relation(n),
            self._cols(_l(i, "columns")))]

    def drop_index(self, n, name):
        if not self.capabilities.indexes:
            return []
        return ["DROP INDEX %s.%s" % (
            self.quote_identifier(_g(n, "schema")), self.quote_identifier(name))]

    def comment_table(self, n):
        description = _g(n, "description")
        if not self.capabilities.comments or not description:
            return []
        return ["COMMENT ON TABLE %s IS %s" % (self.relation(n), self.string_literal(description))]

    def comment_column(self, n, c):
        description = _g(c, "description")
        if not self.capabilities.comments or not description:
            return []
        return ["COMMENT ON COLUMN %s.%s IS %s" % (
            self.relation(n), self.quote_identifier(_g(c, "name")),
            self.string_literal(description))]

    def _privilege(self, g):
        p = _g(g, "privilege")
        return "ALL PRIVILEGES" if p == "all" else p.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        return ["GRANT %s ON TABLE %s TO %s" % (
            self._privilege(g), self.relation(n), self.quote_identifier(r))
            for r in _l(g, "to")]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        return ["REVOKE %s ON TABLE %s FROM %s" % (
            self._privilege(g), self.relation(n), self.quote_identifier(r))
            for r in _l(g, "to")]

    def rebuild_table(self, old, new, modes):
        name = _g(new, "name")
        avc = self.accepted_value_checks(new)
        tmp = _replace(
            new,
            name="%s__dmt_new" % name,
            checks=_l(new, "checks") + avc,
            columns=[_replace(c, accepted_values=None) for c in _l(new, "columns")])
        old_names = {_g(c, "name") for c in _l(old, "columns")}
        shared = self._cols([_g(c, "name") for c in _l(new, "columns")
                             if _g(c, "name") in old_names])
        stmts = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        stmts.append("INSERT INTO %s (%s) SELECT %s FROM %s" % (
            self.relation(tmp), shared, shared, self.relation(old)))
        stmts += self.drop_table(old)
        stmts.append("ALTER TABLE %s RENAME TO %s" % (
            self.relation(tmp), self.quote_identifier(name)))
        for i in _l(new, "indexes"):
            stmts += self.create_index(new, i)
        return stmts

    # -- introspection -------------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        info = "information_schema"
        if database is not None:
            info = self.quote_identifier(database) + "." + info
        in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
        return {
            "tables": (
                "SELECT t.table_schema AS table_schema, t.table_name AS table_name, "
                "CAST(NULL AS VARCHAR) AS comment FROM %s.tables t "
                "WHERE t.table_type = 'BASE TABLE' AND LOWER(t.table_schema) IN (%s)"
                % (info, in_list)),
            "columns": (
                "SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
                "c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
                "CASE WHEN c.data_type LIKE '%%(%%' THEN c.data_type "
                "WHEN c.character_maximum_length IS NOT NULL THEN c.data_type || '(' || "
                "CAST(c.character_maximum_length AS VARCHAR) || ')' "
                "WHEN UPPER(c.data_type) IN ('DECIMAL', 'NUMERIC') THEN c.data_type || '(' || "
                "CAST(c.numeric_precision AS VARCHAR) || ',' || CAST(c.numeric_scale AS VARCHAR) || ')' "
                "ELSE c.data_type END AS data_type, "
                "c.is_nullable AS is_nullable, c.column_default AS column_default, "
                "CAST(NULL AS VARCHAR) AS comment, c.is_identity AS is_identity "
                "FROM %s.columns c WHERE LOWER(c.table_schema) IN (%s)"
                % (info, in_list)),
            "key_constraints": (
                "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                "tc.constraint_name AS constraint_name, tc.constraint_type AS constraint_type, "
                "kcu.column_name AS column_name, kcu.ordinal_position AS ordinal_position "
                "FROM %s.table_constraints tc JOIN %s.key_column_usage kcu "
                "ON kcu.constraint_schema = tc.constraint_schema "
                "AND kcu.constraint_name = tc.constraint_name "
                "AND kcu.table_name = tc.table_name "
                "WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') "
                "AND LOWER(tc.table_schema) IN (%s)"
                % (info, info, in_list)),
            "foreign_keys": (
                "SELECT kcu.table_schema AS table_schema, kcu.table_name AS table_name, "
                "rc.constraint_name AS constraint_name, kcu.column_name AS column_name, "
                "kcu.ordinal_position AS ordinal_position, rcu.table_schema AS ref_schema, "
                "rcu.table_name AS ref_table, rcu.column_name AS ref_column, "
                "rc.delete_rule AS on_delete, rc.update_rule AS on_update "
                "FROM %s.referential_constraints rc JOIN %s.key_column_usage kcu "
                "ON kcu.constraint_schema = rc.constraint_schema "
                "AND kcu.constraint_name = rc.constraint_name "
                "JOIN %s.key_column_usage rcu "
                "ON rcu.constraint_schema = rc.unique_constraint_schema "
                "AND rcu.constraint_name = rc.unique_constraint_name "
                "AND rcu.ordinal_position = kcu.position_in_unique_constraint "
                "WHERE LOWER(kcu.table_schema) IN (%s)"
                % (info, info, info, in_list)),
            "checks": (
                "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                "tc.constraint_name AS constraint_name, cc.check_clause AS check_clause "
                "FROM %s.table_constraints tc JOIN %s.check_constraints cc "
                "ON cc.constraint_schema = tc.constraint_schema "
                "AND cc.constraint_name = tc.constraint_name "
                "WHERE tc.constraint_type = 'CHECK' AND LOWER(tc.table_schema) IN (%s)"
                % (info, info, in_list)),
            "indexes": (
                "SELECT CAST(NULL AS VARCHAR) AS table_schema, "
                "CAST(NULL AS VARCHAR) AS table_name, CAST(NULL AS VARCHAR) AS index_name, "
                "CAST(NULL AS BOOLEAN) AS is_unique, CAST(NULL AS VARCHAR) AS column_name, "
                "CAST(NULL AS INTEGER) AS ordinal_position WHERE 1 = 0"),
        }

    def build_catalog(self, rows):
        mt = _mt()

        def tkey(r):
            return (r["table_schema"].lower(), r["table_name"].lower())

        def groups(query, name_col):
            out = {}
            for r in rows.get(query, []):
                out.setdefault(tkey(r) + (r[name_col],), []).append(r)
            return out

        columns = {}
        for r in rows.get("columns", []):
            columns.setdefault(tkey(r), []).append(r)

        keys = groups("key_constraints", "constraint_name")
        fks = groups("foreign_keys", "constraint_name")
        checks = groups("checks", "constraint_name")
        indexes = groups("indexes", "index_name")

        nodes = {}
        for t in rows.get("tables", []):
            key = tkey(t)
            node = mt.Node(resource_type="table", name=t["table_name"],
                           schema=t["table_schema"], description=t.get("comment") or "")
            node.unique_id = "table.%s" % mt.relation_key(node)

            for r in _ordered(columns.get(key, [])):
                data_type = r["data_type"]
                physical = self.normalize_physical(data_type)
                try:
                    logical = self.logical_type(data_type)
                except ValueError:
                    logical = physical
                node.columns.append(mt.Column(
                    name=r["column_name"], type=logical, nullable=_yes(r["is_nullable"]),
                    default=self.normalize_default(r.get("column_default")),
                    identity=_yes(r.get("is_identity")),
                    description=r.get("comment") or "",
                    meta={"physical_type": physical}))

            for (s, tb, cname), grp in keys.items():
                if (s, tb) != key:
                    continue
                kc = mt.KeyConstraint(name=cname,
                                      columns=[r["column_name"] for r in _ordered(grp)])
                if grp[0]["constraint_type"] == "PRIMARY KEY":
                    node.primary_key = kc
                else:
                    node.unique_keys.append(kc)

            unvalidated_fks = []
            for (s, tb, cname), grp in fks.items():
                if (s, tb) != key:
                    continue
                ordered = _ordered(grp)
                first = ordered[0]
                ref = mt.Node(name=first["ref_table"], schema=first["ref_schema"])
                node.foreign_keys.append(mt.ForeignKey(
                    name=cname, columns=[r["column_name"] for r in ordered],
                    ref_unique_id="table.%s" % mt.relation_key(ref),
                    referenced_columns=[r["ref_column"] for r in ordered],
                    on_delete=_action(first.get("on_delete")),
                    on_update=_action(first.get("on_update"))))
                if not _validated(first.get("is_validated")):
                    unvalidated_fks.append(cname)

            unvalidated_checks = []
            for (s, tb, cname), grp in checks.items():
                if (s, tb) != key:
                    continue
                node.checks.append(mt.Check(name=cname, expression=grp[0]["check_clause"]))
                if not _validated(grp[0].get("is_validated")):
                    unvalidated_checks.append(cname)

            for (s, tb, iname), grp in indexes.items():
                if (s, tb) != key:
                    continue
                node.indexes.append(mt.Index(
                    name=iname, columns=[r["column_name"] for r in _ordered(grp)],
                    unique=_yes(grp[0]["is_unique"])))

            unvalidated = sorted(unvalidated_fks) + sorted(unvalidated_checks)
            if unvalidated:
                node.meta["unvalidated_constraints"] = unvalidated
            nodes[node.unique_id] = node

        return mt.Manifest(project_name=None, nodes=nodes)

    # -- queries -------------------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        q = self.quote_identifier
        if kind == "not_null":
            return "SELECT * FROM %s WHERE %s IS NULL" % (rel, q(_g(k, "name")))
        if kind == "check":
            return "SELECT * FROM %s WHERE NOT (%s)" % (rel, _g(k, "expression"))
        cols = [q(c) for c in _l(k, "columns")]
        col_list = ", ".join(cols)
        not_null = " AND ".join("%s IS NOT NULL" % c for c in cols)
        if kind == "foreign_key":
            refs = [q(c) for c in _l(k, "referenced_columns")]
            join = " AND ".join("p.%s = c.%s" % (rc, c) for rc, c in zip(refs, cols))
            return ("SELECT %s FROM %s c WHERE %s AND NOT EXISTS (SELECT 1 FROM %s p WHERE %s)"
                    % (col_list, rel, not_null, self._ref_relation(k), join))
        sql = ("SELECT %s, COUNT(*) AS dmt_count FROM %s WHERE %s GROUP BY %s HAVING COUNT(*) > 1"
               % (col_list, rel, not_null, col_list))
        if kind == "primary_key":
            any_null = " OR ".join("%s IS NULL" % c for c in cols)
            sql += " UNION ALL SELECT %s, 1 FROM %s WHERE %s" % (col_list, rel, any_null)
        return sql

    def count_query(self, sql):
        return "SELECT COUNT(*) AS dmt_count FROM (%s) dmt_c" % sql

    def limit_query(self, sql, n):
        return "SELECT * FROM (%s) dmt_s LIMIT %s" % (sql, n)
