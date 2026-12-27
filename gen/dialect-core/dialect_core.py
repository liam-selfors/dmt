"""Dialect Core: capabilities, enforcement resolution and the ANSI base dialect."""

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
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load_dependency(module_name, slug):
    base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, module_name, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, module_name + ".py")
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    if is_pkg:
        spec = importlib.util.spec_from_file_location(
            module_name, path, submodule_search_locations=[os.path.dirname(path)])
    else:
        spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


mt = _load_dependency("manifest_types", "manifest-types")
ts = _load_dependency("type_system", "type-system")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _list(obj, name):
    return list(_get(obj, name) or [])


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def _replace(obj, **changes):
    if isinstance(obj, dict):
        out = dict(obj)
        out.update(changes)
        return out
    out = copy.copy(obj)
    for k, v in changes.items():
        setattr(out, k, v)
    return out


def _yes(value):
    if isinstance(value, str):
        return value.upper() == "YES"
    return bool(value)


def _validated(value):
    if value is None:
        return True
    return _yes(value)


def _ordinal(row):
    return int(row["ordinal_position"])


_KINDS = ("primary_key", "unique", "foreign_key", "check")


# ---------------------------------------------------------------------------
# Data types and errors
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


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
    if quote is None:
        def quote(s):
            return s
    entity = _get(node, "name")
    out = []
    for c in _list(node, "columns"):
        values = _get(c, "accepted_values")
        if values is None:
            continue
        col = _get(c, "name")
        rendered = ", ".join(_render_value(v, literal) for v in values)
        out.append(mt.Check(
            name=f"ck_{entity}_{col}_values",
            expression=f"{quote(col)} IN ({rendered})",
            enforcement="auto",
        ))
    return out


def resolve_enforcement(node, capabilities, *, strict=False):
    caps = capabilities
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
# Base dialect
# ---------------------------------------------------------------------------

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CAST = re.compile(r"(.*)::[A-Za-z0-9_ ]+(?:\([^()]*\))?", re.S)
_PORTABLE = ("current_timestamp", "current_date", "true", "false")


def _wraps_whole(s):
    if len(s) < 2 or s[0] != "(" or s[-1] != ")":
        return False
    depth = 0
    for i, ch in enumerate(s):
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
        "SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY FOREIGN KEY "
        "REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT UPDATE DELETE JOIN UNION "
        "ALL AND OR NOT NULL AS ON IN IS BY TO WITH VALUES INTO DESC ASC CASE WHEN THEN "
        "ELSE END DISTINCT HAVING LIMIT GRANT UNIQUE".split())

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

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self.manifest = None

    def bind(self, manifest):
        self.manifest = manifest
        return self

    def _ref_node(self, fk):
        uid = _get(fk, "ref_unique_id")
        if self.manifest is None:
            raise ValueError(f"cannot resolve foreign key target {uid}: dialect is not bound")
        node = (_get(self.manifest, "nodes") or {}).get(uid)
        if node is None:
            raise ValueError(f"foreign key target {uid} is not in the bound manifest")
        return node

    # -- hooks --------------------------------------------------------------

    def _quote(self, name):
        return self.quote_open + name.replace(self.quote_close, self.quote_close * 2) + self.quote_close

    def quote_identifier(self, name):
        if not self.quoting and _IDENT.fullmatch(name) and name.upper() not in self.RESERVED:
            return name
        return self._quote(name)

    def fold_identifier(self, name):
        return name

    def stored_name(self, name):
        if self.quote_identifier(name) != name:
            return name
        return self.fold_identifier(name)

    def with_stored_names(self, names):
        clone = copy.copy(self)
        stored = frozenset(names)
        inner = clone.quote_identifier

        def quote_identifier(name):
            if not clone.quoting and name in stored:
                return clone._quote(name)
            return inner(name)

        clone.quote_identifier = quote_identifier
        return clone

    def relation(self, node):
        parts = []
        database = _get(node, "database")
        if database:
            parts.append(database)
        parts.append(_get(node, "schema"))
        parts.append(_get(node, "name"))
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = ts.parse_type(type_text)
        tname = _get(t, "name")
        length = _get(t, "length")
        if tname in ("geography", "array", "struct"):
            raise UnsupportedOperation(f"type {type_text} is not supported on {self.name}")
        if tname == "string":
            return "VARCHAR" if length is None else f"VARCHAR({length})"
        if tname == "char":
            return f"CHAR({length})"
        if tname == "binary":
            return "VARBINARY" if length is None else f"VARBINARY({length})"
        if tname == "decimal":
            return f"DECIMAL({_get(t, 'precision')},{_get(t, 'scale')})"
        return self._SIMPLE_TYPES[tname]

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", text.upper().strip())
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
        return ts.format_type(ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        mapping = {
            "current_timestamp": "CURRENT_TIMESTAMP",
            "current_date": "CURRENT_DATE",
            "true": "TRUE",
            "false": "FALSE",
        }
        return mapping.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if _wraps_whole(s):
            s = s[1:-1].strip()
        m = _CAST.fullmatch(s)
        if m:
            s = m.group(1).strip()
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

    # -- renderers ----------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def create_schema(self, schema, database=None):
        target = self.quote_identifier(schema)
        if database is not None:
            target = f"{self.quote_identifier(database)}.{target}"
        return [f"CREATE SCHEMA IF NOT EXISTS {target}"]

    def _default_text(self, c):
        default = _get(c, "default")
        if _get(c, "default_sql"):
            return default
        return self.render_default(default)

    def column_definition(self, c):
        out = f"{self.quote_identifier(_get(c, 'name'))} {self.render_type(_get(c, 'type'))}"
        if _get(c, "identity"):
            out += " " + self.identity_clause(c)
        if _get(c, "default") is not None:
            out += f" DEFAULT {self._default_text(c)}"
        if not _get(c, "nullable"):
            out += " NOT NULL"
        return out

    def constraint_body(self, kind, k, mode="native"):
        if kind == "primary_key":
            return f"PRIMARY KEY ({self._cols(_list(k, 'columns'))})"
        if kind == "unique":
            return f"UNIQUE ({self._cols(_list(k, 'columns'))})"
        if kind == "check":
            return f"CHECK ({_get(k, 'expression')})"
        ref = self._ref_node(k)
        out = (f"FOREIGN KEY ({self._cols(_list(k, 'columns'))}) REFERENCES {self.relation(ref)} "
               f"({self._cols(_list(k, 'referenced_columns'))})")
        if self.capabilities.fk_actions and mode == "native":
            for label, attr in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                action = _get(k, attr)
                if action != "no_action":
                    out += f" {label} {action.upper().replace('_', ' ')}"
        return out

    def _table_constraints(self, n):
        out = []
        pk = _get(n, "primary_key")
        if pk is not None:
            out.append(("primary_key", pk))
        out += [("unique", k) for k in _list(n, "unique_keys")]
        out += [("check", k) for k in _list(n, "checks")]
        out += [("check", k) for k in self.accepted_value_checks(n)]
        out += [("foreign_key", k) for k in _list(n, "foreign_keys")]
        return out

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        caps = self.capabilities
        items = [self.column_definition(c) for c in _list(n, "columns")]
        after = []
        for kind, k in self._table_constraints(n):
            if kind == "foreign_key" and not foreign_keys:
                continue
            cname = _get(k, "name")
            mode = modes.get(cname)
            if mode is None or mode == "test":
                continue
            if caps.inline[kind]:
                items.append(f"CONSTRAINT {self.quote_identifier(cname)} "
                             f"{self.constraint_body(kind, k, mode)}{self.mode_suffix(kind, mode)}")
            else:
                after += self.add_constraint(n, kind, k, mode)
        stmts = [f"CREATE TABLE {self.relation(n)} (\n  " + ",\n  ".join(items) + "\n)"
                 + self.table_options(n)]
        stmts += after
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
            raise UnsupportedOperation(f"adding a {kind} to an existing table is not supported on {self.name}")
        stmt = (f"ALTER TABLE {self.relation(n)} ADD CONSTRAINT {self.quote_identifier(_get(k, 'name'))} "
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
        unique = "UNIQUE " if _get(i, "unique") else ""
        return [f"CREATE {unique}INDEX {self.quote_identifier(_get(i, 'name'))} ON {self.relation(n)} "
                f"({self._cols(_list(i, 'columns'))})"]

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
        privilege = _get(g, "privilege")
        return "ALL PRIVILEGES" if privilege == "all" else privilege.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [f"GRANT {priv} ON TABLE {rel} TO {self.quote_identifier(role)}" for role in _list(g, "to")]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [f"REVOKE {priv} ON TABLE {rel} FROM {self.quote_identifier(role)}" for role in _list(g, "to")]

    def rebuild_table(self, old, new, modes):
        name = _get(new, "name")
        checks = _list(new, "checks") + self.accepted_value_checks(new)
        columns = [_replace(c, accepted_values=None) for c in _list(new, "columns")]
        tmp = _replace(new, name=f"{name}__dmt_new", checks=checks, columns=columns)
        tmp_rel = self.relation(tmp)
        stmts = list(self.create_table(tmp, modes, foreign_keys=False, indexes=False))
        old_names = {_get(c, "name") for c in _list(old, "columns")}
        shared = self._cols([_get(c, "name") for c in columns if _get(c, "name") in old_names])
        stmts.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} FROM {self.relation(old)}")
        stmts += self.drop_table(old)
        stmts.append(f"ALTER TABLE {tmp_rel} RENAME TO {self.quote_identifier(name)}")
        for i in _list(new, "indexes"):
            stmts += self.create_index(new, i)
        return stmts

    # -- introspection ------------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        isch = "information_schema"
        if database is not None:
            isch = f"{self.quote_identifier(database)}.information_schema"
        in_list = ", ".join(f"UPPER({self.string_literal(s)})" for s in schemas)

        def flt(col):
            return f"UPPER({col}) IN ({in_list})"

        lit = self.string_literal
        data_type = (
            "CASE WHEN character_maximum_length IS NOT NULL THEN data_type || "
            f"{lit('(')} || CAST(character_maximum_length AS VARCHAR(20)) || {lit(')')} "
            f"WHEN UPPER(data_type) IN ({lit('DECIMAL')}, {lit('NUMERIC')}) THEN data_type || "
            f"{lit('(')} || CAST(numeric_precision AS VARCHAR(20)) || {lit(',')} || "
            f"CAST(numeric_scale AS VARCHAR(20)) || {lit(')')} ELSE data_type END"
        )
        return {
            "tables": (
                "SELECT table_schema, table_name, CAST(NULL AS VARCHAR(4000)) AS comment "
                f"FROM {isch}.tables WHERE table_type = {lit('BASE TABLE')} AND {flt('table_schema')}"
            ),
            "columns": (
                "SELECT table_schema, table_name, column_name, ordinal_position, "
                f"{data_type} AS data_type, is_nullable, column_default, "
                "CAST(NULL AS VARCHAR(4000)) AS comment, is_identity "
                f"FROM {isch}.columns WHERE {flt('table_schema')}"
            ),
            "key_constraints": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, tc.constraint_type, "
                "kcu.column_name, kcu.ordinal_position "
                f"FROM {isch}.table_constraints tc JOIN {isch}.key_column_usage kcu "
                "ON kcu.constraint_schema = tc.constraint_schema "
                "AND kcu.constraint_name = tc.constraint_name "
                "AND kcu.table_schema = tc.table_schema AND kcu.table_name = tc.table_name "
                f"WHERE tc.constraint_type IN ({lit('PRIMARY KEY')}, {lit('UNIQUE')}) "
                f"AND {flt('tc.table_schema')}"
            ),
            "foreign_keys": (
                "SELECT kcu.table_schema, kcu.table_name, kcu.constraint_name, kcu.column_name, "
                "kcu.ordinal_position, ref.table_schema AS ref_schema, ref.table_name AS ref_table, "
                "ref.column_name AS ref_column, rc.delete_rule AS on_delete, "
                "rc.update_rule AS on_update "
                f"FROM {isch}.referential_constraints rc "
                f"JOIN {isch}.key_column_usage kcu ON kcu.constraint_schema = rc.constraint_schema "
                "AND kcu.constraint_name = rc.constraint_name "
                f"JOIN {isch}.key_column_usage ref "
                "ON ref.constraint_schema = rc.unique_constraint_schema "
                "AND ref.constraint_name = rc.unique_constraint_name "
                "AND ref.ordinal_position = kcu.position_in_unique_constraint "
                f"WHERE {flt('kcu.table_schema')}"
            ),
            "checks": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
                f"FROM {isch}.table_constraints tc JOIN {isch}.check_constraints cc "
                "ON cc.constraint_schema = tc.constraint_schema "
                "AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = {lit('CHECK')} AND {flt('tc.table_schema')}"
            ),
            "indexes": (
                "SELECT CAST(NULL AS VARCHAR(255)) AS table_schema, "
                "CAST(NULL AS VARCHAR(255)) AS table_name, "
                "CAST(NULL AS VARCHAR(255)) AS index_name, "
                "CAST(NULL AS VARCHAR(3)) AS is_unique, "
                "CAST(NULL AS VARCHAR(255)) AS column_name, "
                "CAST(NULL AS INTEGER) AS ordinal_position "
                f"FROM {isch}.tables WHERE 1 = 0"
            ),
        }

    def _write_spelling(self, s):
        return f'"{s}"' if self.fold_identifier(s) != s else s

    def build_catalog(self, rows):
        # tables, with case-clash groups
        table_rows = rows.get("tables", [])
        spellings = {}
        for r in table_rows:
            probe = mt.Node(schema=r["table_schema"], name=r["table_name"])
            spellings.setdefault(mt.relation_key(probe), {})[(r["table_schema"], r["table_name"])] = True

        nodes = {}
        lookup = {}
        for r in table_rows:
            schema, name = r["table_schema"], r["table_name"]
            comment = r.get("comment")
            node = mt.Node(
                resource_type="table",
                name=name,
                schema=schema,
                description="" if comment is None else comment,
            )
            key = mt.relation_key(node)
            group = list(spellings[key])
            if len(group) > 1:
                node.unique_id = f"table.{schema}.{name}"
                node.meta["case_clash"] = [
                    f"{self._write_spelling(s)}.{self._write_spelling(t)}" for s, t in sorted(group)]
            else:
                node.unique_id = f"table.{key}"
            nodes[node.unique_id] = node
            lookup[(schema, name)] = node

        def node_of(r):
            return lookup.get((r["table_schema"], r["table_name"]))

        # columns
        per_node = {}
        for r in rows.get("columns", []):
            n = node_of(r)
            if n is not None:
                per_node.setdefault(n.unique_id, []).append(r)
        for uid, crows in per_node.items():
            for r in sorted(crows, key=_ordinal):
                data_type = r["data_type"]
                physical = self.normalize_physical(data_type)
                try:
                    logical = self.logical_type(data_type)
                except ValueError:
                    logical = physical
                raw_default = r.get("column_default")
                comment = r.get("comment")
                nodes[uid].columns.append(mt.Column(
                    name=r["column_name"],
                    type=logical,
                    nullable=_yes(r["is_nullable"]),
                    default=self.normalize_default(raw_default),
                    identity=_yes(r.get("is_identity")),
                    description="" if comment is None else comment,
                    meta={"physical_type": physical},
                    default_printed=None if raw_default is None else str(raw_default).strip(),
                ))

        def grouped(query, with_id):
            groups = {}
            for r in rows.get(query, []):
                n = node_of(r)
                if n is None:
                    continue
                name_key = r["index_name"] if query == "indexes" else r["constraint_name"]
                gkey = (n.unique_id, name_key, r.get("constraint_id") if with_id else None)
                groups.setdefault(gkey, []).append(r)
            return [(g[0], sorted(v, key=_ordinal)) for g, v in groups.items()]

        # keys
        for uid, krows in grouped("key_constraints", True):
            k = mt.KeyConstraint(name=krows[0]["constraint_name"],
                                 columns=[r["column_name"] for r in krows])
            if krows[0]["constraint_type"] == "PRIMARY KEY":
                nodes[uid].primary_key = k
            else:
                nodes[uid].unique_keys.append(k)

        def action(v):
            return "no_action" if v is None else v.lower().replace(" ", "_")

        unvalidated_fks = {}
        unvalidated_checks = {}

        # foreign keys
        for uid, frows in grouped("foreign_keys", True):
            first = frows[0]
            ref = mt.Node(schema=first["ref_schema"], name=first["ref_table"])
            fk = mt.ForeignKey(
                name=first["constraint_name"],
                columns=[r["column_name"] for r in frows],
                ref_unique_id=f"table.{mt.relation_key(ref)}",
                referenced_columns=[r["ref_column"] for r in frows],
                on_delete=action(first.get("on_delete")),
                on_update=action(first.get("on_update")),
            )
            nodes[uid].foreign_keys.append(fk)
            if not all(_validated(r.get("is_validated")) for r in frows):
                unvalidated_fks.setdefault(uid, []).append(fk.name)

        # checks
        for r in rows.get("checks", []):
            n = node_of(r)
            if n is None:
                continue
            n.checks.append(mt.Check(name=r["constraint_name"], expression=r["check_clause"]))
            if not _validated(r.get("is_validated")):
                unvalidated_checks.setdefault(n.unique_id, []).append(r["constraint_name"])

        # indexes
        for uid, irows in grouped("indexes", False):
            method = irows[0].get("method")
            opclass = [r.get("opclass") for r in irows]
            postgres = None
            if (method is not None and method != "btree") or any(o is not None for o in opclass):
                postgres = {"method": method, "opclass": opclass}
            nodes[uid].indexes.append(mt.Index(
                name=irows[0]["index_name"],
                columns=[r["column_name"] for r in irows],
                unique=_yes(irows[0]["is_unique"]),
                postgres=postgres,
            ))

        for uid in set(unvalidated_fks) | set(unvalidated_checks):
            nodes[uid].meta["unvalidated_constraints"] = (
                sorted(unvalidated_fks.get(uid, [])) + sorted(unvalidated_checks.get(uid, [])))

        platform = None
        if any(q in rows for q in ("extensions", "opclasses", "schemas")):
            platform = {"postgres": {
                "extensions": [{"name": r["name"], "schema": r["schema"]}
                               for r in rows.get("extensions", [])],
                "opclasses": [{"name": r["name"], "schema": r["schema"], "method": r["method"],
                               "is_visible": r["is_visible"]}
                              for r in rows.get("opclasses", [])],
                "schemas": [r["schema_name"] for r in rows.get("schemas", [])],
            }}

        return mt.Manifest(project_name=None, nodes=nodes, platform=platform)

    # -- tests and queries --------------------------------------------------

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
            ref = self._ref_node(k)
            ref_cols = [self.quote_identifier(c) for c in _list(k, "referenced_columns")]
            join = " AND ".join(f"p.{rc} = c.{cc}" for rc, cc in zip(ref_cols, cols))
            return (f"SELECT {col_list} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                    f"(SELECT 1 FROM {self.relation(ref)} p WHERE {join})")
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
# align_names
# ---------------------------------------------------------------------------

def _unique(values):
    return list(dict.fromkeys(v for v in values if v is not None))


def _catalog_names(cn):
    names = [_get(cn, "schema"), _get(cn, "name")]
    names += [_get(c, "name") for c in _list(cn, "columns")]
    pk = _get(cn, "primary_key")
    if pk is not None:
        names.append(_get(pk, "name"))
    names += [_get(k, "name") for k in _list(cn, "unique_keys")]
    names += [_get(k, "name") for k in _list(cn, "checks")]
    names += [_get(k, "name") for k in _list(cn, "foreign_keys")]
    names += [_get(k, "name") for k in _list(cn, "indexes")]
    return [s for s in names if s is not None]


def align_names(manifest, catalog, dialect):
    if dialect.quoting:
        return manifest, dialect
    fold = dialect.fold_identifier
    cnodes = list((_get(catalog, "nodes") or {}).values())
    stored = set()
    for cn in cnodes:
        stored.update(s for s in _catalog_names(cn) if fold(s) != s)
    if not stored:
        return manifest, dialect

    clash = {}
    for cn in cnodes:
        spellings = _get(_get(cn, "meta") or {}, "case_clash")
        if spellings:
            clash[mt.relation_key(cn)] = spellings

    desired = _get(manifest, "nodes") or {}
    for n in desired.values():
        if _get(n, "resource_type") != "entity":
            continue
        keys = [mt.relation_key(n)]
        renamed = _get(n, "renamed_from")
        if renamed is not None:
            keys.append(mt.relation_key(_replace(n, name=renamed)))
        for fk in _list(n, "foreign_keys"):
            target = desired.get(_get(fk, "ref_unique_id"))
            if target is not None:
                keys.append(mt.relation_key(target))
        for key in keys:
            if key in clash:
                raise ValueError(
                    f"tables {', '.join(clash[key])} differ only in case; dmt can't manage them")

    def match(name, candidates):
        if name is None or name in candidates:
            return name
        ci = [c for c in candidates if c.lower() == name.lower()]
        if len(ci) == 1:
            return ci[0]
        if len(ci) > 1:
            raise ValueError(
                f"{name} matches several catalog names that differ only in case: {', '.join(ci)}")
        if name in stored:
            return fold(name)
        return name

    cat_schemas = _unique(_get(cn, "schema") for cn in cnodes)
    tables_by_schema = {}
    indexes_by_schema = {}
    for cn in cnodes:
        schema = _get(cn, "schema")
        indexes_by_schema.setdefault(schema, []).extend(
            _get(i, "name") for i in _list(cn, "indexes"))
        if _get(_get(cn, "meta") or {}, "case_clash"):
            continue
        tables_by_schema.setdefault(schema, {})[_get(cn, "name")] = cn

    result = copy.deepcopy(manifest)
    rnodes = _get(result, "nodes") or {}

    matched = {}
    for uid, n in rnodes.items():
        schema = match(_get(n, "schema"), cat_schemas)
        _set(n, "schema", schema)
        tables = tables_by_schema.get(schema, {})
        name = match(_get(n, "name"), list(tables))
        _set(n, "name", name)
        renamed = _get(n, "renamed_from")
        if renamed is not None:
            renamed = match(renamed, list(tables))
            _set(n, "renamed_from", renamed)
        cn = tables.get(name)
        if cn is None and renamed is not None:
            cn = tables.get(renamed)
        matched[uid] = cn

    def column_names(cn):
        return _unique(_get(c, "name") for c in _list(cn, "columns")) if cn is not None else []

    def respell_list(obj, attr, candidates):
        _set(obj, attr, [match(c, candidates) for c in _list(obj, attr)])

    for uid, n in rnodes.items():
        cn = matched[uid]
        ccols = column_names(cn)
        for c in _list(n, "columns"):
            _set(c, "name", match(_get(c, "name"), ccols))
            if _get(c, "renamed_from") is not None:
                _set(c, "renamed_from", match(_get(c, "renamed_from"), ccols))

        if cn is not None:
            ckeys = _unique(
                ([_get(_get(cn, "primary_key"), "name")] if _get(cn, "primary_key") is not None else [])
                + [_get(k, "name") for k in _list(cn, "unique_keys")])
            cchecks = _unique(_get(k, "name") for k in _list(cn, "checks"))
            cfks = _unique(_get(k, "name") for k in _list(cn, "foreign_keys"))
        else:
            ckeys, cchecks, cfks = [], [], []

        keys = _list(n, "unique_keys")
        pk = _get(n, "primary_key")
        if pk is not None:
            keys = [pk] + keys
        for k in keys:
            _set(k, "name", match(_get(k, "name"), ckeys))
            respell_list(k, "columns", ccols)

        for k in _list(n, "checks"):
            _set(k, "name", match(_get(k, "name"), cchecks))

        for fk in _list(n, "foreign_keys"):
            _set(fk, "name", match(_get(fk, "name"), cfks))
            respell_list(fk, "columns", ccols)
            ref_cols = column_names(matched.get(_get(fk, "ref_unique_id")))
            respell_list(fk, "referenced_columns", ref_cols)

        cindexes = _unique(indexes_by_schema.get(_get(n, "schema"), []))
        for i in _list(n, "indexes"):
            _set(i, "name", match(_get(i, "name"), cindexes))
            respell_list(i, "columns", ccols)

    return result, dialect.with_stored_names(stored)
