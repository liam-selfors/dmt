"""Dialect core: capabilities, enforcement resolution and the ANSI base dialect."""

import dataclasses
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
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_dependency(slug, module_name):
    base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
        locations = [os.path.dirname(path)]
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=locations)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_MT = _load_dependency("manifest-types", "manifest_types")
_TS = _load_dependency("type-system", "type_system")


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _l(obj, key):
    return _g(obj, key) or []


def _replace(obj, **changes):
    if isinstance(obj, dict):
        return dict(obj, **changes)
    return dataclasses.replace(obj, **changes)


# ---------------------------------------------------------------------------
# Errors and data classes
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
    checks = []
    for c in _l(node, "columns"):
        values = _g(c, "accepted_values")
        if values is None:
            continue
        col = _g(c, "name")
        rendered = ", ".join(_render_value(v, literal) for v in values)
        checks.append(_MT.Check(
            name="ck_%s_%s_values" % (entity, col),
            expression="%s IN (%s)" % (q(col), rendered),
            enforcement="auto"))
    return checks


def resolve_enforcement(node, capabilities, *, strict=False):
    dialect = _g(capabilities, "dialect")
    caps_modes = _g(capabilities, "modes")
    defaults = _g(capabilities, "defaults")
    pk = _g(node, "primary_key")
    items = [("primary_key", pk)] if pk is not None else []
    items += [("unique", k) for k in _l(node, "unique_keys")]
    items += [("foreign_key", k) for k in _l(node, "foreign_keys")]
    items += [("check", k) for k in _l(node, "checks")]
    items += [("check", k) for k in accepted_value_checks(node)]
    result = ResolvedEnforcement()
    for kind, k in items:
        name = _g(k, "name")
        requested = _g(k, "enforcement", "auto")
        if requested == "auto":
            mode = defaults[kind]
        elif requested == "test" or requested in caps_modes[kind]:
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


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CAST_RE = re.compile(r"::[A-Za-z0-9_ ]+(\([^()]*\))?\Z")
_PORTABLE_DEFAULTS = {
    "current_timestamp": "CURRENT_TIMESTAMP",
    "current_date": "CURRENT_DATE",
    "true": "TRUE",
    "false": "FALSE",
}


def _encloses(s):
    if not (s.startswith("(") and s.endswith(")")):
        return False
    depth = 0
    last = len(s) - 1
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if depth == 0 and i < last:
            return False
    return True


def _yes(v):
    if isinstance(v, bool):
        return v
    return str(v).upper() == "YES"


def _validated(v):
    if v is None:
        return True
    return _yes(v)


def _action(v):
    if v is None:
        return "no_action"
    return str(v).lower().replace(" ", "_")


def _ordinal(r):
    return int(r["ordinal_position"])


class BaseDialect:
    name = "ansi"
    variant = None
    capabilities = Capabilities()
    quote_open = '"'
    quote_close = '"'
    physical_aliases: Dict[str, str] = {}
    RESERVED = frozenset(
        "SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY "
        "FOREIGN KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT "
        "UPDATE DELETE JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH "
        "VALUES INTO DESC ASC CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT "
        "GRANT UNIQUE".split())
    TYPE_NAMES = {
        "string": "VARCHAR",
        "char": "CHAR",
        "smallint": "SMALLINT",
        "integer": "INTEGER",
        "bigint": "BIGINT",
        "float32": "REAL",
        "float64": "DOUBLE PRECISION",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "time": "TIME",
        "timestamp": "TIMESTAMP",
        "timestamp_tz": "TIMESTAMP WITH TIME ZONE",
        "binary": "VARBINARY",
        "json": "JSON",
        "uuid": "UUID",
    }

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self._manifest = None

    # -- binding -----------------------------------------------------------

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _ref_relation(self, k):
        uid = _g(k, "ref_unique_id")
        nodes = {} if self._manifest is None else _g(self._manifest, "nodes")
        target = nodes.get(uid)
        if target is None:
            raise ValueError("foreign key target %s is not in the bound manifest" % uid)
        return self.relation(target)

    # -- hooks -------------------------------------------------------------

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT_RE.fullmatch(name)
                and name.upper() not in self.RESERVED):
            return name
        return (self.quote_open
                + name.replace(self.quote_close, self.quote_close * 2)
                + self.quote_close)

    def relation(self, node):
        database = _g(node, "database")
        parts = [database] if database else []
        parts += [_g(node, "schema"), _g(node, "name")]
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = _TS.parse_type(type_text)
        name = _g(t, "name")
        if name in ("geography", "array", "struct"):
            raise UnsupportedOperation(
                "type %s is not supported on %s" % (type_text, self.capabilities.dialect))
        if name == "decimal":
            return "DECIMAL(%s,%s)" % (_g(t, "precision"), _g(t, "scale"))
        base = self.TYPE_NAMES[name]
        length = _g(t, "length")
        if length is not None:
            return "%s(%s)" % (base, length)
        return base

    def normalize_physical(self, text):
        s = " ".join(text.upper().split())
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        for pattern, logical in self.physical_aliases.items():
            if re.search(pattern, p):
                return _TS.format_type(_TS.parse_type(logical))
        text = {"DOUBLE PRECISION": "float64",
                "TIMESTAMP WITH TIME ZONE": "timestamp_tz"}.get(p, p)
        return _TS.format_type(_TS.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        return _PORTABLE_DEFAULTS.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if _encloses(s):
            s = s[1:-1].strip()
        m = _CAST_RE.search(s)
        if m:
            s = s[:m.start()].strip()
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

    # -- renderers ---------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def create_schema(self, schema, database=None):
        parts = [database] if database is not None else []
        parts.append(schema)
        return ["CREATE SCHEMA IF NOT EXISTS "
                + ".".join(self.quote_identifier(p) for p in parts)]

    def column_definition(self, c):
        s = "%s %s" % (self.quote_identifier(_g(c, "name")),
                       self.render_type(_g(c, "type")))
        if _g(c, "identity"):
            s += " " + self.identity_clause(c)
        default = _g(c, "default")
        if default is not None:
            s += " DEFAULT %s" % (self.render_default(default),)
        if not _g(c, "nullable", True):
            s += " NOT NULL"
        return s

    def constraint_body(self, kind, k, mode="native"):
        cols = self._cols(_l(k, "columns"))
        if kind == "primary_key":
            return "PRIMARY KEY (%s)" % cols
        if kind == "unique":
            return "UNIQUE (%s)" % cols
        if kind == "check":
            return "CHECK (%s)" % _g(k, "expression")
        body = "FOREIGN KEY (%s) REFERENCES %s (%s)" % (
            cols, self._ref_relation(k), self._cols(_l(k, "referenced_columns")))
        if self.capabilities.fk_actions and mode == "native":
            for label, key in (("DELETE", "on_delete"), ("UPDATE", "on_update")):
                action = _g(k, key, "no_action")
                if action != "no_action":
                    body += " ON %s %s" % (label, action.upper().replace("_", " "))
        return body

    def _constraint_item(self, kind, k, mode):
        return "CONSTRAINT %s %s%s" % (
            self.quote_identifier(_g(k, "name")),
            self.constraint_body(kind, k, mode),
            self.mode_suffix(kind, mode))

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        caps = self.capabilities
        pk = _g(n, "primary_key")
        constraints = [("primary_key", pk)] if pk is not None else []
        constraints += [("unique", k) for k in _l(n, "unique_keys")]
        constraints += [("check", k) for k in _l(n, "checks")]
        constraints += [("check", k) for k in self.accepted_value_checks(n)]
        if foreign_keys:
            constraints += [("foreign_key", k) for k in _l(n, "foreign_keys")]
        items = [self.column_definition(c) for c in _l(n, "columns")]
        later = []
        for kind, k in constraints:
            mode = modes.get(_g(k, "name"))
            if mode not in ("native", "informational"):
                continue
            if caps.inline[kind]:
                items.append(self._constraint_item(kind, k, mode))
            else:
                later.extend(self.add_constraint(n, kind, k, mode))
        stmts = ["CREATE TABLE %s (\n%s\n)%s" % (
            self.relation(n),
            ",\n".join("  " + i for i in items),
            self.table_options(n))]
        stmts.extend(later)
        stmts.extend(self.comment_table(n))
        for c in _l(n, "columns"):
            stmts.extend(self.comment_column(n, c))
        if indexes:
            for i in _l(n, "indexes"):
                stmts.extend(self.create_index(n, i))
        return stmts

    def drop_table(self, n):
        return ["DROP TABLE %s" % self.relation(n)]

    def rename_table(self, n, new_name):
        if not self.capabilities.rename_table:
            raise UnsupportedOperation(
                "rename_table is not supported on %s" % self.capabilities.dialect)
        return ["ALTER TABLE %s RENAME TO %s" % (
            self.relation(n), self.quote_identifier(new_name))]

    def add_column(self, n, c):
        return ["ALTER TABLE %s ADD COLUMN %s" % (
            self.relation(n), self.column_definition(c))]

    def drop_column(self, n, name):
        return ["ALTER TABLE %s DROP COLUMN %s" % (
            self.relation(n), self.quote_identifier(name))]

    def rename_column(self, n, old, new):
        if not self.capabilities.rename_column:
            raise UnsupportedOperation(
                "rename_column is not supported on %s" % self.capabilities.dialect)
        return ["ALTER TABLE %s RENAME COLUMN %s TO %s" % (
            self.relation(n), self.quote_identifier(old), self.quote_identifier(new))]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
            raise UnsupportedOperation(
                "alter_column_type is not supported on %s" % self.capabilities.dialect)
        return ["ALTER TABLE %s ALTER COLUMN %s SET DATA TYPE %s" % (
            self.relation(n), self.quote_identifier(_g(c, "name")),
            self.render_type(_g(c, "type")))]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _g(c, "nullable", True) else "SET NOT NULL"
        return ["ALTER TABLE %s ALTER COLUMN %s %s" % (
            self.relation(n), self.quote_identifier(_g(c, "name")), action)]

    def alter_column_default(self, n, c):
        default = _g(c, "default")
        if default is None:
            action = "DROP DEFAULT"
        else:
            action = "SET DEFAULT %s" % (self.render_default(default),)
        return ["ALTER TABLE %s ALTER COLUMN %s %s" % (
            self.relation(n), self.quote_identifier(_g(c, "name")), action)]

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        if not self.capabilities.alter_add[kind]:
            raise UnsupportedOperation(
                "adding a %s constraint is not supported on %s"
                % (kind, self.capabilities.dialect))
        sql = "ALTER TABLE %s ADD %s" % (
            self.relation(n), self._constraint_item(kind, k, m))
        if not_valid:
            sql += " NOT VALID"
        return [sql]

    def validate_constraint(self, n, kind, name):
        return ["ALTER TABLE %s VALIDATE CONSTRAINT %s" % (
            self.relation(n), self.quote_identifier(name))]

    def drop_constraint(self, n, kind, name):
        if not self.capabilities.drop_constraint:
            raise UnsupportedOperation(
                "drop_constraint is not supported on %s" % self.capabilities.dialect)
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
        return ["COMMENT ON TABLE %s IS %s" % (
            self.relation(n), self.string_literal(description))]

    def comment_column(self, n, c):
        description = _g(c, "description")
        if not self.capabilities.comments or not description:
            return []
        return ["COMMENT ON COLUMN %s.%s IS %s" % (
            self.relation(n), self.quote_identifier(_g(c, "name")),
            self.string_literal(description))]

    def _privilege(self, g):
        p = _g(g, "privilege")
        return "ALL PRIVILEGES" if p.lower() == "all" else p.upper()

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
        columns = [_replace(c, accepted_values=None) for c in _l(new, "columns")]
        checks = list(_l(new, "checks")) + list(self.accepted_value_checks(new))
        tmp = _replace(new, name=name + "__dmt_new", columns=columns, checks=checks)
        stmts = list(self.create_table(tmp, modes, foreign_keys=False, indexes=False))
        old_names = {_g(c, "name") for c in _l(old, "columns")}
        shared = [_g(c, "name") for c in _l(new, "columns") if _g(c, "name") in old_names]
        cols = self._cols(shared)
        stmts.append("INSERT INTO %s (%s) SELECT %s FROM %s" % (
            self.relation(tmp), cols, cols, self.relation(old)))
        stmts.extend(self.drop_table(old))
        stmts.append("ALTER TABLE %s RENAME TO %s" % (
            self.relation(tmp), self.quote_identifier(name)))
        for i in _l(new, "indexes"):
            stmts.extend(self.create_index(new, i))
        return stmts

    # -- introspection -----------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        lit = self.string_literal
        info = "information_schema"
        if database is not None:
            info = "%s.information_schema" % self.quote_identifier(database)
        in_list = ", ".join(lit(s.upper()) for s in schemas)

        def where(alias):
            return "UPPER(%s.table_schema) IN (%s)" % (alias, in_list)

        tables = (
            "SELECT t.table_schema, t.table_name, CAST(NULL AS VARCHAR(4000)) AS comment "
            "FROM %s.tables t WHERE t.table_type = %s AND %s"
            % (info, lit("BASE TABLE"), where("t")))
        columns = (
            "SELECT c.table_schema, c.table_name, c.column_name, c.ordinal_position, "
            "CASE WHEN c.character_maximum_length IS NOT NULL "
            "THEN c.data_type || '(' || CAST(c.character_maximum_length AS VARCHAR(20)) || ')' "
            "WHEN UPPER(c.data_type) IN (%s, %s) AND c.numeric_precision IS NOT NULL "
            "THEN c.data_type || '(' || CAST(c.numeric_precision AS VARCHAR(20)) || ',' "
            "|| CAST(c.numeric_scale AS VARCHAR(20)) || ')' "
            "ELSE c.data_type END AS data_type, "
            "c.is_nullable, c.column_default, CAST(NULL AS VARCHAR(4000)) AS comment, "
            "c.is_identity FROM %s.columns c WHERE %s"
            % (lit("DECIMAL"), lit("NUMERIC"), info, where("c")))
        key_constraints = (
            "SELECT tc.table_schema, tc.table_name, tc.constraint_name, tc.constraint_type, "
            "kcu.column_name, kcu.ordinal_position "
            "FROM %s.table_constraints tc JOIN %s.key_column_usage kcu "
            "ON kcu.constraint_schema = tc.constraint_schema "
            "AND kcu.constraint_name = tc.constraint_name "
            "AND kcu.table_schema = tc.table_schema AND kcu.table_name = tc.table_name "
            "WHERE tc.constraint_type IN (%s, %s) AND %s"
            % (info, info, lit("PRIMARY KEY"), lit("UNIQUE"), where("tc")))
        foreign_keys = (
            "SELECT kcu.table_schema, kcu.table_name, kcu.constraint_name, kcu.column_name, "
            "kcu.ordinal_position, pk.table_schema AS ref_schema, pk.table_name AS ref_table, "
            "pk.column_name AS ref_column, rc.delete_rule AS on_delete, "
            "rc.update_rule AS on_update "
            "FROM %s.referential_constraints rc JOIN %s.key_column_usage kcu "
            "ON kcu.constraint_schema = rc.constraint_schema "
            "AND kcu.constraint_name = rc.constraint_name "
            "JOIN %s.key_column_usage pk "
            "ON pk.constraint_schema = rc.unique_constraint_schema "
            "AND pk.constraint_name = rc.unique_constraint_name "
            "AND pk.ordinal_position = kcu.position_in_unique_constraint "
            "WHERE %s" % (info, info, info, where("kcu")))
        checks = (
            "SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
            "FROM %s.table_constraints tc JOIN %s.check_constraints cc "
            "ON cc.constraint_schema = tc.constraint_schema "
            "AND cc.constraint_name = tc.constraint_name "
            "WHERE tc.constraint_type = %s AND %s"
            % (info, info, lit("CHECK"), where("tc")))
        indexes = (
            "SELECT CAST(NULL AS VARCHAR(128)) AS table_schema, "
            "CAST(NULL AS VARCHAR(128)) AS table_name, "
            "CAST(NULL AS VARCHAR(128)) AS index_name, "
            "CAST(NULL AS BOOLEAN) AS is_unique, "
            "CAST(NULL AS VARCHAR(128)) AS column_name, "
            "CAST(NULL AS INTEGER) AS ordinal_position "
            "FROM %s.tables t WHERE 1 = 0" % info)
        return {
            "tables": tables,
            "columns": columns,
            "key_constraints": key_constraints,
            "foreign_keys": foreign_keys,
            "checks": checks,
            "indexes": indexes,
        }

    def build_catalog(self, rows):
        nodes = {}
        by_table = {}

        def table_key(r):
            return (str(r["table_schema"]).lower(), str(r["table_name"]).lower())

        for r in rows.get("tables", []):
            comment = r.get("comment")
            node = _MT.Node(resource_type="table", name=r["table_name"],
                            schema=r["table_schema"], description=comment or "")
            node.unique_id = "table." + _MT.relation_key(node)
            nodes[node.unique_id] = node
            by_table[table_key(r)] = node

        def grouped(name, name_key, id_key):
            groups = {}
            for r in rows.get(name, []):
                node = by_table.get(table_key(r))
                if node is None:
                    continue
                gk = (table_key(r), r[name_key], r.get(id_key))
                groups.setdefault(gk, (node, []))[1].append(r)
            return [(node, sorted(rs, key=_ordinal)) for node, rs in groups.values()]

        column_rows = {}
        for r in rows.get("columns", []):
            node = by_table.get(table_key(r))
            if node is None:
                continue
            column_rows.setdefault(node.unique_id, (node, []))[1].append(r)
        for node, rs in column_rows.values():
            for r in sorted(rs, key=_ordinal):
                data_type = r["data_type"]
                physical = self.normalize_physical(data_type)
                try:
                    logical = self.logical_type(data_type)
                except ValueError:
                    logical = physical
                node.columns.append(_MT.Column(
                    name=r["column_name"], type=logical,
                    nullable=_yes(r.get("is_nullable")),
                    default=self.normalize_default(r.get("column_default")),
                    identity=_yes(r.get("is_identity")),
                    description=r.get("comment") or "",
                    meta={"physical_type": physical}))

        for node, rs in grouped("key_constraints", "constraint_name", "constraint_id"):
            key = _MT.KeyConstraint(name=rs[0]["constraint_name"],
                                    columns=[r["column_name"] for r in rs])
            if str(rs[0]["constraint_type"]).upper() == "PRIMARY KEY":
                node.primary_key = key
            else:
                node.unique_keys.append(key)

        unvalidated_fks = {}
        unvalidated_checks = {}
        for node, rs in grouped("foreign_keys", "constraint_name", "constraint_id"):
            first = rs[0]
            ref = _MT.Node(schema=first["ref_schema"], name=first["ref_table"])
            node.foreign_keys.append(_MT.ForeignKey(
                name=first["constraint_name"],
                columns=[r["column_name"] for r in rs],
                ref_unique_id="table." + _MT.relation_key(ref),
                referenced_columns=[r["ref_column"] for r in rs],
                on_delete=_action(first.get("on_delete")),
                on_update=_action(first.get("on_update"))))
            if not all(_validated(r.get("is_validated")) for r in rs):
                unvalidated_fks.setdefault(node.unique_id, []).append(first["constraint_name"])

        for r in rows.get("checks", []):
            node = by_table.get(table_key(r))
            if node is None:
                continue
            node.checks.append(_MT.Check(name=r["constraint_name"],
                                         expression=r["check_clause"]))
            if not _validated(r.get("is_validated")):
                unvalidated_checks.setdefault(node.unique_id, []).append(r["constraint_name"])

        for node, rs in grouped("indexes", "index_name", None):
            node.indexes.append(_MT.Index(name=rs[0]["index_name"],
                                          columns=[r["column_name"] for r in rs],
                                          unique=_yes(rs[0].get("is_unique"))))

        for uid in set(unvalidated_fks) | set(unvalidated_checks):
            nodes[uid].meta["unvalidated_constraints"] = (
                sorted(unvalidated_fks.get(uid, []))
                + sorted(unvalidated_checks.get(uid, [])))

        return _MT.Manifest(project_name=None, nodes=nodes)

    # -- tests -------------------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        q = self.quote_identifier
        if kind in ("primary_key", "unique"):
            names = [q(c) for c in _l(k, "columns")]
            cols = ", ".join(names)
            sql = ("SELECT %s, COUNT(*) AS dmt_count FROM %s WHERE %s GROUP BY %s "
                   "HAVING COUNT(*) > 1" % (
                       cols, rel, " AND ".join("%s IS NOT NULL" % c for c in names), cols))
            if kind == "primary_key":
                sql += " UNION ALL SELECT %s, 1 FROM %s WHERE %s" % (
                    cols, rel, " OR ".join("%s IS NULL" % c for c in names))
            return sql
        if kind == "foreign_key":
            child = [q(c) for c in _l(k, "columns")]
            parent = [q(c) for c in _l(k, "referenced_columns")]
            return ("SELECT %s FROM %s c WHERE %s AND NOT EXISTS "
                    "(SELECT 1 FROM %s p WHERE %s)" % (
                        ", ".join(child), rel,
                        " AND ".join("%s IS NOT NULL" % c for c in child),
                        self._ref_relation(k),
                        " AND ".join("p.%s = c.%s" % (p, c) for p, c in zip(parent, child))))
        if kind == "check":
            return "SELECT * FROM %s WHERE NOT (%s)" % (rel, _g(k, "expression"))
        return "SELECT * FROM %s WHERE %s IS NULL" % (rel, q(_g(k, "name")))

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal,
                                     quote=self.quote_identifier)

    def count_query(self, sql):
        return "SELECT COUNT(*) AS dmt_count FROM (%s) dmt_c" % sql

    def limit_query(self, sql, n):
        return "SELECT * FROM (%s) dmt_s LIMIT %s" % (sql, n)
