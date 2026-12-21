"""Dialect core: capabilities, enforcement resolution and the ANSI base dialect."""

import dataclasses
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, modname):
    base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, modname, "__init__.py")
    if os.path.exists(pkg_init):
        spec = importlib.util.spec_from_file_location(
            modname, pkg_init, submodule_search_locations=[os.path.dirname(pkg_init)]
        )
    else:
        spec = importlib.util.spec_from_file_location(
            modname, os.path.join(base, modname + ".py")
        )
    target = os.path.realpath(spec.origin)
    existing = sys.modules.get(modname)
    if existing is not None and os.path.realpath(
        getattr(existing, "__file__", None) or ""
    ) == target:
        return existing
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _mt():
    return _load("manifest-types", "manifest_types")


def _ts():
    return _load("type-system", "type_system")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _list(obj, name):
    return _get(obj, name) or []


def _yes(value):
    return value is True or str(value).upper() == "YES"


def _validated(value):
    return value is None or _yes(value)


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
        default_factory=lambda: {k: ["native"] for k in _KINDS}
    )
    defaults: Dict[str, str] = field(
        default_factory=lambda: {k: "native" for k in _KINDS}
    )
    inline: Dict[str, bool] = field(default_factory=lambda: {k: True for k in _KINDS})
    alter_add: Dict[str, bool] = field(
        default_factory=lambda: {k: True for k in _KINDS}
    )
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


def accepted_value_checks(node, *, literal=sql_string):
    mt = _mt()
    entity = _get(node, "name")
    out = []
    for c in _list(node, "columns"):
        values = _get(c, "accepted_values")
        if values is None:
            continue
        col = _get(c, "name")
        rendered = ", ".join(_render_value(v, literal) for v in values)
        out.append(
            mt.Check(
                name=f"ck_{entity}_{col}_values",
                expression=f"{col} IN ({rendered})",
                enforcement="auto",
            )
        )
    return out


def resolve_enforcement(node, capabilities, *, strict=False):
    constraints = []
    pk = _get(node, "primary_key")
    if pk is not None:
        constraints.append(("primary_key", pk))
    constraints += [("unique", k) for k in _list(node, "unique_keys")]
    constraints += [("foreign_key", k) for k in _list(node, "foreign_keys")]
    constraints += [("check", k) for k in _list(node, "checks")]
    constraints += [("check", k) for k in accepted_value_checks(node)]

    dialect = capabilities.dialect
    result = ResolvedEnforcement()
    for kind, k in constraints:
        name = _get(k, "name")
        requested = _get(k, "enforcement") or "auto"
        if requested == "auto":
            mode = capabilities.defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in capabilities.modes[kind]:
            mode = requested
        else:
            result.errors.append(
                f"{name}: {requested} enforcement of {kind} is not supported on {dialect}"
            )
            mode = "test"
        if strict and mode == "test":
            result.errors.append(
                f"{name}: {kind} can only be enforced by dmt test on {dialect} (strict_constraints)"
            )
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CAST_RE = re.compile(r"::[A-Za-z0-9_ ]+(?:\([^()]*\))?$")
_PORTABLE_DEFAULTS = {"current_timestamp", "current_date", "true", "false"}

_SIZED_TYPES = {"string": "VARCHAR", "char": "CHAR", "binary": "VARBINARY"}
_SIMPLE_TYPES = {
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
    "json": "JSON",
    "uuid": "UUID",
}
_BASE_LOGICAL = {
    "DOUBLE PRECISION": "float64",
    "TIMESTAMP WITH TIME ZONE": "timestamp_tz",
}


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


class BaseDialect:
    name = "ansi"
    variant = None
    capabilities = Capabilities()
    quote_open = '"'
    quote_close = '"'
    physical_aliases: Dict[str, str] = {}
    RESERVED = frozenset(
        """SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY
        FOREIGN KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT
        UPDATE DELETE JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH
        VALUES INTO DESC ASC CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT
        GRANT UNIQUE""".split()
    )

    def __init__(self, *, quoting: bool = False):
        self.quoting = quoting
        self._manifest = None

    def bind(self, manifest):
        self._manifest = manifest
        return self

    # -- hooks --------------------------------------------------------------

    def quote_identifier(self, name):
        if (
            not self.quoting
            and _IDENT_RE.match(name)
            and name.upper() not in self.RESERVED
        ):
            return name
        return (
            self.quote_open
            + name.replace(self.quote_close, self.quote_close + self.quote_close)
            + self.quote_close
        )

    def relation(self, node):
        parts = []
        database = _get(node, "database")
        if database:
            parts.append(database)
        parts += [_get(node, "schema"), _get(node, "name")]
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = _ts().parse_type(type_text)
        name = _get(t, "name")
        if name in _SIZED_TYPES:
            length = _get(t, "length")
            if length is None:
                return _SIZED_TYPES[name]
            return f"{_SIZED_TYPES[name]}({length})"
        if name == "decimal":
            return f"DECIMAL({_get(t, 'precision')},{_get(t, 'scale')})"
        if name in _SIMPLE_TYPES:
            return _SIMPLE_TYPES[name]
        raise UnsupportedOperation(
            f"type {type_text} is not supported on {self.capabilities.dialect}"
        )

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", text.upper().strip())
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        text = self.normalize_physical(physical)
        mapped = _BASE_LOGICAL.get(text, text)
        for pattern, logical in self.physical_aliases.items():
            m = re.fullmatch(pattern, text)
            if m is not None:
                mapped = m.expand(logical)
                break
        ts = _ts()
        return ts.format_type(ts.parse_type(mapped.lower()))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        s = str(text)
        low = s.lower()
        if low in _PORTABLE_DEFAULTS:
            return low.upper()
        return s

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if _encloses(s):
            s = s[1:-1].strip()
        s = _CAST_RE.sub("", s, count=1).strip()
        low = s.lower()
        if low in _PORTABLE_DEFAULTS:
            return low
        return s

    def identity_clause(self, column):
        return "GENERATED BY DEFAULT AS IDENTITY"

    def mode_suffix(self, kind, mode):
        if mode == "informational":
            return " NOT ENFORCED"
        return ""

    def table_options(self, node):
        return ""

    def validate_physical(self, options):
        return [f"unknown physical option {k}" for k in options]

    # -- helpers ------------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def _ref_node(self, ref_unique_id):
        nodes = _get(self._manifest, "nodes") or {}
        target = nodes.get(ref_unique_id)
        if target is None:
            raise ValueError(
                f"foreign key target {ref_unique_id} is not in the bound manifest"
            )
        return target

    def _unsupported(self, op):
        raise UnsupportedOperation(
            f"{op} is not supported on {self.capabilities.dialect}"
        )

    # -- renderers ----------------------------------------------------------

    def create_schema(self, schema, database=None):
        name = self.quote_identifier(schema)
        if database is not None:
            name = f"{self.quote_identifier(database)}.{name}"
        return [f"CREATE SCHEMA IF NOT EXISTS {name}"]

    def column_definition(self, c):
        sql = f"{self.quote_identifier(_get(c, 'name'))} {self.render_type(_get(c, 'type'))}"
        if _get(c, "identity"):
            sql += " " + self.identity_clause(c)
        default = _get(c, "default")
        if default is not None:
            sql += " DEFAULT " + self.render_default(default)
        if not _get(c, "nullable", True):
            sql += " NOT NULL"
        return sql

    def _action(self, action):
        return action.upper().replace("_", " ")

    def constraint_body(self, kind, k, mode="native"):
        if kind == "primary_key":
            return f"PRIMARY KEY ({self._cols(_list(k, 'columns'))})"
        if kind == "unique":
            return f"UNIQUE ({self._cols(_list(k, 'columns'))})"
        if kind == "check":
            return f"CHECK ({_get(k, 'expression')})"
        ref = self._ref_node(_get(k, "ref_unique_id"))
        sql = (
            f"FOREIGN KEY ({self._cols(_list(k, 'columns'))}) REFERENCES "
            f"{self.relation(ref)} ({self._cols(_list(k, 'referenced_columns'))})"
        )
        if self.capabilities.fk_actions and mode == "native":
            on_delete = _get(k, "on_delete", "no_action")
            on_update = _get(k, "on_update", "no_action")
            if on_delete != "no_action":
                sql += " ON DELETE " + self._action(on_delete)
            if on_update != "no_action":
                sql += " ON UPDATE " + self._action(on_update)
        return sql

    def _table_constraints(self, n, foreign_keys):
        out = []
        pk = _get(n, "primary_key")
        if pk is not None:
            out.append(("primary_key", pk))
        out += [("unique", k) for k in _list(n, "unique_keys")]
        out += [("check", k) for k in _list(n, "checks")]
        out += [("check", k) for k in self.accepted_value_checks(n)]
        if foreign_keys:
            out += [("foreign_key", k) for k in _list(n, "foreign_keys")]
        return out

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
                items.append(
                    f"CONSTRAINT {self.quote_identifier(name)} "
                    f"{self.constraint_body(kind, k, mode)}{self.mode_suffix(kind, mode)}"
                )
            else:
                after += self.add_constraint(n, kind, k, mode)
        create = (
            f"CREATE TABLE {self.relation(n)} (\n"
            + ",\n".join("  " + item for item in items)
            + "\n)"
            + self.table_options(n)
        )
        stmts = [create] + after + self.comment_table(n)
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
            self._unsupported("rename_table")
        return [
            f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"
        ]

    def add_column(self, n, c):
        return [f"ALTER TABLE {self.relation(n)} ADD COLUMN {self.column_definition(c)}"]

    def drop_column(self, n, name):
        return [f"ALTER TABLE {self.relation(n)} DROP COLUMN {self.quote_identifier(name)}"]

    def rename_column(self, n, old, new):
        if not self.capabilities.rename_column:
            self._unsupported("rename_column")
        return [
            f"ALTER TABLE {self.relation(n)} RENAME COLUMN "
            f"{self.quote_identifier(old)} TO {self.quote_identifier(new)}"
        ]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
            self._unsupported("alter_column_type")
        return [
            f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
            f"{self.quote_identifier(_get(c, 'name'))} SET DATA TYPE "
            f"{self.render_type(_get(c, 'type'))}"
        ]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _get(c, "nullable", True) else "SET NOT NULL"
        return [
            f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
            f"{self.quote_identifier(_get(c, 'name'))} {action}"
        ]

    def alter_column_default(self, n, c):
        default = _get(c, "default")
        if default is None:
            action = "DROP DEFAULT"
        else:
            action = "SET DEFAULT " + self.render_default(default)
        return [
            f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
            f"{self.quote_identifier(_get(c, 'name'))} {action}"
        ]

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        if not self.capabilities.alter_add[kind]:
            self._unsupported(f"adding a {kind} constraint")
        sql = (
            f"ALTER TABLE {self.relation(n)} ADD CONSTRAINT "
            f"{self.quote_identifier(_get(k, 'name'))} "
            f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}"
        )
        if not_valid:
            sql += " NOT VALID"
        return [sql]

    def validate_constraint(self, n, kind, name):
        return [
            f"ALTER TABLE {self.relation(n)} VALIDATE CONSTRAINT {self.quote_identifier(name)}"
        ]

    def drop_constraint(self, n, kind, name):
        if not self.capabilities.drop_constraint:
            self._unsupported("drop_constraint")
        return [
            f"ALTER TABLE {self.relation(n)} DROP CONSTRAINT {self.quote_identifier(name)}"
        ]

    def add_constraint_warning(self, n, kind, k, m):
        return None

    def create_index(self, n, i):
        if not self.capabilities.indexes:
            return []
        unique = "UNIQUE " if _get(i, "unique") else ""
        return [
            f"CREATE {unique}INDEX {self.quote_identifier(_get(i, 'name'))} ON "
            f"{self.relation(n)} ({self._cols(_list(i, 'columns'))})"
        ]

    def drop_index(self, n, name):
        if not self.capabilities.indexes:
            return []
        return [
            f"DROP INDEX {self.quote_identifier(_get(n, 'schema'))}.{self.quote_identifier(name)}"
        ]

    def comment_table(self, n):
        description = _get(n, "description")
        if not self.capabilities.comments or not description:
            return []
        return [
            f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(description)}"
        ]

    def comment_column(self, n, c):
        description = _get(c, "description")
        if not self.capabilities.comments or not description:
            return []
        return [
            f"COMMENT ON COLUMN {self.relation(n)}.{self.quote_identifier(_get(c, 'name'))} "
            f"IS {self.string_literal(description)}"
        ]

    def _privilege(self, g):
        privilege = _get(g, "privilege")
        if privilege == "all":
            return "ALL PRIVILEGES"
        return privilege.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [
            f"GRANT {priv} ON TABLE {rel} TO {self.quote_identifier(role)}"
            for role in _list(g, "to")
        ]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [
            f"REVOKE {priv} ON TABLE {rel} FROM {self.quote_identifier(role)}"
            for role in _list(g, "to")
        ]

    def rebuild_table(self, old, new, modes):
        name = _get(new, "name")
        columns = _list(new, "columns")
        tmp = dataclasses.replace(
            new,
            name=f"{name}__dmt_new",
            columns=[dataclasses.replace(c, accepted_values=None) for c in columns],
            checks=list(_list(new, "checks")) + self.accepted_value_checks(new),
        )
        stmts = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        old_names = {_get(c, "name") for c in _list(old, "columns")}
        shared = self._cols(
            [_get(c, "name") for c in columns if _get(c, "name") in old_names]
        )
        stmts.append(
            f"INSERT INTO {self.relation(tmp)} ({shared}) SELECT {shared} FROM {self.relation(old)}"
        )
        stmts += self.drop_table(old)
        stmts += self.rename_table(tmp, name)
        for i in _list(new, "indexes"):
            stmts += self.create_index(new, i)
        return stmts

    # -- introspection ------------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        lit = self.string_literal
        isc = "information_schema"
        if database is not None:
            isc = f"{self.quote_identifier(database)}.information_schema"
        in_list = ", ".join(lit(s.upper()) for s in schemas)

        def where(col):
            return f"UPPER({col}) IN ({in_list})"

        data_type = (
            f"CASE WHEN character_maximum_length IS NOT NULL THEN data_type || {lit('(')} || "
            f"CAST(character_maximum_length AS VARCHAR) || {lit(')')} "
            f"WHEN UPPER(data_type) IN ({lit('NUMERIC')}, {lit('DECIMAL')}) THEN data_type || {lit('(')} || "
            f"CAST(numeric_precision AS VARCHAR) || {lit(',')} || "
            f"CAST(numeric_scale AS VARCHAR) || {lit(')')} ELSE data_type END"
        )
        return {
            "tables": (
                f"SELECT table_schema, table_name, CAST(NULL AS VARCHAR) AS comment "
                f"FROM {isc}.tables WHERE table_type = {lit('BASE TABLE')} "
                f"AND {where('table_schema')}"
            ),
            "columns": (
                f"SELECT table_schema, table_name, column_name, ordinal_position, "
                f"{data_type} AS data_type, is_nullable, column_default, "
                f"CAST(NULL AS VARCHAR) AS comment, is_identity "
                f"FROM {isc}.columns WHERE {where('table_schema')}"
            ),
            "key_constraints": (
                f"SELECT tc.table_schema, tc.table_name, tc.constraint_name, tc.constraint_type, "
                f"kcu.column_name, kcu.ordinal_position "
                f"FROM {isc}.table_constraints tc JOIN {isc}.key_column_usage kcu "
                f"ON kcu.constraint_schema = tc.constraint_schema "
                f"AND kcu.constraint_name = tc.constraint_name "
                f"AND kcu.table_schema = tc.table_schema AND kcu.table_name = tc.table_name "
                f"WHERE tc.constraint_type IN ({lit('PRIMARY KEY')}, {lit('UNIQUE')}) "
                f"AND {where('tc.table_schema')}"
            ),
            "foreign_keys": (
                f"SELECT kcu.table_schema, kcu.table_name, kcu.constraint_name, kcu.column_name, "
                f"kcu.ordinal_position, rk.table_schema AS ref_schema, rk.table_name AS ref_table, "
                f"rk.column_name AS ref_column, rc.delete_rule AS on_delete, "
                f"rc.update_rule AS on_update "
                f"FROM {isc}.referential_constraints rc "
                f"JOIN {isc}.key_column_usage kcu ON kcu.constraint_schema = rc.constraint_schema "
                f"AND kcu.constraint_name = rc.constraint_name "
                f"JOIN {isc}.key_column_usage rk ON rk.constraint_schema = rc.unique_constraint_schema "
                f"AND rk.constraint_name = rc.unique_constraint_name "
                f"AND rk.ordinal_position = kcu.position_in_unique_constraint "
                f"WHERE {where('kcu.table_schema')}"
            ),
            "checks": (
                f"SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
                f"FROM {isc}.table_constraints tc JOIN {isc}.check_constraints cc "
                f"ON cc.constraint_schema = tc.constraint_schema "
                f"AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = {lit('CHECK')} AND {where('tc.table_schema')}"
            ),
            "indexes": (
                f"SELECT CAST(NULL AS VARCHAR) AS table_schema, CAST(NULL AS VARCHAR) AS table_name, "
                f"CAST(NULL AS VARCHAR) AS index_name, CAST(NULL AS BOOLEAN) AS is_unique, "
                f"CAST(NULL AS VARCHAR) AS column_name, CAST(NULL AS INTEGER) AS ordinal_position "
                f"FROM {isc}.tables WHERE 1 = 0"
            ),
        }

    def build_catalog(self, rows):
        mt = _mt()

        def tkey(r):
            return (str(r["table_schema"]).lower(), str(r["table_name"]).lower())

        def rel_key(schema, name):
            return mt.relation_key(mt.Node(schema=schema, name=name))

        def ordered(group):
            return sorted(group, key=lambda r: int(r["ordinal_position"]))

        def grouped(table_rows, name_field, extra_field):
            groups = {}
            for r in table_rows:
                key = tkey(r)
                if key not in tables:
                    continue
                gkey = (key, r.get(name_field), r.get(extra_field))
                groups.setdefault(gkey, []).append(r)
            return groups

        tables = {}
        for r in rows.get("tables", []):
            tables[tkey(r)] = {
                "row": r,
                "columns": [],
                "primary_key": None,
                "unique_keys": [],
                "foreign_keys": [],
                "checks": [],
                "indexes": [],
                "unvalidated_fk": [],
                "unvalidated_ck": [],
            }

        col_rows = {}
        for r in rows.get("columns", []):
            if tkey(r) in tables:
                col_rows.setdefault(tkey(r), []).append(r)
        for key, group in col_rows.items():
            for r in ordered(group):
                data_type = r["data_type"]
                physical = self.normalize_physical(data_type)
                try:
                    logical = self.logical_type(data_type)
                except Exception:
                    logical = physical
                tables[key]["columns"].append(
                    mt.Column(
                        name=r["column_name"],
                        type=logical,
                        nullable=_yes(r.get("is_nullable")),
                        default=self.normalize_default(r.get("column_default")),
                        identity=_yes(r.get("is_identity")),
                        description=r.get("comment") or "",
                        meta={"physical_type": physical},
                    )
                )

        for (key, name, _), group in grouped(
            rows.get("key_constraints", []), "constraint_name", "constraint_id"
        ).items():
            group = ordered(group)
            kc = mt.KeyConstraint(name=name, columns=[r["column_name"] for r in group])
            if group[0]["constraint_type"] == "PRIMARY KEY":
                tables[key]["primary_key"] = kc
            else:
                tables[key]["unique_keys"].append(kc)

        for (key, name, _), group in grouped(
            rows.get("foreign_keys", []), "constraint_name", "constraint_id"
        ).items():
            group = ordered(group)
            first = group[0]
            actions = {}
            for field_name in ("on_delete", "on_update"):
                v = first.get(field_name)
                actions[field_name] = (
                    "no_action" if v is None else str(v).lower().replace(" ", "_")
                )
            tables[key]["foreign_keys"].append(
                mt.ForeignKey(
                    name=name,
                    columns=[r["column_name"] for r in group],
                    ref_unique_id="table." + rel_key(first["ref_schema"], first["ref_table"]),
                    referenced_columns=[r["ref_column"] for r in group],
                    on_delete=actions["on_delete"],
                    on_update=actions["on_update"],
                )
            )
            if not _validated(first.get("is_validated")):
                tables[key]["unvalidated_fk"].append(name)

        for r in rows.get("checks", []):
            key = tkey(r)
            if key not in tables:
                continue
            tables[key]["checks"].append(
                mt.Check(name=r["constraint_name"], expression=r["check_clause"])
            )
            if not _validated(r.get("is_validated")):
                tables[key]["unvalidated_ck"].append(r["constraint_name"])

        for (key, name, _), group in grouped(
            rows.get("indexes", []), "index_name", "__none__"
        ).items():
            group = ordered(group)
            tables[key]["indexes"].append(
                mt.Index(
                    name=name,
                    columns=[r["column_name"] for r in group],
                    unique=_yes(group[0].get("is_unique")),
                )
            )

        nodes = {}
        for data in tables.values():
            r = data["row"]
            meta = {}
            unvalidated = sorted(data["unvalidated_fk"]) + sorted(data["unvalidated_ck"])
            if unvalidated:
                meta["unvalidated_constraints"] = unvalidated
            uid = "table." + rel_key(r["table_schema"], r["table_name"])
            nodes[uid] = mt.Node(
                unique_id=uid,
                resource_type="table",
                name=r["table_name"],
                schema=r["table_schema"],
                description=r.get("comment") or "",
                meta=meta,
                columns=data["columns"],
                primary_key=data["primary_key"],
                unique_keys=data["unique_keys"],
                foreign_keys=data["foreign_keys"],
                checks=data["checks"],
                indexes=data["indexes"],
                original_file_path=None,
            )
        return mt.Manifest(project_name=None, nodes=nodes)

    # -- tests and queries --------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind == "not_null":
            return f"SELECT * FROM {rel} WHERE {self.quote_identifier(_get(k, 'name'))} IS NULL"
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_get(k, 'expression')})"
        cols = [self.quote_identifier(c) for c in _list(k, "columns")]
        sel = ", ".join(cols)
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
        if kind == "foreign_key":
            ref = self.relation(self._ref_node(_get(k, "ref_unique_id")))
            refs = [self.quote_identifier(c) for c in _list(k, "referenced_columns")]
            match = " AND ".join(f"p.{rc} = c.{cc}" for rc, cc in zip(refs, cols))
            return (
                f"SELECT {sel} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                f"(SELECT 1 FROM {ref} p WHERE {match})"
            )
        sql = (
            f"SELECT {sel}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
            f"GROUP BY {sel} HAVING COUNT(*) > 1"
        )
        if kind == "primary_key":
            any_null = " OR ".join(f"{c} IS NULL" for c in cols)
            sql += f" UNION ALL SELECT {sel}, 1 FROM {rel} WHERE {any_null}"
        return sql

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal)

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
