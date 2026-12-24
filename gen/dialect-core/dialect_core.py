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
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(modname)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


_mt = _load("manifest-types", "manifest_types")
_ts = _load("type-system", "type_system")


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _list(obj, key):
    return list(_get(obj, key) or [])


# ---------------------------------------------------------------------------
# Data types and errors
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


_KINDS = ("primary_key", "unique", "foreign_key", "check")


def _per_kind(value):
    return lambda: {k: (list(value) if isinstance(value, list) else value) for k in _KINDS}


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: Dict[str, List[str]] = field(default_factory=_per_kind(["native"]))
    defaults: Dict[str, str] = field(default_factory=_per_kind("native"))
    inline: Dict[str, bool] = field(default_factory=_per_kind(True))
    alter_add: Dict[str, bool] = field(default_factory=_per_kind(True))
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
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, int):
        return str(v)
    return literal(v)


def accepted_value_checks(node, *, literal=sql_string, quote=None):
    entity = _get(node, "name")
    checks = []
    for c in _list(node, "columns"):
        values = _get(c, "accepted_values")
        if values is None:
            continue
        col = _get(c, "name")
        qcol = quote(col) if quote else col
        rendered = ", ".join(_render_value(v, literal) for v in values)
        checks.append(_mt.Check(
            name=f"ck_{entity}_{col}_values",
            expression=f"{qcol} IN ({rendered})",
            enforcement="auto",
        ))
    return checks


def _constraints(node, avc):
    items = []
    pk = _get(node, "primary_key")
    if pk is not None:
        items.append(("primary_key", pk))
    items.extend(("unique", k) for k in _list(node, "unique_keys"))
    items.extend(("foreign_key", k) for k in _list(node, "foreign_keys"))
    items.extend(("check", k) for k in _list(node, "checks"))
    items.extend(("check", k) for k in avc)
    return items


def resolve_enforcement(node, capabilities, *, strict=False):
    result = ResolvedEnforcement()
    dialect = capabilities.dialect
    for kind, k in _constraints(node, accepted_value_checks(node)):
        name = _get(k, "name")
        requested = _get(k, "enforcement") or "auto"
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
# Helpers for catalog building
# ---------------------------------------------------------------------------

def _yes(v):
    return str(v).upper() in ("YES", "TRUE")


def _validated(v):
    return v is None or _yes(v)


def _table_key(schema, table):
    return (str(schema).lower(), str(table).lower())


def _group(rows, name_field, by_id):
    groups = {}
    for r in rows:
        key = (_table_key(_get(r, "table_schema"), _get(r, "table_name")),
               _get(r, name_field),
               _get(r, "constraint_id") if by_id else None)
        groups.setdefault(key, []).append(r)
    for key, members in groups.items():
        members.sort(key=lambda r: int(_get(r, "ordinal_position")))
    return groups


_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CAST_RE = re.compile(r"(.*)::[A-Za-z0-9_ ]+(?:\([^()]*\))?", re.S)
_PORTABLE_DEFAULTS = ("current_timestamp", "current_date", "true", "false")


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


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

class BaseDialect:
    name = "ansi"
    variant = None
    capabilities = Capabilities()
    quote_open = '"'
    quote_close = '"'
    physical_aliases: Dict[str, str] = {}
    RESERVED = frozenset(
        "SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY FOREIGN KEY "
        "REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT UPDATE DELETE JOIN UNION "
        "ALL AND OR NOT NULL AS ON IN IS BY TO WITH VALUES INTO DESC ASC CASE WHEN THEN "
        "ELSE END DISTINCT HAVING LIMIT GRANT UNIQUE".split())

    BASE_TYPES = {
        "string": "VARCHAR", "char": "CHAR", "smallint": "SMALLINT",
        "integer": "INTEGER", "bigint": "BIGINT", "float32": "REAL",
        "float64": "DOUBLE PRECISION", "boolean": "BOOLEAN", "date": "DATE",
        "time": "TIME", "timestamp": "TIMESTAMP",
        "timestamp_tz": "TIMESTAMP WITH TIME ZONE", "binary": "VARBINARY",
        "json": "JSON", "uuid": "UUID",
    }

    DEFAULT_KEYWORDS = {
        "current_timestamp": "CURRENT_TIMESTAMP", "current_date": "CURRENT_DATE",
        "true": "TRUE", "false": "FALSE",
    }

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self._manifest = None

    def bind(self, manifest):
        self._manifest = manifest
        return self

    # -- hooks ------------------------------------------------------------

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT_RE.match(name)
                and name.upper() not in self.RESERVED):
            return name
        return self.quote_open + name.replace(self.quote_close, self.quote_close * 2) + self.quote_close

    def relation(self, node):
        parts = [p for p in (_get(node, "database"), _get(node, "schema"), _get(node, "name")) if p]
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = _ts.parse_type(type_text)
        name = _get(t, "name")
        if name in ("geography", "array", "struct"):
            raise UnsupportedOperation(f"{self.name} does not support type {type_text}")
        if name == "decimal":
            return f"DECIMAL({_get(t, 'precision')},{_get(t, 'scale')})"
        base = self.BASE_TYPES[name]
        length = _get(t, "length")
        return base if length is None else f"{base}({length})"

    def normalize_physical(self, text):
        t = re.sub(r"\s+", " ", text.upper()).strip()
        return re.sub(r"\s*([(),])\s*", r"\1", t)

    def logical_type(self, physical):
        norm = self.normalize_physical(physical)
        for pattern, logical in self.physical_aliases.items():
            m = re.search(pattern, norm)
            if m:
                text = m.expand(logical)
                break
        else:
            if norm == "DOUBLE PRECISION":
                text = "float64"
            elif norm == "TIMESTAMP WITH TIME ZONE":
                text = "timestamp_tz"
            else:
                text = norm.lower()
        return _ts.format_type(_ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        key = str(text)
        return self.DEFAULT_KEYWORDS.get(key, key)

    def normalize_default(self, raw):
        if raw is None:
            return None
        t = str(raw).strip()
        if _enclosed(t):
            t = t[1:-1].strip()
        m = _CAST_RE.fullmatch(t)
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
        return [f"unknown physical option {k}" for k in (options or {})]

    # -- helpers ----------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def _default_text(self, c):
        default = _get(c, "default")
        if _get(c, "default_sql"):
            return str(default)
        return self.render_default(default)

    def _ref_node(self, k):
        uid = _get(k, "ref_unique_id")
        nodes = None if self._manifest is None else (_get(self._manifest, "nodes") or {})
        node = None if nodes is None else nodes.get(uid)
        if node is None:
            raise ValueError(f"cannot resolve foreign key target {uid}")
        return node

    def _unsupported(self, what):
        raise UnsupportedOperation(f"{what} is not supported on {self.name}")

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal, quote=self.quote_identifier)

    # -- renderers --------------------------------------------------------

    def create_schema(self, schema, database=None):
        prefix = f"{self.quote_identifier(database)}." if database else ""
        return [f"CREATE SCHEMA IF NOT EXISTS {prefix}{self.quote_identifier(schema)}"]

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
        ref = self.relation(self._ref_node(k))
        body = f"FOREIGN KEY ({cols}) REFERENCES {ref} ({self._cols(_list(k, 'referenced_columns'))})"
        if self.capabilities.fk_actions and mode == "native":
            for clause, attr in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                action = _get(k, attr) or "no_action"
                if action != "no_action":
                    body += f" {clause} {action.upper().replace('_', ' ')}"
        return body

    def _table_constraints(self, n):
        items = []
        pk = _get(n, "primary_key")
        if pk is not None:
            items.append(("primary_key", pk))
        items.extend(("unique", k) for k in _list(n, "unique_keys"))
        items.extend(("check", k) for k in _list(n, "checks"))
        items.extend(("check", k) for k in self.accepted_value_checks(n))
        items.extend(("foreign_key", k) for k in _list(n, "foreign_keys"))
        return items

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        items = [self.column_definition(c) for c in _list(n, "columns")]
        post = []
        for kind, k in self._table_constraints(n):
            if kind == "foreign_key" and not foreign_keys:
                continue
            name = _get(k, "name")
            mode = modes.get(name)
            if mode not in ("native", "informational"):
                continue
            if self.capabilities.inline[kind]:
                items.append(f"CONSTRAINT {self.quote_identifier(name)} "
                             f"{self.constraint_body(kind, k, mode)}{self.mode_suffix(kind, mode)}")
            else:
                post.extend(self.add_constraint(n, kind, k, mode))
        stmt = (f"CREATE TABLE {self.relation(n)} (\n"
                + ",\n".join("  " + i for i in items)
                + "\n)" + self.table_options(n))
        stmts = [stmt] + post + self.comment_table(n)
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
            self._unsupported("rename_table")
        return [f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"]

    def add_column(self, n, c):
        return [f"ALTER TABLE {self.relation(n)} ADD COLUMN {self.column_definition(c)}"]

    def drop_column(self, n, name):
        return [f"ALTER TABLE {self.relation(n)} DROP COLUMN {self.quote_identifier(name)}"]

    def rename_column(self, n, old, new):
        if not self.capabilities.rename_column:
            self._unsupported("rename_column")
        return [f"ALTER TABLE {self.relation(n)} RENAME COLUMN "
                f"{self.quote_identifier(old)} TO {self.quote_identifier(new)}"]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
            self._unsupported("alter_column_type")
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
            action = f"SET DEFAULT {self._default_text(c)}"
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} {action}"]

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        if not self.capabilities.alter_add[kind]:
            self._unsupported(f"adding a {kind} constraint")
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
            self._unsupported("drop_constraint")
        return [f"ALTER TABLE {self.relation(n)} DROP CONSTRAINT {self.quote_identifier(name)}"]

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
        return [f"DROP INDEX {self.quote_identifier(_get(n, 'schema'))}.{self.quote_identifier(name)}"]

    def comment_table(self, n):
        desc = _get(n, "description")
        if not self.capabilities.comments or not desc:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(desc)}"]

    def comment_column(self, n, c):
        desc = _get(c, "description")
        if not self.capabilities.comments or not desc:
            return []
        return [f"COMMENT ON COLUMN {self.relation(n)}.{self.quote_identifier(_get(c, 'name'))} "
                f"IS {self.string_literal(desc)}"]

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
        tmp = dataclasses.replace(
            new,
            name=f"{name}__dmt_new",
            checks=_list(new, "checks") + self.accepted_value_checks(new),
            columns=[dataclasses.replace(c, accepted_values=None) for c in _list(new, "columns")],
        )
        tmp_rel = self.relation(tmp)
        old_cols = {_get(c, "name") for c in _list(old, "columns")}
        shared = self._cols([_get(c, "name") for c in _list(new, "columns")
                             if _get(c, "name") in old_cols])
        stmts = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        stmts.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} FROM {self.relation(old)}")
        stmts.extend(self.drop_table(old))
        stmts.append(f"ALTER TABLE {tmp_rel} RENAME TO {self.quote_identifier(name)}")
        for i in _list(new, "indexes"):
            stmts.extend(self.create_index(new, i))
        return stmts

    # -- introspection ----------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        lit = self.string_literal
        prefix = f"{self.quote_identifier(database)}." if database else ""
        isch = f"{prefix}information_schema"
        in_list = ", ".join(lit(s.upper()) for s in schemas)

        def where(col):
            return f"UPPER({col}) IN ({in_list})"

        tables = (
            "SELECT table_schema, table_name, CAST(NULL AS VARCHAR) AS comment "
            f"FROM {isch}.tables WHERE table_type = {lit('BASE TABLE')} AND {where('table_schema')}"
        )
        columns = (
            "SELECT table_schema, table_name, column_name, ordinal_position, "
            "CASE WHEN character_maximum_length IS NOT NULL "
            f"THEN data_type || {lit('(')} || CAST(character_maximum_length AS VARCHAR) || {lit(')')} "
            f"WHEN UPPER(data_type) IN ({lit('DECIMAL')}, {lit('NUMERIC')}) "
            f"THEN data_type || {lit('(')} || CAST(numeric_precision AS VARCHAR) || {lit(',')} "
            f"|| CAST(numeric_scale AS VARCHAR) || {lit(')')} "
            "ELSE data_type END AS data_type, "
            "is_nullable, column_default, CAST(NULL AS VARCHAR) AS comment, is_identity "
            f"FROM {isch}.columns WHERE {where('table_schema')}"
        )
        key_constraints = (
            "SELECT tc.table_schema, tc.table_name, tc.constraint_name, tc.constraint_type, "
            "kcu.column_name, kcu.ordinal_position "
            f"FROM {isch}.table_constraints tc JOIN {isch}.key_column_usage kcu "
            "ON tc.constraint_schema = kcu.constraint_schema AND tc.constraint_name = kcu.constraint_name "
            "AND tc.table_schema = kcu.table_schema AND tc.table_name = kcu.table_name "
            f"WHERE tc.constraint_type IN ({lit('PRIMARY KEY')}, {lit('UNIQUE')}) "
            f"AND {where('tc.table_schema')}"
        )
        foreign_keys = (
            "SELECT kcu.table_schema, kcu.table_name, kcu.constraint_name, kcu.column_name, "
            "kcu.ordinal_position, ref.table_schema AS ref_schema, ref.table_name AS ref_table, "
            "ref.column_name AS ref_column, rc.delete_rule AS on_delete, rc.update_rule AS on_update "
            f"FROM {isch}.referential_constraints rc JOIN {isch}.key_column_usage kcu "
            "ON rc.constraint_schema = kcu.constraint_schema AND rc.constraint_name = kcu.constraint_name "
            f"JOIN {isch}.key_column_usage ref "
            "ON rc.unique_constraint_schema = ref.constraint_schema "
            "AND rc.unique_constraint_name = ref.constraint_name "
            "AND kcu.position_in_unique_constraint = ref.ordinal_position "
            f"WHERE {where('kcu.table_schema')}"
        )
        checks = (
            "SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
            f"FROM {isch}.table_constraints tc JOIN {isch}.check_constraints cc "
            "ON tc.constraint_schema = cc.constraint_schema AND tc.constraint_name = cc.constraint_name "
            f"WHERE tc.constraint_type = {lit('CHECK')} AND {where('tc.table_schema')}"
        )
        indexes = (
            "SELECT CAST(NULL AS VARCHAR) AS table_schema, CAST(NULL AS VARCHAR) AS table_name, "
            "CAST(NULL AS VARCHAR) AS index_name, CAST(NULL AS BOOLEAN) AS is_unique, "
            "CAST(NULL AS VARCHAR) AS column_name, CAST(NULL AS INTEGER) AS ordinal_position "
            f"FROM {isch}.tables WHERE 1 = 0"
        )
        return {
            "tables": tables, "columns": columns, "key_constraints": key_constraints,
            "foreign_keys": foreign_keys, "checks": checks, "indexes": indexes,
        }

    def build_catalog(self, rows):
        def get(name):
            return rows.get(name) or []

        nodes = {}
        by_key = {}
        unvalidated = {}
        for r in get("tables"):
            node = _mt.Node(
                resource_type="table",
                name=_get(r, "table_name"),
                schema=_get(r, "table_schema"),
                description=_get(r, "comment") or "",
                original_file_path=None,
            )
            node.unique_id = "table." + _mt.relation_key(node)
            nodes[node.unique_id] = node
            key = _table_key(node.schema, node.name)
            by_key[key] = node
            unvalidated[key] = ([], [])

        col_rows = sorted(get("columns"), key=lambda r: int(_get(r, "ordinal_position")))
        for r in col_rows:
            node = by_key.get(_table_key(_get(r, "table_schema"), _get(r, "table_name")))
            if node is None:
                continue
            dt = _get(r, "data_type")
            phys = self.normalize_physical(dt)
            try:
                typ = self.logical_type(dt)
            except ValueError:
                typ = phys
            node.columns.append(_mt.Column(
                name=_get(r, "column_name"),
                type=typ,
                nullable=_yes(_get(r, "is_nullable")),
                default=self.normalize_default(_get(r, "column_default")),
                identity=_yes(_get(r, "is_identity")),
                description=_get(r, "comment") or "",
                meta={"physical_type": phys},
            ))

        for (tkey, name, _cid), members in _group(get("key_constraints"), "constraint_name", True).items():
            node = by_key.get(tkey)
            if node is None:
                continue
            kc = _mt.KeyConstraint(name=name, columns=[_get(r, "column_name") for r in members])
            if _get(members[0], "constraint_type") == "PRIMARY KEY":
                node.primary_key = kc
            else:
                node.unique_keys.append(kc)

        for (tkey, name, _cid), members in _group(get("foreign_keys"), "constraint_name", True).items():
            node = by_key.get(tkey)
            if node is None:
                continue
            first = members[0]
            ref = _mt.Node(schema=_get(first, "ref_schema"), name=_get(first, "ref_table"))
            node.foreign_keys.append(_mt.ForeignKey(
                name=name,
                columns=[_get(r, "column_name") for r in members],
                ref_unique_id="table." + _mt.relation_key(ref),
                referenced_columns=[_get(r, "ref_column") for r in members],
                on_delete=(_get(first, "on_delete") or "no_action").lower().replace(" ", "_"),
                on_update=(_get(first, "on_update") or "no_action").lower().replace(" ", "_"),
            ))
            if not all(_validated(_get(r, "is_validated")) for r in members):
                unvalidated[tkey][0].append(name)

        for r in get("checks"):
            tkey = _table_key(_get(r, "table_schema"), _get(r, "table_name"))
            node = by_key.get(tkey)
            if node is None:
                continue
            name = _get(r, "constraint_name")
            node.checks.append(_mt.Check(name=name, expression=_get(r, "check_clause")))
            if not _validated(_get(r, "is_validated")):
                unvalidated[tkey][1].append(name)

        for (tkey, name, _cid), members in _group(get("indexes"), "index_name", False).items():
            node = by_key.get(tkey)
            if node is None:
                continue
            node.indexes.append(_mt.Index(
                name=name,
                columns=[_get(r, "column_name") for r in members],
                unique=_yes(_get(members[0], "is_unique")),
            ))

        for tkey, (fks, cks) in unvalidated.items():
            names = sorted(fks) + sorted(cks)
            if names:
                by_key[tkey].meta["unvalidated_constraints"] = names

        return _mt.Manifest(project_name=None, nodes=nodes)

    # -- queries ----------------------------------------------------------

    def integrity_query(self, n, kind, k):
        return getattr(self, f"_integrity_{kind}")(n, k)

    def _integrity_unique(self, n, k):
        rel = self.relation(n)
        cols = [self.quote_identifier(c) for c in _list(k, "columns")]
        cl = ", ".join(cols)
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
        return (f"SELECT {cl}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
                f"GROUP BY {cl} HAVING COUNT(*) > 1")

    def _integrity_primary_key(self, n, k):
        rel = self.relation(n)
        cols = [self.quote_identifier(c) for c in _list(k, "columns")]
        any_null = " OR ".join(f"{c} IS NULL" for c in cols)
        return (self._integrity_unique(n, k)
                + f" UNION ALL SELECT {', '.join(cols)}, 1 FROM {rel} WHERE {any_null}")

    def _integrity_foreign_key(self, n, k):
        rel = self.relation(n)
        ref = self.relation(self._ref_node(k))
        cols = [self.quote_identifier(c) for c in _list(k, "columns")]
        refs = [self.quote_identifier(c) for c in _list(k, "referenced_columns")]
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
        join = " AND ".join(f"p.{rc} = c.{c}" for rc, c in zip(refs, cols))
        return (f"SELECT {', '.join(cols)} FROM {rel} c WHERE {not_null} "
                f"AND NOT EXISTS (SELECT 1 FROM {ref} p WHERE {join})")

    def _integrity_check(self, n, k):
        return f"SELECT * FROM {self.relation(n)} WHERE NOT ({_get(k, 'expression')})"

    def _integrity_not_null(self, n, k):
        return f"SELECT * FROM {self.relation(n)} WHERE {self.quote_identifier(_get(k, 'name'))} IS NULL"

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
