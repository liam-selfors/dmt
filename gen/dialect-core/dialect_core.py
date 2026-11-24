"""Dialect core: capability matrix, enforcement resolution and the ANSI base dialect."""

import copy
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

_DEPS = {}


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, modname):
    base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
        search = [os.path.dirname(path)]
    real = os.path.realpath(path)
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _mt():
    if "manifest_types" not in _DEPS:
        _DEPS["manifest_types"] = _load("manifest-types", "manifest_types")
    return _DEPS["manifest_types"]


def _ts():
    if "type_system" not in _DEPS:
        _DEPS["type_system"] = _load("type-system", "type_system")
    return _DEPS["type_system"]


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# --------------------------------------------------------------------------
# Errors and data types
# --------------------------------------------------------------------------


class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: dict = field(default_factory=lambda: {
        "primary_key": ["native"], "unique": ["native"],
        "foreign_key": ["native"], "check": ["native"]})
    defaults: dict = field(default_factory=lambda: {
        "primary_key": "native", "unique": "native",
        "foreign_key": "native", "check": "native"})
    inline: dict = field(default_factory=lambda: {
        "primary_key": True, "unique": True, "foreign_key": True, "check": True})
    alter_add: dict = field(default_factory=lambda: {
        "primary_key": True, "unique": True, "foreign_key": True, "check": True})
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


# --------------------------------------------------------------------------
# Module functions
# --------------------------------------------------------------------------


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
    entity = _g(node, "name")
    out = []
    for c in _g(node, "columns"):
        values = _g(c, "accepted_values")
        if values is None:
            continue
        col = _g(c, "name")
        rendered = ", ".join(_render_value(v, literal) for v in values)
        out.append(mt.Check(
            name=f"ck_{entity}_{col}_values",
            expression=f"{col} IN ({rendered})",
            enforcement="auto",
        ))
    return out


def _constraints(node, avc):
    out = []
    pk = _g(node, "primary_key")
    if pk is not None:
        out.append(("primary_key", pk))
    out += [("unique", k) for k in _g(node, "unique_keys")]
    out += [("foreign_key", k) for k in _g(node, "foreign_keys")]
    out += [("check", k) for k in _g(node, "checks")]
    out += [("check", k) for k in avc]
    return out


def resolve_enforcement(node, capabilities, *, strict=False):
    out = ResolvedEnforcement()
    dialect = capabilities.dialect
    for kind, k in _constraints(node, accepted_value_checks(node)):
        name = _g(k, "name")
        requested = _g(k, "enforcement")
        if requested == "auto":
            mode = capabilities.defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in capabilities.modes[kind]:
            mode = requested
        else:
            out.errors.append(
                f"{name}: {requested} enforcement of {kind} is not supported on {dialect}"
            )
            mode = "test"
        if strict and mode == "test":
            out.errors.append(
                f"{name}: {kind} can only be enforced by dmt test on {dialect} (strict_constraints)"
            )
        out.modes[name] = mode
        out.kinds[name] = kind
    return out


# --------------------------------------------------------------------------
# Helpers for catalog building and defaults
# --------------------------------------------------------------------------

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CAST_RE = re.compile(r"::[A-Za-z_][A-Za-z0-9_ ]*(\([0-9, ]*\))?(\[\])?$")
_PORTABLE = ("current_timestamp", "current_date", "true", "false")


def _wrapped(s):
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


def _flag(v):
    if isinstance(v, bool):
        return v
    return str(v).upper() == "YES"


def _ord(r):
    return int(r["ordinal_position"])


def _tkey(r):
    return (str(r["table_schema"]).lower(), str(r["table_name"]).lower())


def _action(v):
    if v is None:
        return "no_action"
    return str(v).lower().replace(" ", "_")


def _grouped(rows, keyname):
    groups = {}
    for r in rows:
        groups.setdefault((_tkey(r), r[keyname]), []).append(r)
    for rs in groups.values():
        rs.sort(key=_ord)
    return groups


# --------------------------------------------------------------------------
# Base dialect
# --------------------------------------------------------------------------


class BaseDialect:
    name = "ansi"
    variant = None
    capabilities = Capabilities()
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}
    type_names = {
        "string": "VARCHAR", "char": "CHAR", "smallint": "SMALLINT",
        "integer": "INTEGER", "bigint": "BIGINT", "decimal": "DECIMAL",
        "float32": "REAL", "float64": "DOUBLE PRECISION", "boolean": "BOOLEAN",
        "date": "DATE", "time": "TIME", "timestamp": "TIMESTAMP",
        "timestamp_tz": "TIMESTAMP WITH TIME ZONE", "binary": "VARBINARY",
        "json": "JSON", "uuid": "UUID",
    }
    RESERVED = frozenset("""
        SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY
        FOREIGN KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT
        UPDATE DELETE JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH
        VALUES INTO DESC ASC CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT
        GRANT UNIQUE
    """.split())

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self._manifest = None

    # ---------------------------------------------------------------- hooks

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT_RE.fullmatch(name)
                and name.upper() not in self.RESERVED):
            return name
        return self.quote_open + name.replace(
            self.quote_close, self.quote_close + self.quote_close
        ) + self.quote_close

    def relation(self, node):
        database = _g(node, "database")
        parts = [database] if database else []
        parts += [_g(node, "schema"), _g(node, "name")]
        return ".".join(self.quote_identifier(p) for p in parts)

    def _unsupported(self, what):
        return UnsupportedOperation(
            f"{what} is not supported on {self.capabilities.dialect}"
        )

    def render_type(self, type_text):
        t = _ts().parse_type(type_text)
        name = _g(t, "name")
        if name in ("geography", "array", "struct"):
            raise self._unsupported(f"type {type_text}")
        base = self.type_names[name]
        if name == "decimal":
            return f"{base}({_g(t, 'precision')},{_g(t, 'scale')})"
        length = _g(t, "length")
        if length is not None:
            return f"{base}({length})"
        return base

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", str(text).upper()).strip()
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        text = self.normalize_physical(physical)
        for pattern, logical in self.physical_aliases.items():
            m = re.fullmatch(pattern, text)
            if m:
                text = m.expand(logical)
                break
        ts = _ts()
        return ts.format_type(ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        s = str(text)
        if s.lower() in _PORTABLE:
            return s.upper()
        return s

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw)
        if _wrapped(s):
            s = s[1:-1]
        s = _CAST_RE.sub("", s)
        if s.lower() in _PORTABLE:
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

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal)

    # ------------------------------------------------------------ renderers

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def _ref_relation(self, uid):
        if self._manifest is None:
            raise ValueError(f"cannot resolve foreign key target {uid}: no manifest bound")
        nodes = _g(self._manifest, "nodes")
        if uid not in nodes:
            raise ValueError(f"foreign key target {uid} is not in the bound manifest")
        return self.relation(nodes[uid])

    def create_schema(self, schema, database=None):
        parts = [database] if database is not None else []
        parts.append(schema)
        return ["CREATE SCHEMA IF NOT EXISTS " + ".".join(
            self.quote_identifier(p) for p in parts)]

    def column_definition(self, c):
        sql = f"{self.quote_identifier(_g(c, 'name'))} {self.render_type(_g(c, 'type'))}"
        if _g(c, "identity"):
            sql += " " + self.identity_clause(c)
        default = _g(c, "default")
        if default is not None:
            sql += " DEFAULT " + self.render_default(default)
        if not _g(c, "nullable"):
            sql += " NOT NULL"
        return sql

    def constraint_body(self, kind, k, mode="native"):
        if kind == "primary_key":
            return f"PRIMARY KEY ({self._cols(_g(k, 'columns'))})"
        if kind == "unique":
            return f"UNIQUE ({self._cols(_g(k, 'columns'))})"
        if kind == "check":
            return f"CHECK ({_g(k, 'expression')})"
        ref = self._ref_relation(_g(k, "ref_unique_id"))
        sql = (f"FOREIGN KEY ({self._cols(_g(k, 'columns'))}) REFERENCES {ref} "
               f"({self._cols(_g(k, 'referenced_columns'))})")
        if self.capabilities.fk_actions and mode == "native":
            for label, attr in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                action = _g(k, attr)
                if action != "no_action":
                    sql += f" {label} {action.upper().replace('_', ' ')}"
        return sql

    def create_table(self, n, modes, *, foreign_keys=True):
        caps = self.capabilities
        columns = _g(n, "columns")
        items = [self.column_definition(c) for c in columns]
        cons = []
        pk = _g(n, "primary_key")
        if pk is not None:
            cons.append(("primary_key", pk))
        cons += [("unique", k) for k in _g(n, "unique_keys")]
        cons += [("check", k) for k in _g(n, "checks")]
        cons += [("check", k) for k in self.accepted_value_checks(n)]
        if foreign_keys:
            cons += [("foreign_key", k) for k in _g(n, "foreign_keys")]
        pending = []
        for kind, k in cons:
            name = _g(k, "name")
            m = modes.get(name)
            if m not in ("native", "informational"):
                continue
            if caps.inline[kind]:
                items.append(
                    f"CONSTRAINT {self.quote_identifier(name)} "
                    f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}"
                )
            else:
                pending.append((kind, k, m))
        stmt = (f"CREATE TABLE {self.relation(n)} (\n"
                + ",\n".join("  " + i for i in items)
                + "\n)" + self.table_options(n))
        out = [stmt]
        for kind, k, m in pending:
            out += self.add_constraint(n, kind, k, m)
        out += self.comment_table(n)
        for c in columns:
            out += self.comment_column(n, c)
        for i in _g(n, "indexes"):
            out += self.create_index(n, i)
        return out

    def drop_table(self, n):
        return [f"DROP TABLE {self.relation(n)}"]

    def rename_table(self, n, new_name):
        if not self.capabilities.rename_table:
            raise self._unsupported("rename_table")
        return [f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"]

    def add_column(self, n, c):
        return [f"ALTER TABLE {self.relation(n)} ADD COLUMN {self.column_definition(c)}"]

    def drop_column(self, n, name):
        return [f"ALTER TABLE {self.relation(n)} DROP COLUMN {self.quote_identifier(name)}"]

    def rename_column(self, n, old, new):
        if not self.capabilities.rename_column:
            raise self._unsupported("rename_column")
        return [f"ALTER TABLE {self.relation(n)} RENAME COLUMN "
                f"{self.quote_identifier(old)} TO {self.quote_identifier(new)}"]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
            raise self._unsupported("alter_column_type")
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_g(c, 'name'))} SET DATA TYPE "
                f"{self.render_type(_g(c, 'type'))}"]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _g(c, "nullable") else "SET NOT NULL"
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_g(c, 'name'))} {action}"]

    def alter_column_default(self, n, c):
        default = _g(c, "default")
        action = ("DROP DEFAULT" if default is None
                  else "SET DEFAULT " + self.render_default(default))
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_g(c, 'name'))} {action}"]

    def add_constraint(self, n, kind, k, m):
        if not self.capabilities.alter_add[kind]:
            raise self._unsupported(f"adding a {kind} constraint")
        return [f"ALTER TABLE {self.relation(n)} ADD CONSTRAINT "
                f"{self.quote_identifier(_g(k, 'name'))} "
                f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}"]

    def drop_constraint(self, n, kind, name):
        if not self.capabilities.drop_constraint:
            raise self._unsupported("drop_constraint")
        return [f"ALTER TABLE {self.relation(n)} DROP CONSTRAINT {self.quote_identifier(name)}"]

    def create_index(self, n, i):
        if not self.capabilities.indexes:
            return []
        unique = "UNIQUE " if _g(i, "unique") else ""
        return [f"CREATE {unique}INDEX {self.quote_identifier(_g(i, 'name'))} "
                f"ON {self.relation(n)} ({self._cols(_g(i, 'columns'))})"]

    def drop_index(self, n, name):
        if not self.capabilities.indexes:
            return []
        return [f"DROP INDEX {self.quote_identifier(_g(n, 'schema'))}."
                f"{self.quote_identifier(name)}"]

    def comment_table(self, n):
        description = _g(n, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(description)}"]

    def comment_column(self, n, c):
        description = _g(c, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON COLUMN {self.relation(n)}."
                f"{self.quote_identifier(_g(c, 'name'))} IS "
                f"{self.string_literal(description)}"]

    def _privilege(self, g):
        privilege = _g(g, "privilege")
        return "ALL PRIVILEGES" if privilege.lower() == "all" else privilege.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        return [f"GRANT {priv} ON TABLE {self.relation(n)} TO {self.quote_identifier(r)}"
                for r in _g(g, "to")]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        return [f"REVOKE {priv} ON TABLE {self.relation(n)} FROM {self.quote_identifier(r)}"
                for r in _g(g, "to")]

    def rebuild_table(self, old, new, modes):
        name = _g(new, "name")
        tmp = copy.copy(new)
        tmp.name = f"{name}__dmt_new"
        old_names = {_g(c, "name") for c in _g(old, "columns")}
        shared = self._cols([_g(c, "name") for c in _g(new, "columns")
                             if _g(c, "name") in old_names])
        out = self.create_table(tmp, modes, foreign_keys=False)
        out.append(f"INSERT INTO {self.relation(tmp)} ({shared}) "
                   f"SELECT {shared} FROM {self.relation(old)}")
        out += self.drop_table(old)
        out.append(f"ALTER TABLE {self.relation(tmp)} RENAME TO {self.quote_identifier(name)}")
        return out

    # -------------------------------------------------------- introspection

    def introspection_queries(self, schemas, database=None):
        lit = self.string_literal
        info = "information_schema"
        if database is not None:
            info = f"{self.quote_identifier(database)}.information_schema"
        sl = ", ".join(lit(s.lower()) for s in schemas)
        tables = (
            f"SELECT t.table_schema AS table_schema, t.table_name AS table_name, "
            f"CAST(NULL AS VARCHAR) AS comment FROM {info}.tables t "
            f"WHERE LOWER(t.table_schema) IN ({sl}) AND t.table_type = {lit('BASE TABLE')}"
        )
        data_type = (
            f"CASE WHEN c.character_maximum_length IS NOT NULL THEN UPPER(c.data_type) || "
            f"{lit('(')} || CAST(c.character_maximum_length AS VARCHAR) || {lit(')')} "
            f"WHEN UPPER(c.data_type) IN ({lit('DECIMAL')}, {lit('NUMERIC')}) THEN "
            f"UPPER(c.data_type) || {lit('(')} || CAST(c.numeric_precision AS VARCHAR) || "
            f"{lit(',')} || CAST(c.numeric_scale AS VARCHAR) || {lit(')')} "
            f"ELSE UPPER(c.data_type) END"
        )
        columns = (
            f"SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
            f"c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
            f"{data_type} AS data_type, c.is_nullable AS is_nullable, "
            f"c.column_default AS column_default, CAST(NULL AS VARCHAR) AS comment, "
            f"c.is_identity AS is_identity FROM {info}.columns c "
            f"WHERE LOWER(c.table_schema) IN ({sl})"
        )
        key_constraints = (
            f"SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
            f"tc.constraint_name AS constraint_name, tc.constraint_type AS constraint_type, "
            f"kcu.column_name AS column_name, kcu.ordinal_position AS ordinal_position "
            f"FROM {info}.table_constraints tc JOIN {info}.key_column_usage kcu "
            f"ON kcu.constraint_schema = tc.constraint_schema "
            f"AND kcu.constraint_name = tc.constraint_name "
            f"AND kcu.table_schema = tc.table_schema AND kcu.table_name = tc.table_name "
            f"WHERE LOWER(tc.table_schema) IN ({sl}) "
            f"AND tc.constraint_type IN ({lit('PRIMARY KEY')}, {lit('UNIQUE')})"
        )
        foreign_keys = (
            f"SELECT kcu.table_schema AS table_schema, kcu.table_name AS table_name, "
            f"rc.constraint_name AS constraint_name, kcu.column_name AS column_name, "
            f"kcu.ordinal_position AS ordinal_position, ref.table_schema AS ref_schema, "
            f"ref.table_name AS ref_table, ref.column_name AS ref_column, "
            f"rc.delete_rule AS on_delete, rc.update_rule AS on_update "
            f"FROM {info}.referential_constraints rc "
            f"JOIN {info}.key_column_usage kcu "
            f"ON kcu.constraint_schema = rc.constraint_schema "
            f"AND kcu.constraint_name = rc.constraint_name "
            f"JOIN {info}.key_column_usage ref "
            f"ON ref.constraint_schema = rc.unique_constraint_schema "
            f"AND ref.constraint_name = rc.unique_constraint_name "
            f"AND ref.ordinal_position = kcu.position_in_unique_constraint "
            f"WHERE LOWER(kcu.table_schema) IN ({sl})"
        )
        checks = (
            f"SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
            f"tc.constraint_name AS constraint_name, cc.check_clause AS check_clause "
            f"FROM {info}.table_constraints tc JOIN {info}.check_constraints cc "
            f"ON cc.constraint_schema = tc.constraint_schema "
            f"AND cc.constraint_name = tc.constraint_name "
            f"WHERE LOWER(tc.table_schema) IN ({sl}) AND tc.constraint_type = {lit('CHECK')}"
        )
        indexes = (
            "SELECT CAST(NULL AS VARCHAR) AS table_schema, CAST(NULL AS VARCHAR) AS table_name, "
            "CAST(NULL AS VARCHAR) AS index_name, CAST(NULL AS BOOLEAN) AS is_unique, "
            "CAST(NULL AS VARCHAR) AS column_name, CAST(NULL AS INTEGER) AS ordinal_position "
            "WHERE 1 = 0"
        )
        return {
            "tables": tables,
            "columns": columns,
            "key_constraints": key_constraints,
            "foreign_keys": foreign_keys,
            "checks": checks,
            "indexes": indexes,
        }

    def build_catalog(self, rows):
        mt = _mt()

        def rk(schema, name):
            return mt.relation_key(mt.Node(schema=schema, name=name))

        tables = {}
        for r in rows.get("tables", []):
            comment = r.get("comment")
            tables[_tkey(r)] = {
                "schema": r["table_schema"], "name": r["table_name"],
                "description": "" if comment is None else comment,
                "columns": [], "primary_key": None, "unique_keys": [],
                "foreign_keys": [], "checks": [], "indexes": [],
            }

        for r in sorted(rows.get("columns", []), key=_ord):
            t = tables.get(_tkey(r))
            if t is None:
                continue
            data_type = r["data_type"]
            physical = self.normalize_physical(data_type)
            try:
                logical = self.logical_type(data_type)
            except Exception:
                logical = physical
            comment = r.get("comment")
            t["columns"].append(mt.Column(
                name=r["column_name"], type=logical,
                nullable=_flag(r.get("is_nullable")),
                default=self.normalize_default(r.get("column_default")),
                identity=_flag(r.get("is_identity")),
                description="" if comment is None else comment,
                meta={"physical_type": physical},
            ))

        for (tk, name), rs in _grouped(rows.get("key_constraints", []), "constraint_name").items():
            t = tables.get(tk)
            if t is None:
                continue
            key = mt.KeyConstraint(name=name, columns=[r["column_name"] for r in rs])
            if str(rs[0]["constraint_type"]).upper() == "PRIMARY KEY":
                t["primary_key"] = key
            else:
                t["unique_keys"].append(key)

        for (tk, name), rs in _grouped(rows.get("foreign_keys", []), "constraint_name").items():
            t = tables.get(tk)
            if t is None:
                continue
            first = rs[0]
            t["foreign_keys"].append(mt.ForeignKey(
                name=name,
                columns=[r["column_name"] for r in rs],
                ref_unique_id="table." + rk(first["ref_schema"], first["ref_table"]),
                referenced_columns=[r["ref_column"] for r in rs],
                on_delete=_action(first.get("on_delete")),
                on_update=_action(first.get("on_update")),
            ))

        for r in rows.get("checks", []):
            t = tables.get(_tkey(r))
            if t is None:
                continue
            if any(_g(c, "name") == r["constraint_name"] for c in t["checks"]):
                continue
            t["checks"].append(mt.Check(name=r["constraint_name"],
                                        expression=r["check_clause"]))

        for (tk, name), rs in _grouped(rows.get("indexes", []), "index_name").items():
            t = tables.get(tk)
            if t is None:
                continue
            t["indexes"].append(mt.Index(
                name=name, columns=[r["column_name"] for r in rs],
                unique=_flag(rs[0].get("is_unique")),
            ))

        nodes = {}
        for t in tables.values():
            uid = "table." + rk(t["schema"], t["name"])
            nodes[uid] = mt.Node(
                unique_id=uid, resource_type="table", name=t["name"],
                schema=t["schema"], description=t["description"],
                columns=t["columns"], primary_key=t["primary_key"],
                unique_keys=t["unique_keys"], foreign_keys=t["foreign_keys"],
                checks=t["checks"], indexes=t["indexes"],
            )
        return mt.Manifest(project_name=None, nodes=nodes)

    # ------------------------------------------------------------ integrity

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        q = self.quote_identifier
        if kind == "not_null":
            return f"SELECT * FROM {rel} WHERE {q(_g(k, 'name'))} IS NULL"
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_g(k, 'expression')})"
        names = [q(c) for c in _g(k, "columns")]
        cols = ", ".join(names)
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in names)
        if kind == "foreign_key":
            ref = self._ref_relation(_g(k, "ref_unique_id"))
            join = " AND ".join(
                f"p.{q(rc)} = c.{cc}"
                for rc, cc in zip(_g(k, "referenced_columns"), names)
            )
            return (f"SELECT {cols} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                    f"(SELECT 1 FROM {ref} p WHERE {join})")
        sql = (f"SELECT {cols}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
               f"GROUP BY {cols} HAVING COUNT(*) > 1")
        if kind == "primary_key":
            any_null = " OR ".join(f"{c} IS NULL" for c in names)
            sql += f" UNION ALL SELECT {cols}, 1 FROM {rel} WHERE {any_null}"
        return sql

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
