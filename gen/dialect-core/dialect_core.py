"""Dialect core: the capability matrix, enforcement resolution, accepted-value
checks, SQL literal quoting and the ANSI base dialect every platform dialect
inherits from.

Pure: every function returns SQL text or data; nothing is executed.
"""

import copy
import importlib.util
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

KINDS = ("primary_key", "unique", "foreign_key", "check")


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    here = Path(__file__).resolve().parent
    for d in (here, *here.parents):
        if d.name == "gen":
            return d.parent
    return None


def _load(slug, modname):
    base = Path(_tool_root()) / "gen" / slug
    path = base / (modname + ".py")
    if not path.is_file():
        path = base / modname / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and Path(existing_file).resolve() == path:
        return existing
    locations = [str(path.parent)] if path.name == "__init__.py" else None
    spec = importlib.util.spec_from_file_location(
        modname, str(path), submodule_search_locations=locations)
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


def _replace(obj, **changes):
    if isinstance(obj, dict):
        return {**obj, **changes}
    new = copy.copy(obj)
    for key, value in changes.items():
        setattr(new, key, value)
    return new


def _truthy(value):
    if isinstance(value, str):
        return value.strip().upper() == "YES"
    return bool(value)


def _validated(value):
    return value is None or _truthy(value)


def _enclosed(text):
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i == len(text) - 1
    return False


_CAST_RE = re.compile(r"::[A-Za-z0-9_ ]+(?:\([^()]*\))?$")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_PORTABLE_DEFAULTS = ("current_timestamp", "current_date", "true", "false")


# ---------------------------------------------------------------------------
# Errors and data
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


def _per_kind(value):
    return lambda: {k: copy.copy(value) for k in KINDS}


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


def _value_sql(value, literal):
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return literal(value)
    if isinstance(value, float):
        return repr(value)
    return str(value)


def accepted_value_checks(node, *, literal=sql_string):
    mt = _mt()
    entity = _get(node, "name")
    checks = []
    for column in _list(node, "columns"):
        values = _get(column, "accepted_values")
        if values is None:
            continue
        cname = _get(column, "name")
        rendered = ", ".join(_value_sql(v, literal) for v in values)
        checks.append(mt.Check(
            name=f"ck_{entity}_{cname}_values",
            expression=f"{cname} IN ({rendered})",
            enforcement="auto"))
    return checks


def _enforced_constraints(node):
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
    for kind, k in _enforced_constraints(node):
        name = _get(k, "name")
        requested = _get(k, "enforcement", "auto")
        if requested == "auto":
            mode = capabilities.defaults[kind]
        elif requested in ("native", "informational"):
            if requested in capabilities.modes.get(kind, []):
                mode = requested
            else:
                result.errors.append(
                    f"{name}: {requested} enforcement of {kind} is not "
                    f"supported on {dialect}")
                mode = "test"
        else:
            mode = "test"
        if strict and mode == "test":
            result.errors.append(
                f"{name}: {kind} can only be enforced by dmt test on "
                f"{dialect} (strict_constraints)")
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


# ---------------------------------------------------------------------------
# ANSI base dialect
# ---------------------------------------------------------------------------

class BaseDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}

    RESERVED = frozenset("""
        SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY
        FOREIGN KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT
        UPDATE DELETE JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH
        VALUES INTO DESC ASC CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT
        GRANT UNIQUE
    """.split())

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
        self.capabilities = Capabilities()
        self._manifest = None

    # -- binding ------------------------------------------------------------

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _ref_relation(self, k):
        uid = _get(k, "ref_unique_id")
        nodes = {} if self._manifest is None else (_get(self._manifest, "nodes") or {})
        target = nodes.get(uid)
        if target is None:
            raise ValueError(
                f"foreign key target {uid} is not in the bound manifest")
        return self.relation(target)

    # -- hooks --------------------------------------------------------------

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT_RE.fullmatch(name)
                and name.upper() not in self.RESERVED):
            return name
        return (self.quote_open
                + name.replace(self.quote_close, self.quote_close * 2)
                + self.quote_close)

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def relation(self, node):
        parts = []
        database = _get(node, "database")
        if database:
            parts.append(database)
        parts.append(_get(node, "schema"))
        parts.append(_get(node, "name"))
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        lt = _ts().parse_type(type_text)
        name = _get(lt, "name")
        if name in ("geography", "array", "struct"):
            raise UnsupportedOperation(
                f"type {type_text} is not supported on {self.name}")
        if name == "decimal":
            return f"DECIMAL({_get(lt, 'precision')},{_get(lt, 'scale')})"
        base = self.TYPE_NAMES[name]
        length = _get(lt, "length")
        return base if length is None else f"{base}({length})"

    def normalize_physical(self, text):
        collapsed = re.sub(r"\s+", " ", text.strip().upper())
        return re.sub(r"\s*([(),])\s*", r"\1", collapsed)

    def logical_type(self, physical):
        ts = _ts()
        norm = self.normalize_physical(physical)
        for pattern, logical in self.physical_aliases.items():
            m = re.fullmatch(pattern, norm)
            if m:
                return ts.format_type(ts.parse_type(m.expand(logical)))
        if norm == "DOUBLE PRECISION":
            text = "float64"
        elif norm == "TIMESTAMP WITH TIME ZONE":
            text = "timestamp_tz"
        else:
            text = norm.lower()
        return ts.format_type(ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        return {
            "current_timestamp": "CURRENT_TIMESTAMP",
            "current_date": "CURRENT_DATE",
            "true": "TRUE",
            "false": "FALSE",
        }.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        text = str(raw).strip()
        if _enclosed(text):
            text = text[1:-1].strip()
        m = _CAST_RE.search(text)
        if m:
            text = text[:m.start()].strip()
        if text.lower() in _PORTABLE_DEFAULTS:
            return text.lower()
        return text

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

    # -- renderers ----------------------------------------------------------

    def create_schema(self, schema, database=None):
        parts = [database, schema] if database else [schema]
        name = ".".join(self.quote_identifier(p) for p in parts)
        return [f"CREATE SCHEMA IF NOT EXISTS {name}"]

    def column_definition(self, c):
        sql = (f"{self.quote_identifier(_get(c, 'name'))} "
               f"{self.render_type(_get(c, 'type'))}")
        if _get(c, "identity"):
            sql += " " + self.identity_clause(c)
        default = _get(c, "default")
        if default is not None:
            sql += " DEFAULT " + str(self.render_default(default))
        if not _get(c, "nullable", True):
            sql += " NOT NULL"
        return sql

    def constraint_body(self, kind, k, mode="native"):
        if kind == "primary_key":
            return f"PRIMARY KEY ({self._cols(_list(k, 'columns'))})"
        if kind == "unique":
            return f"UNIQUE ({self._cols(_list(k, 'columns'))})"
        if kind == "check":
            return f"CHECK ({_get(k, 'expression')})"
        sql = (f"FOREIGN KEY ({self._cols(_list(k, 'columns'))}) REFERENCES "
               f"{self._ref_relation(k)} "
               f"({self._cols(_list(k, 'referenced_columns'))})")
        if self.capabilities.fk_actions and mode == "native":
            for clause, field_name in (("ON DELETE", "on_delete"),
                                       ("ON UPDATE", "on_update")):
                action = _get(k, field_name, "no_action")
                if action != "no_action":
                    sql += f" {clause} {action.upper().replace('_', ' ')}"
        return sql

    def _table_constraints(self, n, foreign_keys):
        out = []
        pk = _get(n, "primary_key")
        if pk is not None:
            out.append(("primary_key", pk))
        out.extend(("unique", k) for k in _list(n, "unique_keys"))
        out.extend(("check", k) for k in _list(n, "checks"))
        out.extend(("check", k) for k in self.accepted_value_checks(n))
        if foreign_keys:
            out.extend(("foreign_key", k) for k in _list(n, "foreign_keys"))
        return out

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        items = [self.column_definition(c) for c in _list(n, "columns")]
        after = []
        for kind, k in self._table_constraints(n, foreign_keys):
            name = _get(k, "name")
            mode = modes.get(name)
            if mode not in ("native", "informational"):
                continue
            if self.capabilities.inline[kind]:
                items.append(
                    f"CONSTRAINT {self.quote_identifier(name)} "
                    f"{self.constraint_body(kind, k, mode)}"
                    f"{self.mode_suffix(kind, mode)}")
            else:
                after.extend(self.add_constraint(n, kind, k, mode))
        stmts = [f"CREATE TABLE {self.relation(n)} (\n  "
                 + ",\n  ".join(items)
                 + "\n)" + self.table_options(n)]
        stmts.extend(after)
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
            raise UnsupportedOperation(
                f"rename_table is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} RENAME TO "
                f"{self.quote_identifier(new_name)}"]

    def add_column(self, n, c):
        return [f"ALTER TABLE {self.relation(n)} ADD COLUMN "
                f"{self.column_definition(c)}"]

    def drop_column(self, n, name):
        return [f"ALTER TABLE {self.relation(n)} DROP COLUMN "
                f"{self.quote_identifier(name)}"]

    def rename_column(self, n, old, new):
        if not self.capabilities.rename_column:
            raise UnsupportedOperation(
                f"rename_column is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} RENAME COLUMN "
                f"{self.quote_identifier(old)} TO {self.quote_identifier(new)}"]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
            raise UnsupportedOperation(
                f"alter_column_type is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} SET DATA TYPE "
                f"{self.render_type(_get(c, 'type'))}"]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _get(c, "nullable", True) else "SET NOT NULL"
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} {action}"]

    def alter_column_default(self, n, c):
        default = _get(c, "default")
        if default is None:
            action = "DROP DEFAULT"
        else:
            action = "SET DEFAULT " + str(self.render_default(default))
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} {action}"]

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        if not self.capabilities.alter_add[kind]:
            raise UnsupportedOperation(
                f"adding a {kind} constraint to an existing table is not "
                f"supported on {self.name}")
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
            raise UnsupportedOperation(
                f"drop_constraint is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} DROP CONSTRAINT "
                f"{self.quote_identifier(name)}"]

    def add_constraint_warning(self, n, kind, k, m):
        return None

    def create_index(self, n, i):
        if not self.capabilities.indexes:
            return []
        unique = "UNIQUE " if _get(i, "unique") else ""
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
        return [f"COMMENT ON TABLE {self.relation(n)} IS "
                f"{self.string_literal(description)}"]

    def comment_column(self, n, c):
        description = _get(c, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON COLUMN {self.relation(n)}."
                f"{self.quote_identifier(_get(c, 'name'))} IS "
                f"{self.string_literal(description)}"]

    def _privilege(self, g):
        privilege = _get(g, "privilege")
        return "ALL PRIVILEGES" if privilege.lower() == "all" else privilege.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [f"GRANT {priv} ON TABLE {rel} TO {self.quote_identifier(role)}"
                for role in _list(g, "to")]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [f"REVOKE {priv} ON TABLE {rel} FROM {self.quote_identifier(role)}"
                for role in _list(g, "to")]

    def rebuild_table(self, old, new, modes):
        name = _get(new, "name")
        tmp = _replace(
            new,
            name=f"{name}__dmt_new",
            columns=[_replace(c, accepted_values=None)
                     for c in _list(new, "columns")],
            checks=list(_list(new, "checks")) + self.accepted_value_checks(new),
            indexes=[])
        stmts = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        old_names = {_get(c, "name") for c in _list(old, "columns")}
        shared = [_get(c, "name") for c in _list(new, "columns")
                  if _get(c, "name") in old_names]
        cols = self._cols(shared)
        tmp_rel = self.relation(tmp)
        stmts.append(f"INSERT INTO {tmp_rel} ({cols}) SELECT {cols} "
                     f"FROM {self.relation(old)}")
        stmts.extend(self.drop_table(old))
        stmts.append(f"ALTER TABLE {tmp_rel} RENAME TO "
                     f"{self.quote_identifier(name)}")
        for i in _list(new, "indexes"):
            stmts.extend(self.create_index(new, i))
        return stmts

    # -- introspection ------------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        prefix = (self.quote_identifier(database) + ".") if database else ""
        info = f"{prefix}information_schema"
        lit = self.string_literal
        in_list = ", ".join(lit(s.lower()) for s in schemas)

        def where(alias):
            return f"LOWER({alias}.table_schema) IN ({in_list})"

        data_type = (
            f"CASE WHEN c.character_maximum_length IS NOT NULL THEN "
            f"c.data_type || {lit('(')} || "
            f"CAST(c.character_maximum_length AS VARCHAR) || {lit(')')} "
            f"WHEN UPPER(c.data_type) IN ({lit('NUMERIC')}, {lit('DECIMAL')}) "
            f"THEN c.data_type || {lit('(')} || "
            f"CAST(c.numeric_precision AS VARCHAR) || {lit(',')} || "
            f"CAST(c.numeric_scale AS VARCHAR) || {lit(')')} "
            f"ELSE c.data_type END")
        return {
            "tables": (
                f"SELECT t.table_schema AS table_schema, t.table_name AS table_name, "
                f"CAST(NULL AS VARCHAR) AS comment "
                f"FROM {info}.tables t "
                f"WHERE t.table_type = {lit('BASE TABLE')} AND {where('t')}"),
            "columns": (
                f"SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
                f"c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
                f"{data_type} AS data_type, c.is_nullable AS is_nullable, "
                f"c.column_default AS column_default, "
                f"CAST(NULL AS VARCHAR) AS comment, c.is_identity AS is_identity "
                f"FROM {info}.columns c WHERE {where('c')}"),
            "key_constraints": (
                f"SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                f"tc.constraint_name AS constraint_name, "
                f"tc.constraint_type AS constraint_type, "
                f"kcu.column_name AS column_name, "
                f"kcu.ordinal_position AS ordinal_position "
                f"FROM {info}.table_constraints tc "
                f"JOIN {info}.key_column_usage kcu "
                f"ON kcu.constraint_schema = tc.constraint_schema "
                f"AND kcu.constraint_name = tc.constraint_name "
                f"AND kcu.table_schema = tc.table_schema "
                f"AND kcu.table_name = tc.table_name "
                f"WHERE tc.constraint_type IN ({lit('PRIMARY KEY')}, {lit('UNIQUE')}) "
                f"AND {where('tc')}"),
            "foreign_keys": (
                f"SELECT kcu.table_schema AS table_schema, kcu.table_name AS table_name, "
                f"rc.constraint_name AS constraint_name, "
                f"kcu.column_name AS column_name, "
                f"kcu.ordinal_position AS ordinal_position, "
                f"pk.table_schema AS ref_schema, pk.table_name AS ref_table, "
                f"pk.column_name AS ref_column, rc.delete_rule AS on_delete, "
                f"rc.update_rule AS on_update "
                f"FROM {info}.referential_constraints rc "
                f"JOIN {info}.key_column_usage kcu "
                f"ON kcu.constraint_schema = rc.constraint_schema "
                f"AND kcu.constraint_name = rc.constraint_name "
                f"JOIN {info}.key_column_usage pk "
                f"ON pk.constraint_schema = rc.unique_constraint_schema "
                f"AND pk.constraint_name = rc.unique_constraint_name "
                f"AND pk.ordinal_position = kcu.position_in_unique_constraint "
                f"WHERE {where('kcu')}"),
            "checks": (
                f"SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                f"tc.constraint_name AS constraint_name, "
                f"cc.check_clause AS check_clause "
                f"FROM {info}.table_constraints tc "
                f"JOIN {info}.check_constraints cc "
                f"ON cc.constraint_schema = tc.constraint_schema "
                f"AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = {lit('CHECK')} AND {where('tc')}"),
            "indexes": (
                "SELECT CAST(NULL AS VARCHAR) AS table_schema, "
                "CAST(NULL AS VARCHAR) AS table_name, "
                "CAST(NULL AS VARCHAR) AS index_name, "
                "CAST(NULL AS BOOLEAN) AS is_unique, "
                "CAST(NULL AS VARCHAR) AS column_name, "
                "CAST(NULL AS INTEGER) AS ordinal_position "
                "WHERE 1 = 0"),
        }

    def build_catalog(self, rows):
        mt = _mt()

        def table_key(r):
            return (str(r.get("table_schema")).lower(),
                    str(r.get("table_name")).lower())

        def ordinal(r):
            return int(r.get("ordinal_position"))

        def grouped(query):
            groups = {}
            for r in rows.get(query, []):
                key = (table_key(r),
                       r.get("constraint_name", r.get("index_name")),
                       r.get("constraint_id"))
                groups.setdefault(key, []).append(r)
            for key, members in groups.items():
                if key[0] in tables:
                    yield tables[key[0]], sorted(members, key=ordinal)

        tables = {}
        for r in rows.get("tables", []):
            tables[table_key(r)] = {
                "row": r, "columns": [], "pk": None, "uniques": [],
                "fks": [], "checks": [], "indexes": [],
                "bad_fk": [], "bad_ck": []}

        for r in rows.get("columns", []):
            t = tables.get(table_key(r))
            if t is None:
                continue
            data_type = r.get("data_type")
            physical = self.normalize_physical(data_type)
            try:
                logical = self.logical_type(data_type)
            except Exception:
                logical = physical
            t["columns"].append((ordinal(r), mt.Column(
                name=r.get("column_name"),
                type=logical,
                nullable=_truthy(r.get("is_nullable")),
                default=self.normalize_default(r.get("column_default")),
                identity=_truthy(r.get("is_identity")),
                description=r.get("comment") or "",
                meta={"physical_type": physical})))

        for t, members in grouped("key_constraints"):
            first = members[0]
            key = mt.KeyConstraint(
                name=first.get("constraint_name"),
                columns=[m.get("column_name") for m in members])
            if first.get("constraint_type") == "PRIMARY KEY":
                t["pk"] = key
            else:
                t["uniques"].append(key)

        for t, members in grouped("foreign_keys"):
            first = members[0]
            ref = mt.relation_key(mt.Node(schema=first.get("ref_schema"),
                                          name=first.get("ref_table")))
            name = first.get("constraint_name")
            t["fks"].append(mt.ForeignKey(
                name=name,
                columns=[m.get("column_name") for m in members],
                ref_unique_id=f"table.{ref}",
                referenced_columns=[m.get("ref_column") for m in members],
                on_delete=_action(first.get("on_delete")),
                on_update=_action(first.get("on_update"))))
            if not _validated(first.get("is_validated")):
                t["bad_fk"].append(name)

        for r in rows.get("checks", []):
            t = tables.get(table_key(r))
            if t is None:
                continue
            name = r.get("constraint_name")
            t["checks"].append(mt.Check(name=name,
                                        expression=r.get("check_clause")))
            if not _validated(r.get("is_validated")):
                t["bad_ck"].append(name)

        for t, members in grouped("indexes"):
            first = members[0]
            t["indexes"].append(mt.Index(
                name=first.get("index_name"),
                columns=[m.get("column_name") for m in members],
                unique=_truthy(first.get("is_unique"))))

        nodes = {}
        for t in tables.values():
            r = t["row"]
            schema = r.get("table_schema")
            name = r.get("table_name")
            uid = "table." + mt.relation_key(mt.Node(schema=schema, name=name))
            meta = {}
            unvalidated = sorted(t["bad_fk"]) + sorted(t["bad_ck"])
            if unvalidated:
                meta["unvalidated_constraints"] = unvalidated
            nodes[uid] = mt.Node(
                unique_id=uid,
                resource_type="table",
                name=name,
                schema=schema,
                description=r.get("comment") or "",
                meta=meta,
                columns=[c for _, c in sorted(t["columns"], key=lambda p: p[0])],
                primary_key=t["pk"],
                unique_keys=t["uniques"],
                foreign_keys=t["fks"],
                checks=t["checks"],
                indexes=t["indexes"])
        return mt.Manifest(project_name=None, nodes=nodes)

    # -- queries ------------------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind in ("primary_key", "unique"):
            cols = [self.quote_identifier(c) for c in _list(k, "columns")]
            col_list = ", ".join(cols)
            not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
            sql = (f"SELECT {col_list}, COUNT(*) AS dmt_count FROM {rel} "
                   f"WHERE {not_null} GROUP BY {col_list} HAVING COUNT(*) > 1")
            if kind == "primary_key":
                any_null = " OR ".join(f"{c} IS NULL" for c in cols)
                sql += f" UNION ALL SELECT {col_list}, 1 FROM {rel} WHERE {any_null}"
            return sql
        if kind == "foreign_key":
            ref = self._ref_relation(k)
            child = [self.quote_identifier(c) for c in _list(k, "columns")]
            parent = [self.quote_identifier(c)
                      for c in _list(k, "referenced_columns")]
            not_null = " AND ".join(f"{c} IS NOT NULL" for c in child)
            match = " AND ".join(f"p.{p} = c.{c}" for p, c in zip(parent, child))
            return (f"SELECT {', '.join(child)} FROM {rel} c WHERE {not_null} "
                    f"AND NOT EXISTS (SELECT 1 FROM {ref} p WHERE {match})")
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_get(k, 'expression')})"
        return (f"SELECT * FROM {rel} WHERE "
                f"{self.quote_identifier(_get(k, 'name'))} IS NULL")

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"


def _action(value):
    if value is None:
        return "no_action"
    return value.lower().replace(" ", "_")
