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


def _load(module_name, slug):
    base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    is_pkg = not os.path.isfile(flat)
    path = os.path.join(base, module_name, "__init__.py") if is_pkg else flat
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_mt = _load("manifest_types", "manifest-types")
_ts = _load("type_system", "type-system")


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _list(obj, name):
    return _get(obj, name) or []


def _replace(obj, **values):
    if isinstance(obj, dict):
        out = dict(obj)
        out.update(values)
        return out
    out = copy.copy(obj)
    for key, value in values.items():
        setattr(out, key, value)
    return out


# ---------------------------------------------------------------------------
# Errors and data
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


_KINDS = ("primary_key", "unique", "foreign_key", "check")


def _per_kind(value):
    return lambda: {k: copy.copy(value) for k in _KINDS}


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: dict = field(default_factory=_per_kind(["native"]))
    defaults: dict = field(default_factory=_per_kind("native"))
    inline: dict = field(default_factory=_per_kind(True))
    alter_add: dict = field(default_factory=_per_kind(True))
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


# ---------------------------------------------------------------------------
# Module functions
# ---------------------------------------------------------------------------

def sql_string(value):
    return "'" + value.replace("'", "''") + "'"


def _render_value(value, literal):
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return literal(value)
    if isinstance(value, float):
        return repr(value)
    return str(value)


def accepted_value_checks(node, *, literal=sql_string, quote=None):
    entity = _get(node, "name")
    checks = []
    for column in _list(node, "columns"):
        values = _get(column, "accepted_values")
        if values is None:
            continue
        name = _get(column, "name")
        quoted = quote(name) if quote else name
        rendered = ", ".join(_render_value(v, literal) for v in values)
        checks.append(_mt.Check(
            name=f"ck_{entity}_{name}_values",
            expression=f"{quoted} IN ({rendered})",
            enforcement="auto"))
    return checks


def _node_constraints(node):
    out = []
    pk = _get(node, "primary_key")
    if pk is not None:
        out.append(("primary_key", pk))
    out.extend(("unique", k) for k in _list(node, "unique_keys"))
    out.extend(("foreign_key", k) for k in _list(node, "foreign_keys"))
    out.extend(("check", k) for k in _list(node, "checks"))
    out.extend(("check", k) for k in accepted_value_checks(node))
    return out


def resolve_enforcement(node, capabilities, *, strict=False):
    result = ResolvedEnforcement()
    dialect = capabilities.dialect
    for kind, k in _node_constraints(node):
        name = _get(k, "name")
        requested = _get(k, "enforcement", "auto")
        if requested == "auto":
            mode = capabilities.defaults[kind]
        elif requested in ("native", "informational"):
            if requested in capabilities.modes.get(kind, []):
                mode = requested
            else:
                result.errors.append(
                    f"{name}: {requested} enforcement of {kind} is not supported on {dialect}")
                mode = "test"
        else:
            mode = "test"
        if strict and mode == "test":
            result.errors.append(
                f"{name}: {kind} can only be enforced by dmt test on {dialect} (strict_constraints)")
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CAST_RE = re.compile(r"::[A-Za-z0-9_ ]+(?:\([^()]*\))?$")
_PORTABLE_DEFAULTS = ("current_timestamp", "current_date", "true", "false")


def _strip_outer_parens(text):
    if not (text.startswith("(") and text.endswith(")")):
        return text
    depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[1:-1].strip() if i == len(text) - 1 else text
    return text


def _yes(value):
    if isinstance(value, str):
        return value.strip().upper() == "YES"
    return bool(value)


def _validated(value):
    return value is None or _yes(value)


def _ordinal(row):
    return int(_get(row, "ordinal_position"))


def _action(value):
    return "no_action" if value is None else str(value).lower().replace(" ", "_")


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
        "float32": "REAL", "float64": "DOUBLE PRECISION", "boolean": "BOOLEAN",
        "date": "DATE", "time": "TIME", "timestamp": "TIMESTAMP",
        "timestamp_tz": "TIMESTAMP WITH TIME ZONE", "binary": "VARBINARY",
        "json": "JSON", "uuid": "UUID",
    }
    BUILTIN_LOGICAL = {
        "DOUBLE PRECISION": "float64",
        "TIMESTAMP WITH TIME ZONE": "timestamp_tz",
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
            raise ValueError(f"cannot resolve foreign key target {uid}: no manifest bound")
        nodes = _get(self._manifest, "nodes") or {}
        if uid not in nodes:
            raise ValueError(f"foreign key target {uid} is not in the bound manifest")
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
        database = _get(node, "database")
        parts = ([database] if database else []) + [_get(node, "schema"), _get(node, "name")]
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = _ts.parse_type(type_text)
        name = _get(t, "name")
        if name not in self.TYPE_NAMES:
            raise UnsupportedOperation(f"type {type_text} is not supported on {self.name}")
        base = self.TYPE_NAMES[name]
        if name == "decimal":
            return f"{base}({_get(t, 'precision')},{_get(t, 'scale')})"
        length = _get(t, "length")
        return base if length is None else f"{base}({length})"

    def normalize_physical(self, text):
        collapsed = " ".join(text.upper().split())
        return re.sub(r"\s*([(),])\s*", r"\1", collapsed)

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        text = None
        for pattern, logical in self.physical_aliases.items():
            m = re.search(pattern, p)
            if m:
                text = m.expand(logical)
                break
        if text is None:
            text = self.BUILTIN_LOGICAL.get(p, p.lower())
        return _ts.format_type(_ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        return {
            "current_timestamp": "CURRENT_TIMESTAMP",
            "current_date": "CURRENT_DATE",
            "true": "TRUE",
            "false": "FALSE",
        }.get(str(text).lower(), str(text))

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        s = _strip_outer_parens(s)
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
        return [f"unknown physical option {k}" for k in options]

    # -- helpers -----------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(n) for n in names)

    def _default_text(self, column):
        default = _get(column, "default")
        if _get(column, "default_sql", False):
            return f"{default}"
        return self.render_default(default)

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal, quote=self.quote_identifier)

    def _table_constraints(self, n):
        out = []
        pk = _get(n, "primary_key")
        if pk is not None:
            out.append(("primary_key", pk))
        out.extend(("unique", k) for k in _list(n, "unique_keys"))
        out.extend(("check", k) for k in _list(n, "checks"))
        out.extend(("check", k) for k in self.accepted_value_checks(n))
        out.extend(("foreign_key", k) for k in _list(n, "foreign_keys"))
        return out

    # -- renderers ---------------------------------------------------------

    def create_schema(self, schema, database=None):
        prefix = f"{self.quote_identifier(database)}." if database is not None else ""
        return [f"CREATE SCHEMA IF NOT EXISTS {prefix}{self.quote_identifier(schema)}"]

    def column_definition(self, c):
        parts = [self.quote_identifier(_get(c, "name")), self.render_type(_get(c, "type"))]
        if _get(c, "identity", False):
            parts.append(self.identity_clause(c))
        if _get(c, "default") is not None:
            parts.append(f"DEFAULT {self._default_text(c)}")
        if not _get(c, "nullable", True):
            parts.append("NOT NULL")
        return " ".join(parts)

    def constraint_body(self, kind, k, mode="native"):
        cols = self._cols(_list(k, "columns"))
        if kind == "primary_key":
            return f"PRIMARY KEY ({cols})"
        if kind == "unique":
            return f"UNIQUE ({cols})"
        if kind == "check":
            return f"CHECK ({_get(k, 'expression')})"
        body = (f"FOREIGN KEY ({cols}) REFERENCES {self._ref_relation(k)} "
                f"({self._cols(_list(k, 'referenced_columns'))})")
        if self.capabilities.fk_actions and mode == "native":
            for clause, attr in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                action = _get(k, attr, "no_action")
                if action != "no_action":
                    body += f" {clause} {action.upper().replace('_', ' ')}"
        return body

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        items = [self.column_definition(c) for c in _list(n, "columns")]
        deferred = []
        for kind, k in self._table_constraints(n):
            if kind == "foreign_key" and not foreign_keys:
                continue
            mode = modes.get(_get(k, "name"))
            if mode not in ("native", "informational"):
                continue
            if self.capabilities.inline[kind]:
                items.append(
                    f"CONSTRAINT {self.quote_identifier(_get(k, 'name'))} "
                    f"{self.constraint_body(kind, k, mode)}{self.mode_suffix(kind, mode)}")
            else:
                deferred.extend(self.add_constraint(n, kind, k, mode))
        stmts = [f"CREATE TABLE {self.relation(n)} (\n"
                 + ",\n".join("  " + item for item in items)
                 + "\n)" + self.table_options(n)]
        stmts.extend(deferred)
        stmts.extend(self.comment_table(n))
        for c in _list(n, "columns"):
            stmts.extend(self.comment_column(n, c))
        if indexes:
            for i in _list(n, "indexes"):
                stmts.extend(self.create_index(n, i))
        return stmts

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
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} SET DATA TYPE "
                f"{self.render_type(_get(c, 'type'))}"]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _get(c, "nullable", True) else "SET NOT NULL"
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} {action}"]

    def alter_column_default(self, n, c):
        if _get(c, "default") is None:
            action = "DROP DEFAULT"
        else:
            action = f"SET DEFAULT {self._default_text(c)}"
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} {action}"]

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        if not self.capabilities.alter_add[kind]:
            raise UnsupportedOperation(
                f"adding a {kind} to an existing table is not supported on {self.name}")
        stmt = (f"ALTER TABLE {self.relation(n)} ADD CONSTRAINT "
                f"{self.quote_identifier(_get(k, 'name'))} "
                f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}")
        if not_valid:
            stmt += " NOT VALID"
        return [stmt]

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
        unique = "UNIQUE " if _get(i, "unique", False) else ""
        return [f"CREATE {unique}INDEX {self.quote_identifier(_get(i, 'name'))} "
                f"ON {self.relation(n)} ({self._cols(_list(i, 'columns'))})"]

    def drop_index(self, n, name):
        if not self.capabilities.indexes:
            return []
        return [f"DROP INDEX {self.quote_identifier(_get(n, 'schema'))}."
                f"{self.quote_identifier(name)}"]

    def comment_table(self, n):
        description = _get(n, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(description)}"]

    def comment_column(self, n, c):
        description = _get(c, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON COLUMN {self.relation(n)}."
                f"{self.quote_identifier(_get(c, 'name'))} IS {self.string_literal(description)}"]

    def _privilege(self, g):
        privilege = _get(g, "privilege")
        return "ALL PRIVILEGES" if privilege.lower() == "all" else privilege.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        return [f"GRANT {self._privilege(g)} ON TABLE {self.relation(n)} "
                f"TO {self.quote_identifier(role)}" for role in _list(g, "to")]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        return [f"REVOKE {self._privilege(g)} ON TABLE {self.relation(n)} "
                f"FROM {self.quote_identifier(role)}" for role in _list(g, "to")]

    def rebuild_table(self, old, new, modes):
        name = _get(new, "name")
        tmp = _replace(
            new,
            name=f"{name}__dmt_new",
            columns=[_replace(c, accepted_values=None) for c in _list(new, "columns")],
            checks=list(_list(new, "checks")) + self.accepted_value_checks(new))
        tmp_rel = self.relation(tmp)
        old_names = {_get(c, "name") for c in _list(old, "columns")}
        shared = self._cols([_get(c, "name") for c in _list(new, "columns")
                             if _get(c, "name") in old_names])
        stmts = list(self.create_table(tmp, modes, foreign_keys=False, indexes=False))
        stmts.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} FROM {self.relation(old)}")
        stmts.extend(self.drop_table(old))
        stmts.append(f"ALTER TABLE {tmp_rel} RENAME TO {self.quote_identifier(name)}")
        for i in _list(new, "indexes"):
            stmts.extend(self.create_index(new, i))
        return stmts

    # -- introspection -----------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        isc = ("information_schema" if database is None
               else f"{self.quote_identifier(database)}.information_schema")
        in_list = ", ".join(self.string_literal(str(s).upper()) for s in schemas)
        lit = self.string_literal
        base_table = lit("BASE TABLE")
        return {
            "tables": (
                f"SELECT t.table_schema AS table_schema, t.table_name AS table_name, "
                f"CAST(NULL AS VARCHAR) AS comment FROM {isc}.tables t "
                f"WHERE t.table_type = {base_table} AND UPPER(t.table_schema) IN ({in_list})"),
            "columns": (
                f"SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
                f"c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
                f"CASE WHEN c.character_maximum_length IS NOT NULL THEN c.data_type || {lit('(')} "
                f"|| CAST(c.character_maximum_length AS VARCHAR) || {lit(')')} "
                f"WHEN UPPER(c.data_type) IN ({lit('DECIMAL')}, {lit('NUMERIC')}) "
                f"AND c.numeric_precision IS NOT NULL THEN c.data_type || {lit('(')} "
                f"|| CAST(c.numeric_precision AS VARCHAR) || {lit(',')} "
                f"|| CAST(c.numeric_scale AS VARCHAR) || {lit(')')} "
                f"ELSE c.data_type END AS data_type, "
                f"c.is_nullable AS is_nullable, c.column_default AS column_default, "
                f"CAST(NULL AS VARCHAR) AS comment, c.is_identity AS is_identity "
                f"FROM {isc}.columns c JOIN {isc}.tables t "
                f"ON t.table_schema = c.table_schema AND t.table_name = c.table_name "
                f"WHERE t.table_type = {base_table} AND UPPER(c.table_schema) IN ({in_list})"),
            "key_constraints": (
                f"SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                f"tc.constraint_name AS constraint_name, tc.constraint_type AS constraint_type, "
                f"k.column_name AS column_name, k.ordinal_position AS ordinal_position "
                f"FROM {isc}.table_constraints tc JOIN {isc}.key_column_usage k "
                f"ON k.constraint_schema = tc.constraint_schema "
                f"AND k.constraint_name = tc.constraint_name "
                f"AND k.table_schema = tc.table_schema AND k.table_name = tc.table_name "
                f"WHERE tc.constraint_type IN ({lit('PRIMARY KEY')}, {lit('UNIQUE')}) "
                f"AND UPPER(tc.table_schema) IN ({in_list})"),
            "foreign_keys": (
                f"SELECT k.table_schema AS table_schema, k.table_name AS table_name, "
                f"k.constraint_name AS constraint_name, k.column_name AS column_name, "
                f"k.ordinal_position AS ordinal_position, p.table_schema AS ref_schema, "
                f"p.table_name AS ref_table, p.column_name AS ref_column, "
                f"rc.delete_rule AS on_delete, rc.update_rule AS on_update "
                f"FROM {isc}.referential_constraints rc "
                f"JOIN {isc}.key_column_usage k ON k.constraint_schema = rc.constraint_schema "
                f"AND k.constraint_name = rc.constraint_name "
                f"JOIN {isc}.key_column_usage p "
                f"ON p.constraint_schema = rc.unique_constraint_schema "
                f"AND p.constraint_name = rc.unique_constraint_name "
                f"AND p.ordinal_position = k.position_in_unique_constraint "
                f"WHERE UPPER(k.table_schema) IN ({in_list})"),
            "checks": (
                f"SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                f"tc.constraint_name AS constraint_name, cc.check_clause AS check_clause "
                f"FROM {isc}.table_constraints tc JOIN {isc}.check_constraints cc "
                f"ON cc.constraint_schema = tc.constraint_schema "
                f"AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = {lit('CHECK')} "
                f"AND UPPER(tc.table_schema) IN ({in_list})"),
            "indexes": (
                f"SELECT CAST(NULL AS VARCHAR) AS table_schema, "
                f"CAST(NULL AS VARCHAR) AS table_name, CAST(NULL AS VARCHAR) AS index_name, "
                f"CAST(NULL AS BOOLEAN) AS is_unique, CAST(NULL AS VARCHAR) AS column_name, "
                f"CAST(NULL AS INTEGER) AS ordinal_position FROM {isc}.tables WHERE 1 = 0"),
        }

    def build_catalog(self, rows):
        def table_key(r):
            return (str(_get(r, "table_schema")).lower(), str(_get(r, "table_name")).lower())

        def grouped(name, extra):
            groups = {}
            for r in rows.get(name) or []:
                key = (table_key(r),) + tuple(_get(r, e) for e in extra)
                groups.setdefault(key, []).append(r)
            for key, group in groups.items():
                yield key[0], sorted(group, key=_ordinal)

        nodes = {}
        by_key = {}
        for r in rows.get("tables") or []:
            node = _mt.Node(
                resource_type="table",
                name=_get(r, "table_name"),
                schema=_get(r, "table_schema"),
                description=_get(r, "comment") or "")
            node.unique_id = "table." + _mt.relation_key(node)
            nodes[node.unique_id] = node
            by_key[table_key(r)] = node

        for r in sorted(rows.get("columns") or [], key=_ordinal):
            node = by_key.get(table_key(r))
            if node is None:
                continue
            data_type = _get(r, "data_type")
            physical = self.normalize_physical(data_type)
            try:
                logical = self.logical_type(data_type)
            except Exception:
                logical = physical
            raw_default = _get(r, "column_default")
            node.columns.append(_mt.Column(
                name=_get(r, "column_name"),
                type=logical,
                nullable=_yes(_get(r, "is_nullable")),
                default=self.normalize_default(raw_default),
                identity=_yes(_get(r, "is_identity")),
                description=_get(r, "comment") or "",
                meta={"physical_type": physical},
                default_printed=None if raw_default is None else str(raw_default).strip()))

        for tkey, group in grouped("key_constraints", ("constraint_name", "constraint_id")):
            node = by_key.get(tkey)
            if node is None:
                continue
            key = _mt.KeyConstraint(
                name=_get(group[0], "constraint_name"),
                columns=[_get(r, "column_name") for r in group])
            if str(_get(group[0], "constraint_type")).upper() == "PRIMARY KEY":
                node.primary_key = key
            else:
                node.unique_keys.append(key)

        unvalidated = {}
        for tkey, group in grouped("foreign_keys", ("constraint_name", "constraint_id")):
            node = by_key.get(tkey)
            if node is None:
                continue
            first = group[0]
            target = _mt.Node(schema=_get(first, "ref_schema"), name=_get(first, "ref_table"))
            fk = _mt.ForeignKey(
                name=_get(first, "constraint_name"),
                columns=[_get(r, "column_name") for r in group],
                ref_unique_id="table." + _mt.relation_key(target),
                referenced_columns=[_get(r, "ref_column") for r in group],
                on_delete=_action(_get(first, "on_delete")),
                on_update=_action(_get(first, "on_update")))
            node.foreign_keys.append(fk)
            if not all(_validated(_get(r, "is_validated")) for r in group):
                unvalidated.setdefault(id(node), (node, [], []))[1].append(fk.name)

        for r in rows.get("checks") or []:
            node = by_key.get(table_key(r))
            if node is None:
                continue
            check = _mt.Check(name=_get(r, "constraint_name"), expression=_get(r, "check_clause"))
            node.checks.append(check)
            if not _validated(_get(r, "is_validated")):
                unvalidated.setdefault(id(node), (node, [], []))[2].append(check.name)

        for tkey, group in grouped("indexes", ("index_name",)):
            node = by_key.get(tkey)
            if node is None:
                continue
            node.indexes.append(_mt.Index(
                name=_get(group[0], "index_name"),
                columns=[_get(r, "column_name") for r in group],
                unique=_yes(_get(group[0], "is_unique"))))

        for node, fks, checks in unvalidated.values():
            node.meta["unvalidated_constraints"] = sorted(fks) + sorted(checks)

        return _mt.Manifest(project_name=None, nodes=nodes)

    # -- queries -----------------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind == "not_null":
            return f"SELECT * FROM {rel} WHERE {self.quote_identifier(_get(k, 'name'))} IS NULL"
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_get(k, 'expression')})"
        cols = [self.quote_identifier(c) for c in _list(k, "columns")]
        col_list = ", ".join(cols)
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
        if kind == "foreign_key":
            ref = self._ref_relation(k)
            ref_cols = [self.quote_identifier(c) for c in _list(k, "referenced_columns")]
            join = " AND ".join(f"p.{rc} = c.{cc}" for rc, cc in zip(ref_cols, cols))
            return (f"SELECT {col_list} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                    f"(SELECT 1 FROM {ref} p WHERE {join})")
        sql = (f"SELECT {col_list}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
               f"GROUP BY {col_list} HAVING COUNT(*) > 1")
        if kind == "primary_key":
            any_null = " OR ".join(f"{c} IS NULL" for c in cols)
            sql += f" UNION ALL SELECT {col_list}, 1 FROM {rel} WHERE {any_null}"
        return sql

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
