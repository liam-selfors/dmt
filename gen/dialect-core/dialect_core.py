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
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            raise ImportError("no directory named gen above " + __file__)
        d = parent
    return os.path.dirname(d)


def _load(slug, modname):
    base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    current = sys.modules.get(modname)
    if current is not None and os.path.realpath(getattr(current, "__file__", None) or "") == path:
        return current
    spec = importlib.util.spec_from_file_location(modname, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


mt = _load("manifest-types", "manifest_types")
ts = _load("type-system", "type_system")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _list(obj, key):
    return _get(obj, key) or []


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _with(obj, **changes):
    new = copy.copy(obj)
    for key, value in changes.items():
        _set(new, key, value)
    return new


def _yes(v):
    return v if isinstance(v, bool) else str(v).strip().upper() == "YES"


def _ord(row):
    return int(row.get("ordinal_position"))


def _action(v):
    return "no_action" if v is None else str(v).lower().replace(" ", "_")


# ---------------------------------------------------------------------------
# Public data types and errors
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


_KINDS = ("primary_key", "unique", "foreign_key", "check")


@dataclasses.dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: dict = dataclasses.field(default_factory=lambda: {k: ["native"] for k in _KINDS})
    defaults: dict = dataclasses.field(default_factory=lambda: {k: "native" for k in _KINDS})
    inline: dict = dataclasses.field(default_factory=lambda: {k: True for k in _KINDS})
    alter_add: dict = dataclasses.field(default_factory=lambda: {k: True for k in _KINDS})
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


def _render_value(v, literal):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, int):
        return str(v)
    return literal(v)


def accepted_value_checks(node, *, literal=sql_string, quote=None):
    q = quote or (lambda s: s)
    entity = _get(node, "name")
    out = []
    for c in _list(node, "columns"):
        values = _get(c, "accepted_values")
        if values is None:
            continue
        name = _get(c, "name")
        rendered = ", ".join(_render_value(v, literal) for v in values)
        out.append(mt.Check(name=f"ck_{entity}_{name}_values",
                            expression=f"{q(name)} IN ({rendered})",
                            enforcement="auto"))
    return out


def _node_constraints(node, avc):
    out = []
    pk = _get(node, "primary_key")
    if pk is not None:
        out.append(("primary_key", pk))
    out += [("unique", k) for k in _list(node, "unique_keys")]
    out += [("foreign_key", k) for k in _list(node, "foreign_keys")]
    out += [("check", k) for k in _list(node, "checks")]
    out += [("check", k) for k in avc]
    return out


def resolve_enforcement(node, capabilities, *, strict=False):
    caps = capabilities
    result = ResolvedEnforcement()
    for kind, k in _node_constraints(node, accepted_value_checks(node)):
        name = _get(k, "name")
        requested = _get(k, "enforcement") or "auto"
        if requested == "auto":
            mode = caps.defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in caps.modes[kind]:
            mode = requested
        else:
            result.errors.append(
                f"{name}: {requested} enforcement of {kind} is not supported on {caps.dialect}")
            mode = "test"
        if strict and mode == "test":
            result.errors.append(
                f"{name}: {kind} can only be enforced by dmt test on {caps.dialect} (strict_constraints)")
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


# ---------------------------------------------------------------------------
# align_names (R-DCORE-016, R-DCORE-017)
# ---------------------------------------------------------------------------

def _align(name, candidates, stored, dialect):
    if name is None or name in candidates:
        return name
    matches = sorted({c for c in candidates if c.lower() == name.lower()})
    if len(matches) > 1:
        raise ValueError(
            f"{name} matches several names that differ only in case: {', '.join(matches)}")
    if matches:
        return matches[0]
    return dialect.fold_identifier(name) if name in stored else name


def _names(obj, field):
    return [_get(x, "name") for x in _list(obj, field)]


def _key_names(cn):
    return [_get(k, "name") for k in [_get(cn, "primary_key")] + _list(cn, "unique_keys")
            if k is not None]


def _catalog_names(cn):
    return ([_get(cn, "schema"), _get(cn, "name")] + _names(cn, "columns") + _key_names(cn)
            + _names(cn, "checks") + _names(cn, "foreign_keys") + _names(cn, "indexes"))


def align_names(manifest, catalog, dialect):
    if dialect.quoting:
        return manifest, dialect
    cat_nodes = list((_get(catalog, "nodes") or {}).values())
    stored = set()
    for cn in cat_nodes:
        for s in _catalog_names(cn):
            if dialect.fold_identifier(s) != s:
                stored.add(s)
    if not stored:
        return manifest, dialect

    clashes = {}
    for cn in cat_nodes:
        spellings = _get(_get(cn, "meta") or {}, "case_clash")
        if spellings:
            clashes[mt.relation_key(cn)] = spellings

    new = copy.deepcopy(manifest)
    nodes = _get(new, "nodes") or {}
    for node in nodes.values():
        rf = _get(node, "renamed_from")
        keys = [mt.relation_key(node)]
        if rf is not None:
            keys.append(mt.relation_key(_with(node, name=rf)))
        for rk in keys:
            if rk in clashes:
                raise ValueError(
                    f"tables {', '.join(clashes[rk])} differ only in case; dmt can't manage them")

    cat_schemas = []
    tables_by_schema = {}
    indexes_by_schema = {}
    cat_tables = {}
    for cn in cat_nodes:
        schema = _get(cn, "schema")
        if schema not in cat_schemas:
            cat_schemas.append(schema)
        indexes_by_schema.setdefault(schema, []).extend(_names(cn, "indexes"))
        if mt.relation_key(cn) not in clashes:
            tables_by_schema.setdefault(schema, []).append(_get(cn, "name"))
            cat_tables[(schema, _get(cn, "name"))] = cn

    def match(name, candidates):
        return _align(name, candidates, stored, dialect)

    targets = {}
    for uid, node in nodes.items():
        schema = match(_get(node, "schema"), cat_schemas)
        _set(node, "schema", schema)
        tnames = tables_by_schema.get(schema, [])
        name = match(_get(node, "name"), tnames)
        _set(node, "name", name)
        rf = match(_get(node, "renamed_from"), tnames)
        _set(node, "renamed_from", rf)
        targets[uid] = cat_tables.get((schema, name)) or cat_tables.get((schema, rf))

    for uid, node in nodes.items():
        cn = targets[uid]
        cols = _names(cn, "columns")

        def colmap(names, cands=cols):
            return [match(x, cands) for x in names or []]

        for c in _list(node, "columns"):
            _set(c, "name", match(_get(c, "name"), cols))
            _set(c, "renamed_from", match(_get(c, "renamed_from"), cols))
        key_names = _key_names(cn)
        for k in [_get(node, "primary_key")] + _list(node, "unique_keys"):
            if k is None:
                continue
            _set(k, "name", match(_get(k, "name"), key_names))
            _set(k, "columns", colmap(_get(k, "columns")))
        check_names = _names(cn, "checks")
        for k in _list(node, "checks"):
            _set(k, "name", match(_get(k, "name"), check_names))
        fk_names = _names(cn, "foreign_keys")
        for k in _list(node, "foreign_keys"):
            _set(k, "name", match(_get(k, "name"), fk_names))
            _set(k, "columns", colmap(_get(k, "columns")))
            ref_cols = _names(targets.get(_get(k, "ref_unique_id")), "columns")
            _set(k, "referenced_columns", colmap(_get(k, "referenced_columns"), ref_cols))
        index_names = indexes_by_schema.get(_get(node, "schema"), [])
        for i in _list(node, "indexes"):
            _set(i, "name", match(_get(i, "name"), index_names))
            _set(i, "columns", colmap(_get(i, "columns")))

    return new, dialect.with_stored_names(stored)


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CAST = re.compile(r"::[A-Za-z0-9_ ]+(?:\([^()]*\))?$")
_PORTABLE = ("current_timestamp", "current_date", "true", "false")
_SIMPLE_TYPES = {
    "smallint": "SMALLINT", "integer": "INTEGER", "bigint": "BIGINT",
    "float32": "REAL", "float64": "DOUBLE PRECISION", "boolean": "BOOLEAN",
    "date": "DATE", "time": "TIME", "timestamp": "TIMESTAMP",
    "timestamp_tz": "TIMESTAMP WITH TIME ZONE", "json": "JSON", "uuid": "UUID",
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
            if depth == 0 and i < len(s) - 1:
                return False
    return True


class BaseDialect:
    name = "ansi"
    variant = None
    capabilities = Capabilities()
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}
    manifest = None
    _stored_names = frozenset()
    RESERVED = frozenset("""
        SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY FOREIGN
        KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT UPDATE DELETE
        JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH VALUES INTO DESC ASC
        CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT GRANT UNIQUE
    """.split())

    def __init__(self, *, quoting=False):
        self.quoting = quoting

    def bind(self, manifest):
        self.manifest = manifest
        return self

    # -- hooks --------------------------------------------------------------

    def quote_identifier(self, name):
        if (not self.quoting and name not in self._stored_names
                and _IDENT.fullmatch(name) and name.upper() not in self.RESERVED):
            return name
        return self.quote_open + name.replace(self.quote_close, self.quote_close * 2) + self.quote_close

    def fold_identifier(self, name):
        return name

    def with_stored_names(self, names):
        new = copy.copy(self)
        new._stored_names = frozenset(self._stored_names) | frozenset(names)
        return new

    def relation(self, node):
        parts = [_get(node, "schema"), _get(node, "name")]
        database = _get(node, "database")
        if database:
            parts.insert(0, database)
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = ts.parse_type(type_text)
        name = _get(t, "name")
        length = _get(t, "length")
        if name in ("geography", "array", "struct"):
            raise UnsupportedOperation(f"type {type_text} is not supported on {self.name}")
        if name == "string":
            return "VARCHAR" if length is None else f"VARCHAR({length})"
        if name == "binary":
            return "VARBINARY" if length is None else f"VARBINARY({length})"
        if name == "char":
            return f"CHAR({length})"
        if name == "decimal":
            return f"DECIMAL({_get(t, 'precision')},{_get(t, 'scale')})"
        return _SIMPLE_TYPES[name]

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", text.strip().upper())
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        for pattern, logical in self.physical_aliases.items():
            m = re.search(pattern, p)
            if m:
                text = m.expand(logical)
                break
        else:
            text = {"DOUBLE PRECISION": "float64",
                    "TIMESTAMP WITH TIME ZONE": "timestamp_tz"}.get(p, p.lower())
        return ts.format_type(ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        s = str(text)
        return {"current_timestamp": "CURRENT_TIMESTAMP", "current_date": "CURRENT_DATE",
                "true": "TRUE", "false": "FALSE"}.get(s, s)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if _encloses(s):
            s = s[1:-1].strip()
        s = _CAST.sub("", s, count=1).strip()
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

    # -- helpers ------------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names or [])

    def _ref_node(self, ref_unique_id):
        nodes = _get(self.manifest, "nodes") or {}
        if ref_unique_id not in nodes:
            raise ValueError(f"foreign key target {ref_unique_id} is not in the bound manifest")
        return nodes[ref_unique_id]

    def _default_text(self, c):
        d = _get(c, "default")
        return str(d) if _get(c, "default_sql") else self.render_default(d)

    def _constraint_item(self, kind, k, m):
        return (f"CONSTRAINT {self.quote_identifier(_get(k, 'name'))} "
                f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}")

    # -- renderers ----------------------------------------------------------

    def create_schema(self, schema, database=None):
        prefix = "" if database is None else self.quote_identifier(database) + "."
        return [f"CREATE SCHEMA IF NOT EXISTS {prefix}{self.quote_identifier(schema)}"]

    def column_definition(self, c):
        s = f"{self.quote_identifier(_get(c, 'name'))} {self.render_type(_get(c, 'type'))}"
        if _get(c, "identity"):
            s += " " + self.identity_clause(c)
        if _get(c, "default") is not None:
            s += " DEFAULT " + self._default_text(c)
        if not _get(c, "nullable", True):
            s += " NOT NULL"
        return s

    def constraint_body(self, kind, k, mode="native"):
        cols = self._cols(_get(k, "columns"))
        if kind == "primary_key":
            return f"PRIMARY KEY ({cols})"
        if kind == "unique":
            return f"UNIQUE ({cols})"
        if kind == "check":
            return f"CHECK ({_get(k, 'expression')})"
        ref = self.relation(self._ref_node(_get(k, "ref_unique_id")))
        s = f"FOREIGN KEY ({cols}) REFERENCES {ref} ({self._cols(_get(k, 'referenced_columns'))})"
        if self.capabilities.fk_actions and mode == "native":
            for clause, field in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                action = _get(k, field) or "no_action"
                if action != "no_action":
                    s += f" {clause} {action.upper().replace('_', ' ')}"
        return s

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        caps = self.capabilities
        columns = _list(n, "columns")
        items = [self.column_definition(c) for c in columns]
        constraints = []
        pk = _get(n, "primary_key")
        if pk is not None:
            constraints.append(("primary_key", pk))
        constraints += [("unique", k) for k in _list(n, "unique_keys")]
        constraints += [("check", k) for k in _list(n, "checks")]
        constraints += [("check", k) for k in self.accepted_value_checks(n)]
        if foreign_keys:
            constraints += [("foreign_key", k) for k in _list(n, "foreign_keys")]
        after = []
        for kind, k in constraints:
            m = modes.get(_get(k, "name"))
            if m not in ("native", "informational"):
                continue
            if caps.inline[kind]:
                items.append(self._constraint_item(kind, k, m))
            else:
                after += self.add_constraint(n, kind, k, m)
        out = [f"CREATE TABLE {self.relation(n)} (\n  " + ",\n  ".join(items) + "\n)"
               + self.table_options(n)]
        out += after
        out += self.comment_table(n)
        for c in columns:
            out += self.comment_column(n, c)
        if indexes:
            for i in _list(n, "indexes"):
                out += self.create_index(n, i)
        return out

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
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN {self.quote_identifier(_get(c, 'name'))} "
                f"SET DATA TYPE {self.render_type(_get(c, 'type'))}"]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _get(c, "nullable", True) else "SET NOT NULL"
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} {action}"]

    def alter_column_default(self, n, c):
        if _get(c, "default") is None:
            action = "DROP DEFAULT"
        else:
            action = "SET DEFAULT " + self._default_text(c)
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} {action}"]

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        if not self.capabilities.alter_add[kind]:
            raise UnsupportedOperation(f"adding a {kind} to an existing table is not supported on {self.name}")
        s = f"ALTER TABLE {self.relation(n)} ADD {self._constraint_item(kind, k, m)}"
        if not_valid:
            s += " NOT VALID"
        return [s]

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
        unique = "UNIQUE " if _get(i, "unique") else ""
        return [f"CREATE {unique}INDEX {self.quote_identifier(_get(i, 'name'))} ON "
                f"{self.relation(n)} ({self._cols(_get(i, 'columns'))})"]

    def drop_index(self, n, name):
        if not self.capabilities.indexes:
            return []
        return [f"DROP INDEX {self.quote_identifier(_get(n, 'schema'))}.{self.quote_identifier(name)}"]

    def comment_table(self, n):
        description = _get(n, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(description)}"]

    def comment_column(self, n, c):
        description = _get(c, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON COLUMN {self.relation(n)}.{self.quote_identifier(_get(c, 'name'))} "
                f"IS {self.string_literal(description)}"]

    def _privilege(self, g):
        p = _get(g, "privilege")
        return "ALL PRIVILEGES" if p == "all" else p.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        return [f"GRANT {self._privilege(g)} ON TABLE {self.relation(n)} TO {self.quote_identifier(r)}"
                for r in _list(g, "to")]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        return [f"REVOKE {self._privilege(g)} ON TABLE {self.relation(n)} FROM {self.quote_identifier(r)}"
                for r in _list(g, "to")]

    def rebuild_table(self, old, new, modes):
        name = _get(new, "name")
        tmp = _with(new,
                    name=f"{name}__dmt_new",
                    checks=list(_list(new, "checks")) + self.accepted_value_checks(new),
                    columns=[_with(c, accepted_values=None) for c in _list(new, "columns")])
        out = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        old_names = set(_names(old, "columns"))
        shared = self._cols([x for x in _names(new, "columns") if x in old_names])
        tmp_rel = self.relation(tmp)
        out.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} FROM {self.relation(old)}")
        out += self.drop_table(old)
        out.append(f"ALTER TABLE {tmp_rel} RENAME TO {self.quote_identifier(name)}")
        for i in _list(new, "indexes"):
            out += self.create_index(new, i)
        return out

    # -- introspection ------------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        isch = ("" if database is None else self.quote_identifier(database) + ".") + "information_schema"
        in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
        return {
            "tables": (
                f"SELECT table_schema, table_name, NULL AS \"comment\" FROM {isch}.tables "
                f"WHERE table_type = 'BASE TABLE' AND LOWER(table_schema) IN ({in_list})"),
            "columns": (
                f"SELECT table_schema, table_name, column_name, ordinal_position, data_type, "
                f"is_nullable, column_default, NULL AS \"comment\", is_identity FROM {isch}.columns "
                f"WHERE LOWER(table_schema) IN ({in_list})"),
            "key_constraints": (
                f"SELECT tc.table_schema, tc.table_name, tc.constraint_name, tc.constraint_type, "
                f"kcu.column_name, kcu.ordinal_position FROM {isch}.table_constraints tc "
                f"JOIN {isch}.key_column_usage kcu ON kcu.constraint_schema = tc.constraint_schema "
                f"AND kcu.constraint_name = tc.constraint_name AND kcu.table_schema = tc.table_schema "
                f"AND kcu.table_name = tc.table_name "
                f"WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') "
                f"AND LOWER(tc.table_schema) IN ({in_list})"),
            "foreign_keys": (
                f"SELECT kcu.table_schema, kcu.table_name, kcu.constraint_name, kcu.column_name, "
                f"kcu.ordinal_position, ref.table_schema AS ref_schema, ref.table_name AS ref_table, "
                f"ref.column_name AS ref_column, rc.delete_rule AS on_delete, rc.update_rule AS on_update "
                f"FROM {isch}.referential_constraints rc "
                f"JOIN {isch}.key_column_usage kcu ON kcu.constraint_schema = rc.constraint_schema "
                f"AND kcu.constraint_name = rc.constraint_name "
                f"JOIN {isch}.key_column_usage ref ON ref.constraint_schema = rc.unique_constraint_schema "
                f"AND ref.constraint_name = rc.unique_constraint_name "
                f"AND ref.ordinal_position = kcu.position_in_unique_constraint "
                f"WHERE LOWER(kcu.table_schema) IN ({in_list})"),
            "checks": (
                f"SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
                f"FROM {isch}.table_constraints tc JOIN {isch}.check_constraints cc "
                f"ON cc.constraint_schema = tc.constraint_schema AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = 'CHECK' AND LOWER(tc.table_schema) IN ({in_list})"),
            "indexes": (
                f"SELECT table_schema, table_name, NULL AS index_name, NULL AS is_unique, "
                f"NULL AS column_name, NULL AS ordinal_position FROM {isch}.tables WHERE 1 = 0"),
        }

    def _clash_spelling(self, schema, name):
        return ".".join(f'"{p}"' if self.fold_identifier(p) != p else p for p in (schema, name))

    def _catalog_column(self, r):
        dt = r.get("data_type")
        physical = self.normalize_physical(dt)
        try:
            logical = self.logical_type(dt)
        except Exception:
            logical = physical
        raw = r.get("column_default")
        return mt.Column(
            name=r.get("column_name"), type=logical, nullable=_yes(r.get("is_nullable")),
            default=self.normalize_default(raw), identity=_yes(r.get("is_identity")),
            description=r.get("comment") or "", meta={"physical_type": physical},
            default_printed=None if raw is None else str(raw).strip())

    def build_catalog(self, rows):
        def bucket(query):
            out = {}
            for r in rows.get(query) or []:
                out.setdefault((r.get("table_schema"), r.get("table_name")), []).append(r)
            return out

        def groups(rs):
            out = {}
            for r in rs:
                out.setdefault((r.get("constraint_name"), r.get("constraint_id")), []).append(r)
            return list(out.values())

        def ordered(rs, column="column_name"):
            return [r.get(column) for r in sorted(rs, key=_ord)]

        columns_b = bucket("columns")
        keys_b = bucket("key_constraints")
        fks_b = bucket("foreign_keys")
        checks_b = bucket("checks")
        indexes_b = bucket("indexes")

        table_rows = rows.get("tables") or []
        spellings = {}
        for r in table_rows:
            s, t = r.get("table_schema"), r.get("table_name")
            rk = mt.relation_key(mt.Node(schema=s, name=t))
            spellings.setdefault(rk, set()).add((s, t))

        nodes = {}
        for r in table_rows:
            s, t = r.get("table_schema"), r.get("table_name")
            rk = mt.relation_key(mt.Node(schema=s, name=t))
            meta = {}
            uid = f"table.{rk}"
            if len(spellings[rk]) > 1:
                uid = f"table.{s}.{t}"
                meta["case_clash"] = sorted(self._clash_spelling(*p) for p in spellings[rk])
            key = (s, t)
            node = mt.Node(
                unique_id=uid, resource_type="table", name=t, schema=s,
                description=r.get("comment") or "", meta=meta,
                columns=[self._catalog_column(c) for c in sorted(columns_b.get(key, []), key=_ord)])
            for g in groups(keys_b.get(key, [])):
                k = mt.KeyConstraint(name=g[0].get("constraint_name"), columns=ordered(g))
                if g[0].get("constraint_type") == "PRIMARY KEY":
                    node.primary_key = k
                else:
                    node.unique_keys.append(k)
            unvalidated_fks = []
            for g in groups(fks_b.get(key, [])):
                first = g[0]
                ref_rk = mt.relation_key(mt.Node(schema=first.get("ref_schema"), name=first.get("ref_table")))
                fk = mt.ForeignKey(
                    name=first.get("constraint_name"), columns=ordered(g),
                    ref_unique_id=f"table.{ref_rk}", referenced_columns=ordered(g, "ref_column"),
                    on_delete=_action(first.get("on_delete")), on_update=_action(first.get("on_update")))
                node.foreign_keys.append(fk)
                if first.get("is_validated") is not None and not _yes(first.get("is_validated")):
                    unvalidated_fks.append(fk.name)
            unvalidated_checks = []
            for c in checks_b.get(key, []):
                node.checks.append(mt.Check(name=c.get("constraint_name"), expression=c.get("check_clause")))
                if c.get("is_validated") is not None and not _yes(c.get("is_validated")):
                    unvalidated_checks.append(c.get("constraint_name"))
            index_groups = {}
            for i in indexes_b.get(key, []):
                index_groups.setdefault(i.get("index_name"), []).append(i)
            for name, g in index_groups.items():
                node.indexes.append(mt.Index(name=name, columns=ordered(g), unique=_yes(g[0].get("is_unique"))))
            if unvalidated_fks or unvalidated_checks:
                node.meta["unvalidated_constraints"] = sorted(unvalidated_fks) + sorted(unvalidated_checks)
            nodes[uid] = node
        return mt.Manifest(project_name=None, nodes=nodes)

    # -- tests and queries --------------------------------------------------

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
            ref = self.relation(self._ref_node(_get(k, "ref_unique_id")))
            joins = " AND ".join(f"p.{q(rc)} = c.{c}"
                                 for rc, c in zip(_list(k, "referenced_columns"), cols))
            return (f"SELECT {col_list} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                    f"(SELECT 1 FROM {ref} p WHERE {joins})")
        s = (f"SELECT {col_list}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
             f"GROUP BY {col_list} HAVING COUNT(*) > 1")
        if kind == "primary_key":
            any_null = " OR ".join(f"{c} IS NULL" for c in cols)
            s += f" UNION ALL SELECT {col_list}, 1 FROM {rel} WHERE {any_null}"
        return s

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal, quote=self.quote_identifier)

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
