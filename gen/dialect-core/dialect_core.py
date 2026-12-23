"""Dialect core: capabilities, enforcement resolution and the ANSI base dialect."""

import copy
import dataclasses
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load_dependency(slug, modname):
    base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, modname, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, modname + ".py")
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


_mt = _load_dependency("manifest-types", "manifest_types")
_ts = _load_dependency("type-system", "type_system")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _list(obj, key):
    return list(_get(obj, key) or [])


def _replace(obj, **kw):
    if isinstance(obj, dict):
        return {**obj, **kw}
    return dataclasses.replace(obj, **kw)


def _flag(value):
    if isinstance(value, str):
        return value.upper() == "YES"
    return bool(value)


def _validated(value):
    return True if value is None else _flag(value)


def _pos(row):
    return int(row.get("ordinal_position"))


def _tkey(row):
    return (str(row.get("table_schema")).lower(), str(row.get("table_name")).lower())


def _encloses(s):
    if not (s.startswith("(") and s.endswith(")")):
        return False
    depth = 0
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i == len(s) - 1
    return False


_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CAST_RE = re.compile(r"^(.*)::[A-Za-z0-9_ ]+(?:\([^()]*\))?$", re.S)
_PORTABLE_KEYWORDS = frozenset({"current_timestamp", "current_date", "true", "false"})
_DEFAULT_KEYWORDS = {
    "current_timestamp": "CURRENT_TIMESTAMP",
    "current_date": "CURRENT_DATE",
    "true": "TRUE",
    "false": "FALSE",
}
_PHYSICAL_SPECIAL = {
    "DOUBLE PRECISION": "float64",
    "TIMESTAMP WITH TIME ZONE": "timestamp_tz",
}


# ---------------------------------------------------------------------------
# Errors and data classes
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


def _kinds(value):
    return lambda: {"primary_key": copy.deepcopy(value), "unique": copy.deepcopy(value),
                    "foreign_key": copy.deepcopy(value), "check": copy.deepcopy(value)}


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: dict = field(default_factory=_kinds(["native"]))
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


def _render_value(v, literal):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, str):
        return literal(v)
    if isinstance(v, float):
        return repr(v)
    return str(v)


def accepted_value_checks(node, *, literal=sql_string, quote=None):
    q = quote or (lambda name: name)
    entity = _get(node, "name")
    out = []
    for c in _list(node, "columns"):
        values = _get(c, "accepted_values")
        if values is None:
            continue
        col = _get(c, "name")
        rendered = ", ".join(_render_value(v, literal) for v in values)
        out.append(_mt.Check(name=f"ck_{entity}_{col}_values",
                             expression=f"{q(col)} IN ({rendered})",
                             enforcement="auto"))
    return out


def resolve_enforcement(node, capabilities, *, strict=False):
    dialect = capabilities.dialect
    constraints = []
    pk = _get(node, "primary_key")
    if pk is not None:
        constraints.append(("primary_key", pk))
    constraints += [("unique", k) for k in _list(node, "unique_keys")]
    constraints += [("foreign_key", k) for k in _list(node, "foreign_keys")]
    constraints += [("check", k) for k in _list(node, "checks")]
    constraints += [("check", k) for k in accepted_value_checks(node)]

    result = ResolvedEnforcement()
    for kind, k in constraints:
        name = _get(k, "name")
        requested = _get(k, "enforcement")
        if requested == "auto":
            mode = capabilities.defaults[kind]
        elif requested in ("native", "informational"):
            if requested in capabilities.modes[kind]:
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

class BaseDialect:
    name = "ansi"
    variant = None
    capabilities = Capabilities()
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}
    type_map = {
        "string": "VARCHAR",
        "char": "CHAR",
        "smallint": "SMALLINT",
        "integer": "INTEGER",
        "bigint": "BIGINT",
        "decimal": "DECIMAL",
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
    RESERVED = frozenset(
        "SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY FOREIGN "
        "KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT UPDATE DELETE "
        "JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH VALUES INTO DESC ASC "
        "CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT GRANT UNIQUE".split())

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self.capabilities = copy.deepcopy(type(self).capabilities)
        self._manifest = None

    # -- binding -----------------------------------------------------------

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _ref_relation(self, unique_id):
        nodes = _get(self._manifest, "nodes") if self._manifest is not None else None
        if not nodes or unique_id not in nodes:
            raise ValueError(f"foreign key target {unique_id} is not in the bound manifest")
        return self.relation(nodes[unique_id])

    # -- hooks -------------------------------------------------------------

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT_RE.match(name)
                and name.upper() not in self.RESERVED):
            return name
        return (self.quote_open + name.replace(self.quote_close, self.quote_close * 2)
                + self.quote_close)

    def relation(self, node):
        parts = []
        database = _get(node, "database")
        if database:
            parts.append(database)
        parts += [_get(node, "schema"), _get(node, "name")]
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = _ts.parse_type(type_text)
        tname = _get(t, "name")
        if tname not in self.type_map:
            raise UnsupportedOperation(f"type {type_text} is not supported on {self.name}")
        base = self.type_map[tname]
        if tname == "decimal":
            return f"{base}({_get(t, 'precision')},{_get(t, 'scale')})"
        length = _get(t, "length")
        if length is not None:
            return f"{base}({length})"
        return base

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", text.strip().upper())
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        text = None
        for pattern, logical in self.physical_aliases.items():
            m = re.search(pattern, p)
            if m:
                text = m.expand(logical)
                break
        if text is None:
            text = _PHYSICAL_SPECIAL.get(p, p.lower())
        return _ts.format_type(_ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        return _DEFAULT_KEYWORDS.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if _encloses(s):
            s = s[1:-1].strip()
        m = _CAST_RE.match(s)
        if m:
            s = m.group(1).strip()
        if s.lower() in _PORTABLE_KEYWORDS:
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
        return ", ".join(self.quote_identifier(c) for c in names)

    def _default_text(self, c):
        default = _get(c, "default")
        if _get(c, "default_sql"):
            return default
        return self.render_default(default)

    def _table_constraints(self, n, foreign_keys=True):
        out = []
        pk = _get(n, "primary_key")
        if pk is not None:
            out.append(("primary_key", pk))
        out += [("unique", k) for k in _list(n, "unique_keys")]
        out += [("check", k) for k in _list(n, "checks") + self.accepted_value_checks(n)]
        if foreign_keys:
            out += [("foreign_key", k) for k in _list(n, "foreign_keys")]
        return out

    # -- renderers ---------------------------------------------------------

    def create_schema(self, schema, database=None):
        parts = ([database] if database is not None else []) + [schema]
        return ["CREATE SCHEMA IF NOT EXISTS "
                + ".".join(self.quote_identifier(p) for p in parts)]

    def column_definition(self, c):
        parts = [self.quote_identifier(_get(c, "name")), self.render_type(_get(c, "type"))]
        if _get(c, "identity"):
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
        ref = self._ref_relation(_get(k, "ref_unique_id"))
        body = (f"FOREIGN KEY ({cols}) REFERENCES {ref} "
                f"({self._cols(_list(k, 'referenced_columns'))})")
        if self.capabilities.fk_actions and mode == "native":
            for label, key in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                action = _get(k, key)
                if action != "no_action":
                    body += f" {label} {action.upper().replace('_', ' ')}"
        return body

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        columns = _list(n, "columns")
        items = [self.column_definition(c) for c in columns]
        after = []
        for kind, k in self._table_constraints(n, foreign_keys):
            name = _get(k, "name")
            mode = modes.get(name)
            if mode not in ("native", "informational"):
                continue
            if self.capabilities.inline[kind]:
                items.append(f"CONSTRAINT {self.quote_identifier(name)} "
                             f"{self.constraint_body(kind, k, mode)}"
                             f"{self.mode_suffix(kind, mode)}")
            else:
                after += self.add_constraint(n, kind, k, mode)
        stmts = [f"CREATE TABLE {self.relation(n)} (\n  " + ",\n  ".join(items)
                 + "\n)" + self.table_options(n)]
        stmts += after
        stmts += self.comment_table(n)
        for c in columns:
            stmts += self.comment_column(n, c)
        if indexes:
            for i in _list(n, "indexes"):
                stmts += self.create_index(n, i)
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
        sql = (f"ALTER TABLE {self.relation(n)} ADD CONSTRAINT "
               f"{self.quote_identifier(_get(k, 'name'))} "
               f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}")
        if not_valid:
            sql += " NOT VALID"
        return [sql]

    def validate_constraint(self, n, kind, name):
        return [f"ALTER TABLE {self.relation(n)} VALIDATE CONSTRAINT "
                f"{self.quote_identifier(name)}"]

    def drop_constraint(self, n, kind, name):
        if not self.capabilities.drop_constraint:
            raise UnsupportedOperation(f"drop_constraint is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} DROP CONSTRAINT "
                f"{self.quote_identifier(name)}"]

    def add_constraint_warning(self, n, kind, k, m):
        return None

    def create_index(self, n, i):
        if not self.capabilities.indexes:
            return []
        unique = "UNIQUE " if _get(i, "unique") else ""
        return [f"CREATE {unique}INDEX {self.quote_identifier(_get(i, 'name'))} ON "
                f"{self.relation(n)} ({self._cols(_list(i, 'columns'))})"]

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
                f"{self.quote_identifier(_get(c, 'name'))} IS "
                f"{self.string_literal(description)}"]

    def _privilege(self, g):
        privilege = _get(g, "privilege")
        return "ALL PRIVILEGES" if privilege == "all" else privilege.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        return [f"GRANT {priv} ON TABLE {self.relation(n)} TO {self.quote_identifier(r)}"
                for r in _list(g, "to")]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        return [f"REVOKE {priv} ON TABLE {self.relation(n)} FROM {self.quote_identifier(r)}"
                for r in _list(g, "to")]

    def rebuild_table(self, old, new, modes):
        avc = self.accepted_value_checks(new)
        columns = [_replace(c, accepted_values=None) for c in _list(new, "columns")]
        tmp = _replace(new, name=f"{_get(new, 'name')}__dmt_new", columns=columns,
                       checks=_list(new, "checks") + avc)
        stmts = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        old_names = {_get(c, "name") for c in _list(old, "columns")}
        shared = self._cols([_get(c, "name") for c in columns
                             if _get(c, "name") in old_names])
        tmp_rel = self.relation(tmp)
        stmts.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} "
                     f"FROM {self.relation(old)}")
        stmts += self.drop_table(old)
        stmts.append(f"ALTER TABLE {tmp_rel} RENAME TO "
                     f"{self.quote_identifier(_get(new, 'name'))}")
        for i in _list(new, "indexes"):
            stmts += self.create_index(new, i)
        return stmts

    # -- introspection -----------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        info = (f"{self.quote_identifier(database)}.information_schema"
                if database is not None else "information_schema")
        in_list = ", ".join(self.string_literal(s.upper()) for s in schemas)
        return {
            "tables": (
                "SELECT table_schema, table_name, CAST(NULL AS VARCHAR(4000)) AS comment "
                f"FROM {info}.tables WHERE table_type = 'BASE TABLE' "
                f"AND UPPER(table_schema) IN ({in_list}) "
                "ORDER BY table_schema, table_name"),
            "columns": (
                "SELECT table_schema, table_name, column_name, ordinal_position, "
                "CASE WHEN character_maximum_length IS NOT NULL THEN data_type || '(' || "
                "CAST(character_maximum_length AS VARCHAR(20)) || ')' "
                "WHEN data_type IN ('NUMERIC', 'DECIMAL') AND numeric_scale IS NOT NULL "
                "THEN data_type || '(' || CAST(numeric_precision AS VARCHAR(20)) || ',' || "
                "CAST(numeric_scale AS VARCHAR(20)) || ')' ELSE data_type END AS data_type, "
                "is_nullable, column_default, CAST(NULL AS VARCHAR(4000)) AS comment, "
                f"is_identity FROM {info}.columns "
                f"WHERE UPPER(table_schema) IN ({in_list}) "
                "ORDER BY table_schema, table_name, ordinal_position"),
            "key_constraints": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, "
                "tc.constraint_type, kcu.column_name, kcu.ordinal_position "
                f"FROM {info}.table_constraints tc JOIN {info}.key_column_usage kcu "
                "ON kcu.constraint_schema = tc.constraint_schema "
                "AND kcu.constraint_name = tc.constraint_name "
                "AND kcu.table_name = tc.table_name "
                "WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') "
                f"AND UPPER(tc.table_schema) IN ({in_list}) "
                "ORDER BY tc.table_schema, tc.table_name, tc.constraint_name, "
                "kcu.ordinal_position"),
            "foreign_keys": (
                "SELECT kcu.table_schema, kcu.table_name, rc.constraint_name, "
                "kcu.column_name, kcu.ordinal_position, ref.table_schema AS ref_schema, "
                "ref.table_name AS ref_table, ref.column_name AS ref_column, "
                "rc.delete_rule AS on_delete, rc.update_rule AS on_update "
                f"FROM {info}.referential_constraints rc "
                f"JOIN {info}.key_column_usage kcu "
                "ON kcu.constraint_schema = rc.constraint_schema "
                "AND kcu.constraint_name = rc.constraint_name "
                f"JOIN {info}.key_column_usage ref "
                "ON ref.constraint_schema = rc.unique_constraint_schema "
                "AND ref.constraint_name = rc.unique_constraint_name "
                "AND ref.ordinal_position = kcu.position_in_unique_constraint "
                f"WHERE UPPER(kcu.table_schema) IN ({in_list}) "
                "ORDER BY kcu.table_schema, kcu.table_name, rc.constraint_name, "
                "kcu.ordinal_position"),
            "checks": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, "
                f"cc.check_clause FROM {info}.table_constraints tc "
                f"JOIN {info}.check_constraints cc "
                "ON cc.constraint_schema = tc.constraint_schema "
                "AND cc.constraint_name = tc.constraint_name "
                "WHERE tc.constraint_type = 'CHECK' "
                f"AND UPPER(tc.table_schema) IN ({in_list}) "
                "ORDER BY tc.table_schema, tc.table_name, tc.constraint_name"),
            "indexes": (
                "SELECT CAST(NULL AS VARCHAR(255)) AS table_schema, "
                "CAST(NULL AS VARCHAR(255)) AS table_name, "
                "CAST(NULL AS VARCHAR(255)) AS index_name, "
                "CAST(NULL AS BOOLEAN) AS is_unique, "
                "CAST(NULL AS VARCHAR(255)) AS column_name, "
                f"CAST(NULL AS INTEGER) AS ordinal_position FROM {info}.tables WHERE 1 = 0"),
        }

    def build_catalog(self, rows):
        nodes = {}
        by_key = {}
        for r in rows.get("tables", []):
            node = _mt.Node(resource_type="table", name=r.get("table_name"),
                            schema=r.get("table_schema"),
                            description=r.get("comment") or "")
            node.unique_id = "table." + _mt.relation_key(node)
            nodes[node.unique_id] = node
            by_key[_tkey(r)] = node

        for r in sorted(rows.get("columns", []), key=_pos):
            node = by_key.get(_tkey(r))
            if node is None:
                continue
            data_type = r.get("data_type")
            physical = self.normalize_physical(data_type)
            try:
                logical = self.logical_type(data_type)
            except ValueError:
                logical = physical
            node.columns.append(_mt.Column(
                name=r.get("column_name"), type=logical,
                nullable=_flag(r.get("is_nullable")),
                default=self.normalize_default(r.get("column_default")),
                identity=_flag(r.get("is_identity")),
                description=r.get("comment") or "",
                meta={"physical_type": physical}))

        def group(query, name_key, with_id):
            groups = {}
            for r in rows.get(query, []):
                key = (_tkey(r), r.get(name_key), r.get("constraint_id") if with_id else None)
                groups.setdefault(key, []).append(r)
            for (tk, name, _), grp in groups.items():
                node = by_key.get(tk)
                if node is not None:
                    yield node, name, sorted(grp, key=_pos)

        for node, name, grp in group("key_constraints", "constraint_name", True):
            k = _mt.KeyConstraint(name=name, columns=[r.get("column_name") for r in grp])
            if str(grp[0].get("constraint_type")).upper() == "PRIMARY KEY":
                node.primary_key = k
            else:
                node.unique_keys.append(k)

        unvalidated_fks = {}
        unvalidated_checks = {}

        for node, name, grp in group("foreign_keys", "constraint_name", True):
            first = grp[0]
            ref = _mt.Node(schema=first.get("ref_schema"), name=first.get("ref_table"))
            node.foreign_keys.append(_mt.ForeignKey(
                name=name, columns=[r.get("column_name") for r in grp],
                ref_unique_id="table." + _mt.relation_key(ref),
                referenced_columns=[r.get("ref_column") for r in grp],
                on_delete=_action(first.get("on_delete")),
                on_update=_action(first.get("on_update"))))
            if not all(_validated(r.get("is_validated")) for r in grp):
                unvalidated_fks.setdefault(node.unique_id, []).append(name)

        for r in rows.get("checks", []):
            node = by_key.get(_tkey(r))
            if node is None:
                continue
            name = r.get("constraint_name")
            node.checks.append(_mt.Check(name=name, expression=r.get("check_clause")))
            if not _validated(r.get("is_validated")):
                unvalidated_checks.setdefault(node.unique_id, []).append(name)

        for node, name, grp in group("indexes", "index_name", False):
            node.indexes.append(_mt.Index(name=name,
                                          columns=[r.get("column_name") for r in grp],
                                          unique=_flag(grp[0].get("is_unique"))))

        for uid, node in nodes.items():
            names = (sorted(unvalidated_fks.get(uid, []))
                     + sorted(unvalidated_checks.get(uid, [])))
            if names:
                node.meta["unvalidated_constraints"] = names

        return _mt.Manifest(project_name=None, nodes=nodes)

    # -- integrity tests ---------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind in ("primary_key", "unique"):
            cols = [self.quote_identifier(c) for c in _list(k, "columns")]
            col_list = ", ".join(cols)
            not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
            sql = (f"SELECT {col_list}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
                   f"GROUP BY {col_list} HAVING COUNT(*) > 1")
            if kind == "primary_key":
                any_null = " OR ".join(f"{c} IS NULL" for c in cols)
                sql += f" UNION ALL SELECT {col_list}, 1 FROM {rel} WHERE {any_null}"
            return sql
        if kind == "foreign_key":
            child = [self.quote_identifier(c) for c in _list(k, "columns")]
            parent = [self.quote_identifier(c) for c in _list(k, "referenced_columns")]
            ref = self._ref_relation(_get(k, "ref_unique_id"))
            not_null = " AND ".join(f"{c} IS NOT NULL" for c in child)
            join = " AND ".join(f"p.{p} = c.{c}" for p, c in zip(parent, child))
            return (f"SELECT {', '.join(child)} FROM {rel} c WHERE {not_null} "
                    f"AND NOT EXISTS (SELECT 1 FROM {ref} p WHERE {join})")
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_get(k, 'expression')})"
        return f"SELECT * FROM {rel} WHERE {self.quote_identifier(_get(k, 'name'))} IS NULL"

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal,
                                     quote=self.quote_identifier)

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"


def _action(value):
    if value is None:
        return "no_action"
    return str(value).lower().replace(" ", "_")


__all__ = [
    "resolve_enforcement",
    "accepted_value_checks",
    "sql_string",
    "Capabilities",
    "ResolvedEnforcement",
    "BaseDialect",
    "EnforcementError",
    "UnsupportedOperation",
]
