"""Dialect core: capabilities, enforcement resolution and the ANSI base dialect."""

import copy
import dataclasses
import importlib.util
import os
import re
import sys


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
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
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


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _list(obj, key):
    return _get(obj, key) or []


# ---------------------------------------------------------------------------
# Errors and data
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


_KINDS = ("primary_key", "unique", "foreign_key", "check")


@dataclasses.dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: dict = dataclasses.field(
        default_factory=lambda: {k: ["native"] for k in _KINDS})
    defaults: dict = dataclasses.field(
        default_factory=lambda: {k: "native" for k in _KINDS})
    inline: dict = dataclasses.field(
        default_factory=lambda: {k: True for k in _KINDS})
    alter_add: dict = dataclasses.field(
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


@dataclasses.dataclass
class ResolvedEnforcement:
    modes: dict = dataclasses.field(default_factory=dict)
    kinds: dict = dataclasses.field(default_factory=dict)
    errors: list = dataclasses.field(default_factory=list)


# ---------------------------------------------------------------------------
# Module functions
# ---------------------------------------------------------------------------

def sql_string(value):
    return "'" + value.replace("'", "''") + "'"


def _value_sql(v, literal):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    return literal(v)


def accepted_value_checks(node, *, literal=sql_string, quote=None):
    mt = _mt()
    q = quote or (lambda s: s)
    entity = _get(node, "name")
    out = []
    for c in _list(node, "columns"):
        values = _get(c, "accepted_values")
        if values is None:
            continue
        col = _get(c, "name")
        rendered = ", ".join(_value_sql(v, literal) for v in values)
        out.append(mt.Check(name=f"ck_{entity}_{col}_values",
                            expression=f"{q(col)} IN ({rendered})",
                            enforcement="auto"))
    return out


def _resolution_order(node):
    items = []
    pk = _get(node, "primary_key")
    if pk is not None:
        items.append(("primary_key", pk))
    items += [("unique", k) for k in _list(node, "unique_keys")]
    items += [("foreign_key", k) for k in _list(node, "foreign_keys")]
    items += [("check", k) for k in _list(node, "checks")]
    items += [("check", k) for k in accepted_value_checks(node)]
    return items


def resolve_enforcement(node, capabilities, *, strict=False):
    dialect = _get(capabilities, "dialect")
    modes = _get(capabilities, "modes")
    defaults = _get(capabilities, "defaults")
    result = ResolvedEnforcement()
    for kind, k in _resolution_order(node):
        name = _get(k, "name")
        requested = _get(k, "enforcement") or "auto"
        if requested == "auto":
            mode = defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in modes[kind]:
            mode = requested
        else:
            result.errors.append(
                f"{name}: {requested} enforcement of {kind} is not supported on {dialect}")
            mode = "test"
        if strict and mode == "test":
            result.errors.append(
                f"{name}: {kind} can only be enforced by dmt test on {dialect} (strict_constraints)")
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


def _match_name(name, candidates, stored, dialect):
    if name in candidates:
        return name
    hits = sorted({c for c in candidates if c.lower() == name.lower()})
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        raise ValueError(
            f"{name} matches several catalog names: {', '.join(hits)}")
    if name in stored:
        return dialect.fold_identifier(name)
    return name


def _names(node, field):
    return [_get(x, "name") for x in _list(node, field)]


def _key_names(node):
    pk = _get(node, "primary_key")
    return ([_get(pk, "name")] if pk is not None else []) + _names(node, "unique_keys")


def align_names(manifest, catalog, dialect):
    mt = _mt()
    rk = mt.relation_key
    cat_nodes = list(_get(catalog, "nodes").values())

    clash = {}
    for cn in cat_nodes:
        spellings = (_get(cn, "meta") or {}).get("case_clash")
        if spellings:
            clash[rk(cn)] = spellings
    nodes = _get(manifest, "nodes")
    for n in nodes.values():
        keys = [rk(n)]
        renamed = _get(n, "renamed_from")
        if renamed is not None:
            keys.append(rk(mt.Node(database=_get(n, "database"),
                                   schema=_get(n, "schema"), name=renamed)))
        for fk in _list(n, "foreign_keys"):
            target = nodes.get(_get(fk, "ref_unique_id"))
            if target is not None:
                keys.append(rk(target))
        for key in keys:
            if key in clash:
                raise ValueError(
                    f"tables {', '.join(clash[key])} differ only in case; dmt can't manage them")

    all_names = []
    for cn in cat_nodes:
        all_names += [_get(cn, "schema"), _get(cn, "name")]
        all_names += _names(cn, "columns") + _key_names(cn)
        all_names += _names(cn, "checks") + _names(cn, "foreign_keys")
        all_names += _names(cn, "indexes")
    stored = {s for s in all_names if dialect.fold_identifier(s) != s}
    if dialect.quoting or not stored:
        return manifest, dialect

    tables_by_schema = {}
    indexes_by_schema = {}
    for cn in cat_nodes:
        schema = _get(cn, "schema")
        tables = tables_by_schema.setdefault(schema, {})
        indexes_by_schema.setdefault(schema, []).extend(_names(cn, "indexes"))
        if not (_get(cn, "meta") or {}).get("case_clash"):
            tables[_get(cn, "name")] = cn
    cat_schemas = list(tables_by_schema)

    def match(name, candidates):
        return _match_name(name, candidates, stored, dialect)

    out = copy.deepcopy(manifest)
    out_nodes = _get(out, "nodes")
    cat_of = {}
    for uid, n in out_nodes.items():
        schema = match(_get(n, "schema"), cat_schemas)
        _set(n, "schema", schema)
        tables = tables_by_schema.get(schema, {})
        name = match(_get(n, "name"), list(tables))
        _set(n, "name", name)
        renamed = _get(n, "renamed_from")
        if renamed is not None:
            renamed = match(renamed, list(tables))
            _set(n, "renamed_from", renamed)
        cat_of[uid] = tables.get(name) or tables.get(renamed)

    for uid, n in out_nodes.items():
        cn = cat_of[uid]
        cols = _names(cn, "columns")

        def respell_cols(obj, field, candidates):
            _set(obj, field, [match(x, candidates) for x in _list(obj, field)])

        for c in _list(n, "columns"):
            _set(c, "name", match(_get(c, "name"), cols))
            renamed = _get(c, "renamed_from")
            if renamed is not None:
                _set(c, "renamed_from", match(renamed, cols))
        keys = _key_names(cn)
        pk = _get(n, "primary_key")
        for k in ([pk] if pk is not None else []) + _list(n, "unique_keys"):
            _set(k, "name", match(_get(k, "name"), keys))
            respell_cols(k, "columns", cols)
        checks = _names(cn, "checks")
        for k in _list(n, "checks"):
            _set(k, "name", match(_get(k, "name"), checks))
        fks = _names(cn, "foreign_keys")
        for k in _list(n, "foreign_keys"):
            _set(k, "name", match(_get(k, "name"), fks))
            respell_cols(k, "columns", cols)
            ref_cols = _names(cat_of.get(_get(k, "ref_unique_id")), "columns")
            respell_cols(k, "referenced_columns", ref_cols)
        idx = indexes_by_schema.get(_get(n, "schema"), [])
        for i in _list(n, "indexes"):
            _set(i, "name", match(_get(i, "name"), idx))
            respell_cols(i, "columns", cols)

    return out, dialect.with_stored_names(stored)


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CAST = re.compile(r"(.*)::[A-Za-z0-9_ ]+(\([^()]*\))?", re.S)
_PORTABLE_DEFAULTS = {
    "current_timestamp": "CURRENT_TIMESTAMP",
    "current_date": "CURRENT_DATE",
    "true": "TRUE",
    "false": "FALSE",
}
_PHYSICAL_SPECIAL = {
    "DOUBLE PRECISION": "float64",
    "TIMESTAMP WITH TIME ZONE": "timestamp_tz",
}


def _encloses(text):
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i != len(text) - 1:
                return False
    return True


def _yes(v):
    if isinstance(v, bool):
        return v
    return str(v).upper() == "YES"


def _validated(v):
    return v is None or _yes(v)


def _action(v):
    if v is None:
        return "no_action"
    return v.lower().replace(" ", "_")


def _group(rows, keyf):
    out = {}
    for r in rows:
        out.setdefault(keyf(r), []).append(r)
    return out


def _ordinal(r):
    return r["ordinal_position"]


class BaseDialect:
    name = "ansi"
    variant = None
    capabilities = Capabilities()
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
    _SIZED_TYPES = {"string": "VARCHAR", "char": "CHAR", "binary": "VARBINARY"}

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self.manifest = None
        self._stored_names = frozenset()

    # -- hooks --------------------------------------------------------------

    def bind(self, manifest):
        self.manifest = manifest
        return self

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT.fullmatch(name)
                and name.upper() not in self.RESERVED
                and name not in self._stored_names):
            return name
        return (self.quote_open
                + name.replace(self.quote_close, self.quote_close * 2)
                + self.quote_close)

    def fold_identifier(self, name):
        return name

    def with_stored_names(self, names):
        new = copy.copy(self)
        new._stored_names = self._stored_names | frozenset(names)
        return new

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
        if name in self._SIMPLE_TYPES:
            return self._SIMPLE_TYPES[name]
        if name in self._SIZED_TYPES:
            length = _get(t, "length")
            base = self._SIZED_TYPES[name]
            return base if length is None else f"{base}({length})"
        if name == "decimal":
            return f"DECIMAL({_get(t, 'precision')},{_get(t, 'scale')})"
        raise UnsupportedOperation(
            f"type {type_text} is not supported on {self.capabilities.dialect}")

    def normalize_physical(self, text):
        t = re.sub(r"\s+", " ", text.strip().upper())
        return re.sub(r"\s*([(),])\s*", r"\1", t)

    def logical_type(self, physical):
        ts = _ts()
        norm = self.normalize_physical(physical)
        text = None
        for pattern, logical in self.physical_aliases.items():
            m = re.fullmatch(pattern, norm)
            if m:
                text = m.expand(logical)
                break
        if text is None:
            text = _PHYSICAL_SPECIAL.get(norm, norm.lower())
        return ts.format_type(ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        return _PORTABLE_DEFAULTS.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        t = str(raw).strip()
        if _encloses(t):
            t = t[1:-1].strip()
        m = _CAST.fullmatch(t)
        if m:
            t = m.group(1).strip()
        if t.lower() in _PORTABLE_DEFAULTS:
            return t.lower()
        return t

    def identity_clause(self, column):
        return "GENERATED BY DEFAULT AS IDENTITY"

    def mode_suffix(self, kind, mode):
        return " NOT ENFORCED" if mode == "informational" else ""

    def table_options(self, node):
        return ""

    def validate_physical(self, options):
        return [f"unknown physical option {k}" for k in options]

    # -- helpers ------------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def _fk_target(self, fk):
        uid = _get(fk, "ref_unique_id")
        nodes = _get(self.manifest, "nodes") or {}
        target = nodes.get(uid)
        if target is None:
            raise ValueError(
                f"foreign key target {uid} is not in the bound manifest")
        return target

    def _default_text(self, c):
        default = _get(c, "default")
        if _get(c, "default_sql", False):
            return default
        return self.render_default(default)

    def _table_constraints(self, n):
        items = []
        pk = _get(n, "primary_key")
        if pk is not None:
            items.append(("primary_key", pk))
        items += [("unique", k) for k in _list(n, "unique_keys")]
        items += [("check", k) for k in _list(n, "checks")]
        items += [("check", k) for k in self.accepted_value_checks(n)]
        items += [("foreign_key", k) for k in _list(n, "foreign_keys")]
        return items

    # -- renderers ----------------------------------------------------------

    def create_schema(self, schema, database=None):
        target = self.quote_identifier(schema)
        if database is not None:
            target = f"{self.quote_identifier(database)}.{target}"
        return [f"CREATE SCHEMA IF NOT EXISTS {target}"]

    def column_definition(self, c):
        parts = [self.quote_identifier(_get(c, "name")),
                 self.render_type(_get(c, "type"))]
        if _get(c, "identity"):
            parts.append(self.identity_clause(c))
        if _get(c, "default") is not None:
            parts.append(f"DEFAULT {self._default_text(c)}")
        if not _get(c, "nullable"):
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
        ref = self.relation(self._fk_target(k))
        refcols = self._cols(_list(k, "referenced_columns"))
        body = f"FOREIGN KEY ({cols}) REFERENCES {ref} ({refcols})"
        if self.capabilities.fk_actions and mode == "native":
            for label, field in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                a = _get(k, field)
                if a != "no_action":
                    body += f" {label} {a.upper().replace('_', ' ')}"
        return body

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        caps = self.capabilities
        rel = self.relation(n)
        items = [self.column_definition(c) for c in _list(n, "columns")]
        deferred = []
        for kind, k in self._table_constraints(n):
            if kind == "foreign_key" and not foreign_keys:
                continue
            mode = modes.get(_get(k, "name"))
            if mode not in ("native", "informational"):
                continue
            if caps.inline[kind]:
                items.append(
                    f"CONSTRAINT {self.quote_identifier(_get(k, 'name'))} "
                    f"{self.constraint_body(kind, k, mode)}{self.mode_suffix(kind, mode)}")
            else:
                deferred += self.add_constraint(n, kind, k, mode)
        stmts = [f"CREATE TABLE {rel} (\n  " + ",\n  ".join(items)
                 + "\n)" + self.table_options(n)]
        stmts += deferred
        stmts += self.comment_table(n)
        for c in _list(n, "columns"):
            stmts += self.comment_column(n, c)
        if indexes:
            for i in _list(n, "indexes"):
                stmts += self.create_index(n, i)
        return stmts

    def drop_table(self, n):
        return [f"DROP TABLE {self.relation(n)}"]

    def rename_table(self, n, new_name):
        if not self.capabilities.rename_table:
            raise UnsupportedOperation(
                f"rename_table is not supported on {self.capabilities.dialect}")
        return [f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"]

    def add_column(self, n, c):
        return [f"ALTER TABLE {self.relation(n)} ADD COLUMN {self.column_definition(c)}"]

    def drop_column(self, n, name):
        return [f"ALTER TABLE {self.relation(n)} DROP COLUMN {self.quote_identifier(name)}"]

    def rename_column(self, n, old, new):
        if not self.capabilities.rename_column:
            raise UnsupportedOperation(
                f"rename_column is not supported on {self.capabilities.dialect}")
        return [f"ALTER TABLE {self.relation(n)} RENAME COLUMN "
                f"{self.quote_identifier(old)} TO {self.quote_identifier(new)}"]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
            raise UnsupportedOperation(
                f"alter_column_type is not supported on {self.capabilities.dialect}")
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} SET DATA TYPE "
                f"{self.render_type(_get(c, 'type'))}"]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _get(c, "nullable") else "SET NOT NULL"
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
                f"adding a {kind} constraint is not supported on {self.capabilities.dialect}")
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
                f"drop_constraint is not supported on {self.capabilities.dialect}")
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
        tmp = copy.copy(new)
        tmp.name = f"{_get(new, 'name')}__dmt_new"
        columns = []
        for c in _list(new, "columns"):
            cc = copy.copy(c)
            cc.accepted_values = None
            columns.append(cc)
        tmp.columns = columns
        tmp.checks = list(_list(new, "checks")) + self.accepted_value_checks(new)
        stmts = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        old_names = set(_names(old, "columns"))
        shared = self._cols([c for c in _names(new, "columns") if c in old_names])
        tmp_rel = self.relation(tmp)
        stmts.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} "
                     f"FROM {self.relation(old)}")
        stmts += self.drop_table(old)
        stmts.append(f"ALTER TABLE {tmp_rel} RENAME TO "
                     f"{self.quote_identifier(_get(new, 'name'))}")
        for i in _list(new, "indexes"):
            stmts += self.create_index(new, i)
        return stmts

    def introspection_queries(self, schemas, database=None):
        isc = "information_schema"
        if database is not None:
            isc = f"{self.quote_identifier(database)}.information_schema"
        in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)

        def where(col):
            return f"LOWER({col}) IN ({in_list})"

        data_type = (
            "CASE WHEN character_maximum_length IS NOT NULL THEN data_type || '(' || "
            "CAST(character_maximum_length AS VARCHAR(20)) || ')' "
            "WHEN numeric_precision IS NOT NULL AND UPPER(data_type) IN ('DECIMAL', 'NUMERIC') "
            "THEN data_type || '(' || CAST(numeric_precision AS VARCHAR(20)) || ',' || "
            "CAST(numeric_scale AS VARCHAR(20)) || ')' ELSE data_type END")
        return {
            "tables": (
                "SELECT table_schema, table_name, CAST(NULL AS VARCHAR(4000)) AS comment "
                f"FROM {isc}.tables WHERE table_type = 'BASE TABLE' "
                f"AND {where('table_schema')}"),
            "columns": (
                "SELECT table_schema, table_name, column_name, ordinal_position, "
                f"{data_type} AS data_type, is_nullable, column_default, "
                "CAST(NULL AS VARCHAR(4000)) AS comment, is_identity "
                f"FROM {isc}.columns WHERE {where('table_schema')}"),
            "key_constraints": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, "
                "tc.constraint_type, kcu.column_name, kcu.ordinal_position "
                f"FROM {isc}.table_constraints tc JOIN {isc}.key_column_usage kcu "
                "ON kcu.constraint_schema = tc.constraint_schema "
                "AND kcu.constraint_name = tc.constraint_name "
                "AND kcu.table_schema = tc.table_schema AND kcu.table_name = tc.table_name "
                "WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') "
                f"AND {where('tc.table_schema')}"),
            "foreign_keys": (
                "SELECT kcu.table_schema, kcu.table_name, rc.constraint_name, "
                "kcu.column_name, kcu.ordinal_position, pk.table_schema AS ref_schema, "
                "pk.table_name AS ref_table, pk.column_name AS ref_column, "
                "rc.delete_rule AS on_delete, rc.update_rule AS on_update "
                f"FROM {isc}.referential_constraints rc "
                f"JOIN {isc}.key_column_usage kcu "
                "ON kcu.constraint_schema = rc.constraint_schema "
                "AND kcu.constraint_name = rc.constraint_name "
                f"JOIN {isc}.key_column_usage pk "
                "ON pk.constraint_schema = rc.unique_constraint_schema "
                "AND pk.constraint_name = rc.unique_constraint_name "
                "AND pk.ordinal_position = kcu.position_in_unique_constraint "
                f"WHERE {where('kcu.table_schema')}"),
            "checks": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
                f"FROM {isc}.table_constraints tc JOIN {isc}.check_constraints cc "
                "ON cc.constraint_schema = tc.constraint_schema "
                "AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = 'CHECK' AND {where('tc.table_schema')}"),
            "indexes": (
                "SELECT table_schema, table_name, CAST(NULL AS VARCHAR(128)) AS index_name, "
                "FALSE AS is_unique, CAST(NULL AS VARCHAR(128)) AS column_name, "
                f"0 AS ordinal_position FROM {isc}.tables WHERE 1 = 0"),
        }

    def _clash_spelling(self, schema, name):
        return ".".join(f'"{p}"' if self.fold_identifier(p) != p else p
                        for p in (schema, name))

    def _catalog_column(self, mt, r):
        data_type = r["data_type"]
        try:
            logical = self.logical_type(data_type)
        except ValueError:
            logical = self.normalize_physical(data_type)
        raw = r.get("column_default")
        return mt.Column(
            name=r["column_name"],
            type=logical,
            nullable=_yes(r["is_nullable"]),
            default=self.normalize_default(raw),
            identity=_yes(r.get("is_identity")),
            description=r.get("comment") or "",
            meta={"physical_type": self.normalize_physical(data_type)},
            default_printed=None if raw is None else str(raw).strip(),
        )

    def build_catalog(self, rows):
        mt = _mt()

        def rows_of(name):
            return rows.get(name) or []

        def table_key(r):
            return (r["table_schema"], r["table_name"])

        def constraint_key(r):
            return (r["table_schema"], r["table_name"], r["constraint_name"],
                    r.get("constraint_id"))

        tables = []
        by_spelling = {}
        groups = {}
        for r in rows_of("tables"):
            node = mt.Node(resource_type="table", name=r["table_name"],
                           schema=r["table_schema"],
                           description=r.get("comment") or "")
            tables.append(node)
            by_spelling[table_key(r)] = node
            groups.setdefault(mt.relation_key(node), []).append(node)
        for key, group in groups.items():
            if len(group) > 1:
                written = sorted(self._clash_spelling(g.schema, g.name) for g in group)
                for g in group:
                    g.unique_id = f"table.{g.schema}.{g.name}"
                    g.meta["case_clash"] = list(written)
            else:
                group[0].unique_id = f"table.{key}"

        for tk, rs in _group(rows_of("columns"), table_key).items():
            node = by_spelling.get(tk)
            if node is None:
                continue
            for r in sorted(rs, key=_ordinal):
                node.columns.append(self._catalog_column(mt, r))

        for ck, rs in _group(rows_of("key_constraints"), constraint_key).items():
            node = by_spelling.get(ck[:2])
            if node is None:
                continue
            rs = sorted(rs, key=_ordinal)
            kc = mt.KeyConstraint(name=ck[2], columns=[r["column_name"] for r in rs])
            if rs[0]["constraint_type"].upper() == "PRIMARY KEY":
                node.primary_key = kc
            else:
                node.unique_keys.append(kc)

        unvalidated = {}
        for ck, rs in _group(rows_of("foreign_keys"), constraint_key).items():
            node = by_spelling.get(ck[:2])
            if node is None:
                continue
            rs = sorted(rs, key=_ordinal)
            first = rs[0]
            ref = mt.Node(schema=first["ref_schema"], name=first["ref_table"])
            node.foreign_keys.append(mt.ForeignKey(
                name=ck[2],
                columns=[r["column_name"] for r in rs],
                ref_unique_id=f"table.{mt.relation_key(ref)}",
                referenced_columns=[r["ref_column"] for r in rs],
                on_delete=_action(first.get("on_delete")),
                on_update=_action(first.get("on_update")),
            ))
            if not _validated(first.get("is_validated")):
                unvalidated.setdefault(id(node), ([], []))[0].append(ck[2])

        for r in rows_of("checks"):
            node = by_spelling.get(table_key(r))
            if node is None:
                continue
            node.checks.append(mt.Check(name=r["constraint_name"],
                                        expression=r["check_clause"]))
            if not _validated(r.get("is_validated")):
                unvalidated.setdefault(id(node), ([], []))[1].append(r["constraint_name"])

        index_key = (lambda r: (r["table_schema"], r["table_name"], r["index_name"]))
        for ik, rs in _group(rows_of("indexes"), index_key).items():
            node = by_spelling.get(ik[:2])
            if node is None:
                continue
            rs = sorted(rs, key=_ordinal)
            method = rs[0].get("method")
            opclass = [r.get("opclass") for r in rs]
            postgres = None
            if (method is not None and method != "btree") or any(
                    o is not None for o in opclass):
                postgres = {"method": method, "opclass": opclass}
            node.indexes.append(mt.Index(
                name=ik[2], columns=[r["column_name"] for r in rs],
                unique=_yes(rs[0]["is_unique"]), postgres=postgres))

        for node in tables:
            fks, checks = unvalidated.get(id(node), ([], []))
            if fks or checks:
                node.meta["unvalidated_constraints"] = sorted(fks) + sorted(checks)

        platform = None
        if any(k in rows for k in ("extensions", "opclasses", "schemas")):
            platform = {"postgres": {
                "extensions": [{"name": r["name"], "schema": r["schema"]}
                               for r in rows_of("extensions")],
                "opclasses": [{"name": r["name"], "schema": r["schema"],
                               "method": r["method"], "is_visible": r["is_visible"]}
                              for r in rows_of("opclasses")],
                "schemas": [r["schema_name"] for r in rows_of("schemas")],
            }}

        return mt.Manifest(project_name=None,
                           nodes={n.unique_id: n for n in tables},
                           platform=platform)

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        q = self.quote_identifier
        if kind == "not_null":
            return f"SELECT * FROM {rel} WHERE {q(_get(k, 'name'))} IS NULL"
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_get(k, 'expression')})"
        cols = [q(c) for c in _list(k, "columns")]
        col_list = ", ".join(cols)
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
        if kind == "foreign_key":
            ref = self.relation(self._fk_target(k))
            refcols = [q(c) for c in _list(k, "referenced_columns")]
            join = " AND ".join(f"p.{rc} = c.{cc}" for rc, cc in zip(refcols, cols))
            return (f"SELECT {col_list} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                    f"(SELECT 1 FROM {ref} p WHERE {join})")
        sql = (f"SELECT {col_list}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
               f"GROUP BY {col_list} HAVING COUNT(*) > 1")
        if kind == "primary_key":
            any_null = " OR ".join(f"{c} IS NULL" for c in cols)
            sql += f" UNION ALL SELECT {col_list}, 1 FROM {rel} WHERE {any_null}"
        return sql

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal,
                                     quote=self.quote_identifier)

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
