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

_DEPS = {}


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
    if modname in _DEPS:
        return _DEPS[modname]
    base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, modname, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, modname + ".py")
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        _DEPS[modname] = existing
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    _DEPS[modname] = mod
    return mod


def _mt():
    return _load("manifest-types", "manifest_types")


def _ts():
    return _load("type-system", "type_system")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get(obj, key, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _list(obj, key):
    v = _get(obj, key)
    return list(v) if v else []


def _yes(v):
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    return str(v).strip().upper() == "YES"


def _validated(v):
    if v is None:
        return True
    return _yes(v)


def _action(v):
    if v is None:
        return "no_action"
    return str(v).strip().lower().replace(" ", "_")


def _relation_key(schema, name, database=None):
    mt = _mt()
    return mt.relation_key(mt.Node(database=database, schema=schema, name=name))


# ---------------------------------------------------------------------------
# Data classes and errors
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
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    return literal(v)


def accepted_value_checks(node, *, literal=sql_string, quote=None):
    mt = _mt()
    out = []
    entity = _get(node, "name")
    for col in _list(node, "columns"):
        values = _get(col, "accepted_values")
        if values is None:
            continue
        cname = _get(col, "name")
        qname = quote(cname) if quote is not None else cname
        rendered = ", ".join(_render_value(v, literal) for v in values)
        out.append(mt.Check(name=f"ck_{entity}_{cname}_values",
                            expression=f"{qname} IN ({rendered})",
                            enforcement="auto"))
    return out


def _constraints(node):
    items = []
    pk = _get(node, "primary_key")
    if pk is not None:
        items.append(("primary_key", pk))
    for k in _list(node, "unique_keys"):
        items.append(("unique", k))
    for k in _list(node, "foreign_keys"):
        items.append(("foreign_key", k))
    for k in _list(node, "checks"):
        items.append(("check", k))
    for k in accepted_value_checks(node):
        items.append(("check", k))
    return items


def resolve_enforcement(node, capabilities, *, strict=False):
    result = ResolvedEnforcement()
    dialect = _get(capabilities, "dialect")
    modes = _get(capabilities, "modes")
    defaults = _get(capabilities, "defaults")
    for kind, k in _constraints(node):
        name = _get(k, "name")
        requested = _get(k, "enforcement", "auto")
        if requested == "auto":
            mode = defaults[kind]
        elif requested in ("native", "informational"):
            if requested in (modes.get(kind) or []):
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

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CAST = re.compile(r"^(.*)::[A-Za-z0-9_ ]+(?:\([^()]*\))?$", re.S)
_PORTABLE = ("current_timestamp", "current_date", "true", "false")
_DEFAULT_KEYWORDS = {"current_timestamp": "CURRENT_TIMESTAMP",
                     "current_date": "CURRENT_DATE",
                     "true": "TRUE", "false": "FALSE"}


def _outer_parens(s):
    if len(s) < 2 or s[0] != "(" or s[-1] != ")":
        return False
    depth = 0
    in_quote = False
    for i, ch in enumerate(s):
        if ch == "'":
            in_quote = not in_quote
            continue
        if in_quote:
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i != len(s) - 1:
                return False
    return True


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
    TYPE_MAP = {
        "string": "VARCHAR", "char": "CHAR", "smallint": "SMALLINT",
        "integer": "INTEGER", "bigint": "BIGINT", "decimal": "DECIMAL",
        "float32": "REAL", "float64": "DOUBLE PRECISION", "boolean": "BOOLEAN",
        "date": "DATE", "time": "TIME", "timestamp": "TIMESTAMP",
        "timestamp_tz": "TIMESTAMP WITH TIME ZONE", "binary": "VARBINARY",
        "json": "JSON", "uuid": "UUID",
    }

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self.manifest = None

    # -- hooks ------------------------------------------------------------

    def bind(self, manifest):
        self.manifest = manifest
        return self

    def _quote_always(self, name):
        return self.quote_open + name.replace(self.quote_close, self.quote_close * 2) + self.quote_close

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT.fullmatch(name)
                and name.upper() not in self.RESERVED):
            return name
        return self._quote_always(name)

    def fold_identifier(self, name):
        return name

    def with_stored_names(self, names):
        new = copy.copy(self)
        stored = frozenset(names)
        original = new.quote_identifier

        def quote_identifier(name, _orig=original, _new=new):
            if not _new.quoting and name in stored:
                return _new._quote_always(name)
            return _orig(name)

        new.quote_identifier = quote_identifier
        return new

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
        name = _get(t, "name")
        if name in ("geography", "array", "struct"):
            raise UnsupportedOperation(f"type {type_text} is not supported on {self.name}")
        base = self.TYPE_MAP[name]
        if name == "decimal":
            return f"{base}({_get(t, 'precision')},{_get(t, 'scale')})"
        length = _get(t, "length")
        if length is not None:
            return f"{base}({length})"
        return base

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", str(text).strip().upper())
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
            if p == "DOUBLE PRECISION":
                text = "float64"
            elif p == "TIMESTAMP WITH TIME ZONE":
                text = "timestamp_tz"
            else:
                text = p
        ts = _ts()
        return ts.format_type(ts.parse_type(text.lower()))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        if isinstance(text, bool):
            return "TRUE" if text else "FALSE"
        if isinstance(text, str):
            return _DEFAULT_KEYWORDS.get(text, text)
        return str(text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if _outer_parens(s):
            s = s[1:-1].strip()
        m = _CAST.match(s)
        if m:
            s = m.group(1).strip()
        if s.lower() in _PORTABLE:
            return s.lower()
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
        return [f"unknown physical option {k}" for k in (options or {})]

    # -- internal ---------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def _ref_relation(self, fk):
        uid = _get(fk, "ref_unique_id")
        if self.manifest is None:
            raise ValueError(f"dialect is not bound to a manifest; cannot resolve {uid}")
        nodes = _get(self.manifest, "nodes") or {}
        if uid not in nodes:
            raise ValueError(f"foreign key target {uid} is not in the bound manifest")
        return self.relation(nodes[uid])

    def _default_text(self, c):
        default = _get(c, "default")
        if _get(c, "default_sql", False):
            return str(default)
        return self.render_default(default)

    def _unsupported(self, what):
        return UnsupportedOperation(f"{what} is not supported on {self.capabilities.dialect}")

    # -- renderers --------------------------------------------------------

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
        if kind == "primary_key":
            return f"PRIMARY KEY ({self._cols(_list(k, 'columns'))})"
        if kind == "unique":
            return f"UNIQUE ({self._cols(_list(k, 'columns'))})"
        if kind == "check":
            return f"CHECK ({_get(k, 'expression')})"
        body = (f"FOREIGN KEY ({self._cols(_list(k, 'columns'))}) REFERENCES "
                f"{self._ref_relation(k)} ({self._cols(_list(k, 'referenced_columns'))})")
        if self.capabilities.fk_actions and mode == "native":
            for label, key in (("DELETE", "on_delete"), ("UPDATE", "on_update")):
                action = _get(k, key, "no_action") or "no_action"
                if action != "no_action":
                    body += f" ON {label} {action.upper().replace('_', ' ')}"
        return body

    def _ordered_constraints(self, n):
        items = []
        pk = _get(n, "primary_key")
        if pk is not None:
            items.append(("primary_key", pk))
        for k in _list(n, "unique_keys"):
            items.append(("unique", k))
        for k in _list(n, "checks"):
            items.append(("check", k))
        for k in self.accepted_value_checks(n):
            items.append(("check", k))
        for k in _list(n, "foreign_keys"):
            items.append(("foreign_key", k))
        return items

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        items = [self.column_definition(c) for c in _list(n, "columns")]
        later = []
        for kind, k in self._ordered_constraints(n):
            name = _get(k, "name")
            mode = modes.get(name)
            if mode not in ("native", "informational"):
                continue
            if kind == "foreign_key" and not foreign_keys:
                continue
            if self.capabilities.inline[kind]:
                items.append(f"CONSTRAINT {self.quote_identifier(name)} "
                             f"{self.constraint_body(kind, k, mode)}{self.mode_suffix(kind, mode)}")
            else:
                later.extend(self.add_constraint(n, kind, k, mode))
        body = ",\n".join(f"  {item}" for item in items)
        stmts = [f"CREATE TABLE {self.relation(n)} (\n{body}\n){self.table_options(n)}"]
        stmts.extend(later)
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
                f"{self.quote_identifier(_get(c, 'name'))} SET DATA TYPE {self.render_type(_get(c, 'type'))}"]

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
            raise self._unsupported(f"adding a {kind} constraint")
        sql = (f"ALTER TABLE {self.relation(n)} ADD CONSTRAINT "
               f"{self.quote_identifier(_get(k, 'name'))} "
               f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}")
        if not_valid:
            sql += " NOT VALID"
        return [sql]

    def validate_constraint(self, n, kind, name):
        return [f"ALTER TABLE {self.relation(n)} VALIDATE CONSTRAINT {self.quote_identifier(name)}"]

    def drop_constraint(self, n, kind, name):
        if not self.capabilities.drop_constraint:
            raise self._unsupported("drop_constraint")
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
        return [f"DROP INDEX {self.quote_identifier(_get(n, 'schema'))}.{self.quote_identifier(name)}"]

    def comment_table(self, n):
        description = _get(n, "description") or ""
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(description)}"]

    def comment_column(self, n, c):
        description = _get(c, "description") or ""
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON COLUMN {self.relation(n)}.{self.quote_identifier(_get(c, 'name'))} "
                f"IS {self.string_literal(description)}"]

    def _privilege(self, g):
        priv = _get(g, "privilege")
        return "ALL PRIVILEGES" if priv == "all" else priv.upper()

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
        name = _get(new, "name")
        tmp = copy.copy(new)
        _set(tmp, "name", f"{name}__dmt_new")
        columns = []
        for c in _list(new, "columns"):
            cc = copy.copy(c)
            _set(cc, "accepted_values", None)
            columns.append(cc)
        _set(tmp, "columns", columns)
        _set(tmp, "checks", _list(new, "checks") + self.accepted_value_checks(new))
        stmts = list(self.create_table(tmp, modes, foreign_keys=False, indexes=False))
        old_names = {_get(c, "name") for c in _list(old, "columns")}
        shared = self._cols([_get(c, "name") for c in _list(new, "columns")
                             if _get(c, "name") in old_names])
        tmp_rel = self.relation(tmp)
        stmts.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} FROM {self.relation(old)}")
        stmts.extend(self.drop_table(old))
        stmts.append(f"ALTER TABLE {tmp_rel} RENAME TO {self.quote_identifier(name)}")
        for i in _list(new, "indexes"):
            stmts.extend(self.create_index(new, i))
        return stmts

    # -- introspection ----------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        isch = "information_schema"
        if database is not None:
            isch = f"{self.quote_identifier(database)}.information_schema"
        in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)

        def where(alias):
            return f"LOWER({alias}.table_schema) IN ({in_list})"

        tables = (
            "SELECT t.table_schema AS table_schema, t.table_name AS table_name, "
            "CAST(NULL AS VARCHAR) AS comment "
            f"FROM {isch}.tables t WHERE t.table_type = 'BASE TABLE' AND {where('t')} "
            "ORDER BY t.table_schema, t.table_name")
        columns = (
            "SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
            "c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
            "CASE WHEN c.character_maximum_length IS NOT NULL "
            "THEN c.data_type || '(' || CAST(c.character_maximum_length AS VARCHAR) || ')' "
            "WHEN UPPER(c.data_type) IN ('DECIMAL', 'NUMERIC') "
            "THEN c.data_type || '(' || CAST(c.numeric_precision AS VARCHAR) || ',' "
            "|| CAST(c.numeric_scale AS VARCHAR) || ')' "
            "ELSE c.data_type END AS data_type, "
            "c.is_nullable AS is_nullable, c.column_default AS column_default, "
            "CAST(NULL AS VARCHAR) AS comment, c.is_identity AS is_identity "
            f"FROM {isch}.columns c WHERE {where('c')} "
            "ORDER BY c.table_schema, c.table_name, c.ordinal_position")
        key_constraints = (
            "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
            "tc.constraint_name AS constraint_name, tc.constraint_type AS constraint_type, "
            "kcu.column_name AS column_name, kcu.ordinal_position AS ordinal_position "
            f"FROM {isch}.table_constraints tc JOIN {isch}.key_column_usage kcu "
            "ON kcu.constraint_schema = tc.constraint_schema "
            "AND kcu.constraint_name = tc.constraint_name "
            "AND kcu.table_schema = tc.table_schema AND kcu.table_name = tc.table_name "
            f"WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') AND {where('tc')} "
            "ORDER BY tc.table_schema, tc.table_name, tc.constraint_name, kcu.ordinal_position")
        foreign_keys = (
            "SELECT kcu.table_schema AS table_schema, kcu.table_name AS table_name, "
            "kcu.constraint_name AS constraint_name, kcu.column_name AS column_name, "
            "kcu.ordinal_position AS ordinal_position, ref.table_schema AS ref_schema, "
            "ref.table_name AS ref_table, ref.column_name AS ref_column, "
            "rc.delete_rule AS on_delete, rc.update_rule AS on_update "
            f"FROM {isch}.referential_constraints rc "
            f"JOIN {isch}.key_column_usage kcu "
            "ON kcu.constraint_schema = rc.constraint_schema "
            "AND kcu.constraint_name = rc.constraint_name "
            f"JOIN {isch}.key_column_usage ref "
            "ON ref.constraint_schema = rc.unique_constraint_schema "
            "AND ref.constraint_name = rc.unique_constraint_name "
            "AND ref.ordinal_position = kcu.position_in_unique_constraint "
            f"WHERE {where('kcu')} "
            "ORDER BY kcu.table_schema, kcu.table_name, kcu.constraint_name, kcu.ordinal_position")
        checks = (
            "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
            "tc.constraint_name AS constraint_name, cc.check_clause AS check_clause "
            f"FROM {isch}.table_constraints tc JOIN {isch}.check_constraints cc "
            "ON cc.constraint_schema = tc.constraint_schema "
            "AND cc.constraint_name = tc.constraint_name "
            f"WHERE tc.constraint_type = 'CHECK' AND {where('tc')} "
            "ORDER BY tc.table_schema, tc.table_name, tc.constraint_name")
        indexes = (
            "SELECT CAST(NULL AS VARCHAR) AS table_schema, CAST(NULL AS VARCHAR) AS table_name, "
            "CAST(NULL AS VARCHAR) AS index_name, CAST(NULL AS BOOLEAN) AS is_unique, "
            "CAST(NULL AS VARCHAR) AS column_name, CAST(NULL AS INTEGER) AS ordinal_position "
            f"FROM {isch}.tables WHERE 1 = 0")
        return {"tables": tables, "columns": columns, "key_constraints": key_constraints,
                "foreign_keys": foreign_keys, "checks": checks, "indexes": indexes}

    def _clash_part(self, part):
        if self.fold_identifier(part) != part:
            return f'"{part}"'
        return part

    def build_catalog(self, rows):
        mt = _mt()
        nodes = {}
        exact = {}
        by_rk = {}

        table_rows = rows.get("tables") or []
        groups = {}
        for r in table_rows:
            rk = _relation_key(r["table_schema"], r["table_name"])
            spellings = groups.setdefault(rk, [])
            sp = (r["table_schema"], r["table_name"])
            if sp not in spellings:
                spellings.append(sp)

        for r in table_rows:
            schema, name = r["table_schema"], r["table_name"]
            if (schema, name) in exact:
                continue
            rk = _relation_key(schema, name)
            spellings = groups[rk]
            meta = {}
            if len(spellings) > 1:
                uid = f"table.{schema}.{name}"
                meta["case_clash"] = sorted(
                    f"{self._clash_part(s)}.{self._clash_part(t)}" for s, t in spellings)
            else:
                uid = f"table.{rk}"
            node = mt.Node(unique_id=uid, resource_type="table", name=name, schema=schema,
                           description=r.get("comment") or "", meta=meta)
            nodes[uid] = node
            exact[(schema, name)] = node
            if len(spellings) == 1:
                by_rk[rk] = node

        def find(schema, name):
            node = exact.get((schema, name))
            if node is None:
                node = by_rk.get(_relation_key(schema, name))
            return node

        def ordered(group):
            return sorted(group, key=lambda r: int(r["ordinal_position"]))

        # columns
        col_groups = {}
        for r in rows.get("columns") or []:
            node = find(r["table_schema"], r["table_name"])
            if node is not None:
                col_groups.setdefault(node.unique_id, []).append(r)
        for uid, group in col_groups.items():
            node = nodes[uid]
            for r in ordered(group):
                data_type = r["data_type"]
                physical = self.normalize_physical(data_type)
                try:
                    logical = self.logical_type(data_type)
                except ValueError:
                    logical = physical
                raw_default = r.get("column_default")
                node.columns.append(mt.Column(
                    name=r["column_name"], type=logical,
                    nullable=_yes(r.get("is_nullable")),
                    default=self.normalize_default(raw_default),
                    identity=_yes(r.get("is_identity")),
                    description=r.get("comment") or "",
                    meta={"physical_type": physical},
                    default_printed=None if raw_default is None else str(raw_default).strip()))

        # keys
        key_groups = {}
        for r in rows.get("key_constraints") or []:
            node = find(r["table_schema"], r["table_name"])
            if node is not None:
                key = (node.unique_id, r["constraint_name"], r.get("constraint_id"))
                key_groups.setdefault(key, []).append(r)
        for (uid, cname, _cid), group in key_groups.items():
            group = ordered(group)
            k = mt.KeyConstraint(name=cname, columns=[r["column_name"] for r in group])
            if group[0]["constraint_type"] == "PRIMARY KEY":
                nodes[uid].primary_key = k
            else:
                nodes[uid].unique_keys.append(k)

        unvalidated_fks = {}
        unvalidated_checks = {}

        # foreign keys
        fk_groups = {}
        for r in rows.get("foreign_keys") or []:
            node = find(r["table_schema"], r["table_name"])
            if node is not None:
                key = (node.unique_id, r["constraint_name"], r.get("constraint_id"))
                fk_groups.setdefault(key, []).append(r)
        for (uid, cname, _cid), group in fk_groups.items():
            group = ordered(group)
            first = group[0]
            target = find(first["ref_schema"], first["ref_table"])
            if target is not None:
                ref_uid = target.unique_id
            else:
                ref_uid = f"table.{_relation_key(first['ref_schema'], first['ref_table'])}"
            nodes[uid].foreign_keys.append(mt.ForeignKey(
                name=cname, columns=[r["column_name"] for r in group],
                ref_unique_id=ref_uid,
                referenced_columns=[r["ref_column"] for r in group],
                on_delete=_action(first.get("on_delete")),
                on_update=_action(first.get("on_update"))))
            if not _validated(first.get("is_validated")):
                unvalidated_fks.setdefault(uid, []).append(cname)

        # checks
        for r in rows.get("checks") or []:
            node = find(r["table_schema"], r["table_name"])
            if node is None:
                continue
            node.checks.append(mt.Check(name=r["constraint_name"], expression=r["check_clause"]))
            if not _validated(r.get("is_validated")):
                unvalidated_checks.setdefault(node.unique_id, []).append(r["constraint_name"])

        # indexes
        idx_groups = {}
        for r in rows.get("indexes") or []:
            node = find(r["table_schema"], r["table_name"])
            if node is not None:
                idx_groups.setdefault((node.unique_id, r["index_name"]), []).append(r)
        for (uid, iname), group in idx_groups.items():
            group = ordered(group)
            method = group[0].get("method")
            opclasses = [r.get("opclass") for r in group]
            postgres = None
            if (method is not None and method != "btree") or any(o is not None for o in opclasses):
                postgres = {"method": method, "opclass": opclasses}
            nodes[uid].indexes.append(mt.Index(
                name=iname, columns=[r["column_name"] for r in group],
                unique=_yes(group[0].get("is_unique")), postgres=postgres))

        for uid, node in nodes.items():
            names = sorted(unvalidated_fks.get(uid, [])) + sorted(unvalidated_checks.get(uid, []))
            if names:
                node.meta["unvalidated_constraints"] = names

        platform = None
        if "extensions" in rows or "opclasses" in rows:
            platform = {"postgres": {
                "extensions": [{"name": r["name"], "schema": r["schema"]}
                               for r in rows.get("extensions") or []],
                "opclasses": [{"name": r["name"], "schema": r["schema"],
                               "method": r["method"], "is_visible": r["is_visible"]}
                              for r in rows.get("opclasses") or []],
            }}

        return mt.Manifest(metadata=mt.new_metadata(), project_name=None,
                           nodes=nodes, platform=platform)

    # -- tests ------------------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind == "not_null":
            return f"SELECT * FROM {rel} WHERE {self.quote_identifier(_get(k, 'name'))} IS NULL"
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_get(k, 'expression')})"
        cols = [self.quote_identifier(c) for c in _list(k, "columns")]
        if kind == "foreign_key":
            refs = [self.quote_identifier(c) for c in _list(k, "referenced_columns")]
            not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
            join = " AND ".join(f"p.{rc} = c.{cc}" for rc, cc in zip(refs, cols))
            return (f"SELECT {', '.join(cols)} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                    f"(SELECT 1 FROM {self._ref_relation(k)} p WHERE {join})")
        col_list = ", ".join(cols)
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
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

def _match(desired, catalog_names, stored, dialect):
    if desired is None:
        return desired
    if desired in catalog_names:
        return desired
    lowered = desired.lower()
    ci = sorted({c for c in catalog_names if c is not None and c.lower() == lowered})
    if len(ci) == 1:
        return ci[0]
    if len(ci) > 1:
        raise ValueError(f"{desired} matches more than one catalog name: {', '.join(ci)}")
    if desired in stored:
        return dialect.fold_identifier(desired)
    return desired


def _names(items):
    return [_get(i, "name") for i in items]


def align_names(manifest, catalog, dialect):
    mt = _mt()
    cat_nodes = list((_get(catalog, "nodes") or {}).values())

    all_names = set()
    for cn in cat_nodes:
        all_names.add(_get(cn, "schema"))
        all_names.add(_get(cn, "name"))
        all_names.update(_names(_list(cn, "columns")))
        pk = _get(cn, "primary_key")
        if pk is not None:
            all_names.add(_get(pk, "name"))
        all_names.update(_names(_list(cn, "unique_keys")))
        all_names.update(_names(_list(cn, "checks")))
        all_names.update(_names(_list(cn, "foreign_keys")))
        all_names.update(_names(_list(cn, "indexes")))
    stored = {s for s in all_names if s is not None and dialect.fold_identifier(s) != s}

    if dialect.quoting or not stored:
        return manifest, dialect

    clashes = {}
    for cn in cat_nodes:
        spellings = (_get(cn, "meta") or {}).get("case_clash")
        if spellings:
            clashes[mt.relation_key(cn)] = spellings

    desired_nodes = _get(manifest, "nodes") or {}

    def check_clash(rk):
        if rk in clashes:
            raise ValueError(
                f"tables {', '.join(clashes[rk])} differ only in case; dmt can't manage them")

    for node in desired_nodes.values():
        check_clash(mt.relation_key(node))
        renamed = _get(node, "renamed_from")
        if renamed is not None:
            old = copy.copy(node)
            _set(old, "name", renamed)
            check_clash(mt.relation_key(old))
        for fk in _list(node, "foreign_keys"):
            target = desired_nodes.get(_get(fk, "ref_unique_id"))
            if target is not None:
                check_clash(mt.relation_key(target))

    new_manifest = copy.deepcopy(manifest)
    nodes = _get(new_manifest, "nodes") or {}

    cat_schemas = []
    by_schema = {}
    idx_by_schema = {}
    for cn in cat_nodes:
        schema = _get(cn, "schema")
        if schema not in cat_schemas:
            cat_schemas.append(schema)
        idx_by_schema.setdefault(schema, []).extend(_names(_list(cn, "indexes")))
        if not (_get(cn, "meta") or {}).get("case_clash"):
            by_schema.setdefault(schema, []).append(cn)

    resolved = {}
    for uid, node in nodes.items():
        schema = _match(_get(node, "schema"), cat_schemas, stored, dialect)
        _set(node, "schema", schema)
        tables = by_schema.get(schema, [])
        tnames = _names(tables)
        name = _match(_get(node, "name"), tnames, stored, dialect)
        _set(node, "name", name)
        renamed = _match(_get(node, "renamed_from"), tnames, stored, dialect)
        _set(node, "renamed_from", renamed)
        cat = None
        for t in tables:
            if _get(t, "name") == name:
                cat = t
                break
        if cat is None:
            for t in tables:
                if _get(t, "name") == renamed:
                    cat = t
                    break
        resolved[uid] = cat

    def respell_list(values, scope):
        return [_match(v, scope, stored, dialect) for v in values]

    for uid, node in nodes.items():
        cat = resolved[uid]
        cat_cols = _names(_list(cat, "columns"))
        for c in _list(node, "columns"):
            _set(c, "name", _match(_get(c, "name"), cat_cols, stored, dialect))
            _set(c, "renamed_from", _match(_get(c, "renamed_from"), cat_cols, stored, dialect))

        cat_keys = _names(_list(cat, "unique_keys"))
        cat_pk = _get(cat, "primary_key")
        if cat_pk is not None:
            cat_keys.append(_get(cat_pk, "name"))
        keys = _list(node, "unique_keys")
        pk = _get(node, "primary_key")
        if pk is not None:
            keys.append(pk)
        for k in keys:
            _set(k, "name", _match(_get(k, "name"), cat_keys, stored, dialect))
            _set(k, "columns", respell_list(_list(k, "columns"), cat_cols))

        cat_checks = _names(_list(cat, "checks"))
        for k in _list(node, "checks"):
            _set(k, "name", _match(_get(k, "name"), cat_checks, stored, dialect))

        cat_fks = _names(_list(cat, "foreign_keys"))
        for fk in _list(node, "foreign_keys"):
            _set(fk, "name", _match(_get(fk, "name"), cat_fks, stored, dialect))
            _set(fk, "columns", respell_list(_list(fk, "columns"), cat_cols))
            ref_cat = resolved.get(_get(fk, "ref_unique_id"))
            ref_cols = _names(_list(ref_cat, "columns"))
            _set(fk, "referenced_columns", respell_list(_list(fk, "referenced_columns"), ref_cols))

        cat_indexes = idx_by_schema.get(_get(node, "schema"), [])
        for i in _list(node, "indexes"):
            _set(i, "name", _match(_get(i, "name"), cat_indexes, stored, dialect))
            _set(i, "columns", respell_list(_list(i, "columns"), cat_cols))

    return new_manifest, dialect.with_stored_names(stored)
