"""Dialect core: capabilities, enforcement resolution and the ANSI base dialect."""

from __future__ import annotations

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
            return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        p = parent


def _load_dependency(slug, module_name):
    base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, module_name, "__init__.py")
    if os.path.isfile(pkg_init):
        path = pkg_init
        search = [os.path.dirname(pkg_init)]
    else:
        path = os.path.join(base, module_name + ".py")
        search = None
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_mt = _load_dependency("manifest-types", "manifest_types")
_ts = _load_dependency("type-system", "type_system")


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# ---------------------------------------------------------------------------
# Errors and data
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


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
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, int):
        return str(v)
    return literal(v)


def accepted_value_checks(node, *, literal=sql_string):
    out = []
    entity = _get(node, "name")
    for col in _get(node, "columns") or []:
        values = _get(col, "accepted_values")
        if values is None:
            continue
        cname = _get(col, "name")
        rendered = ", ".join(_render_value(v, literal) for v in values)
        out.append(_mt.Check(
            name=f"ck_{entity}_{cname}_values",
            expression=f"{cname} IN ({rendered})",
            enforcement="auto"))
    return out


def _resolution_order(node, avc):
    items = []
    pk = _get(node, "primary_key")
    if pk is not None:
        items.append(("primary_key", pk))
    items += [("unique", k) for k in _get(node, "unique_keys") or []]
    items += [("foreign_key", k) for k in _get(node, "foreign_keys") or []]
    items += [("check", k) for k in _get(node, "checks") or []]
    items += [("check", k) for k in avc]
    return items


def resolve_enforcement(node, capabilities, *, strict=False):
    dialect = _get(capabilities, "dialect")
    cap_modes = _get(capabilities, "modes")
    defaults = _get(capabilities, "defaults")
    result = ResolvedEnforcement()
    for kind, k in _resolution_order(node, accepted_value_checks(node)):
        name = _get(k, "name")
        requested = _get(k, "enforcement")
        if requested == "auto":
            mode = defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in cap_modes[kind]:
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


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DECLARED = ("native", "informational")
_PORTABLE_DEFAULTS = {
    "current_timestamp": "CURRENT_TIMESTAMP",
    "current_date": "CURRENT_DATE",
    "true": "TRUE",
    "false": "FALSE",
}


def _flag(value):
    if isinstance(value, str):
        return value.upper() == "YES"
    return bool(value)


def _action(value):
    if value is None:
        return "no_action"
    return value.lower().replace(" ", "_")


def _by_position(rows):
    return sorted(rows, key=lambda r: int(r["ordinal_position"]))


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
    simple_types = {
        "smallint": "SMALLINT", "integer": "INTEGER", "bigint": "BIGINT",
        "float32": "REAL", "float64": "DOUBLE PRECISION", "boolean": "BOOLEAN",
        "date": "DATE", "time": "TIME", "timestamp": "TIMESTAMP",
        "timestamp_tz": "TIMESTAMP WITH TIME ZONE", "json": "JSON", "uuid": "UUID",
    }
    length_types = {"string": "VARCHAR", "char": "CHAR", "binary": "VARBINARY"}

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self._manifest = None

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _unsupported(self, what):
        return UnsupportedOperation(f"{what} is not supported on {self.name}")

    def _ref_relation(self, unique_id):
        nodes = {} if self._manifest is None else _get(self._manifest, "nodes")
        if unique_id not in nodes:
            raise ValueError(f"foreign key target {unique_id} is not in the bound manifest")
        return self.relation(nodes[unique_id])

    # -- hooks ---------------------------------------------------------------

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT.match(name)
                and name.upper() not in self.RESERVED):
            return name
        return self.quote_open + name.replace(self.quote_close, self.quote_close * 2) + self.quote_close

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
        if tname in self.simple_types:
            return self.simple_types[tname]
        if tname in self.length_types:
            base = self.length_types[tname]
            length = _get(t, "length")
            return base if length is None else f"{base}({length})"
        if tname == "decimal":
            return f"DECIMAL({_get(t, 'precision')},{_get(t, 'scale')})"
        raise self._unsupported(f"type {type_text}")

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", text.strip().upper())
        return re.sub(r" ?([(),]) ?", r"\1", s)

    def _physical_patterns(self):
        pats = [(re.escape(p), logical) for logical, p in self.simple_types.items()]
        for logical, p in self.length_types.items():
            pats.append((re.escape(p), logical))
            pats.append((re.escape(p) + r"\((\d+)\)", logical + r"(\1)"))
        pats.append((r"DECIMAL\((\d+),(\d+)\)", r"decimal(\1,\2)"))
        return pats

    def logical_type(self, physical):
        norm = self.normalize_physical(physical)
        text = norm
        for pattern, logical in list(self.physical_aliases.items()) + self._physical_patterns():
            m = re.fullmatch(pattern, norm)
            if m:
                text = m.expand(logical)
                break
        return _ts.format_type(_ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        return _PORTABLE_DEFAULTS.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if s.startswith("(") and s.endswith(")"):
            s = s[1:-1].strip()
        s = re.sub(r"::[A-Za-z_][A-Za-z0-9_ ]*(\([^)]*\))?$", "", s).strip()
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

    # -- renderers -----------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def create_schema(self, schema, database=None):
        prefix = self.quote_identifier(database) + "." if database is not None else ""
        return [f"CREATE SCHEMA IF NOT EXISTS {prefix}{self.quote_identifier(schema)}"]

    def column_definition(self, c):
        text = f"{self.quote_identifier(_get(c, 'name'))} {self.render_type(_get(c, 'type'))}"
        if _get(c, "identity"):
            text += " " + self.identity_clause(c)
        default = _get(c, "default")
        if default is not None:
            text += f" DEFAULT {self.render_default(default)}"
        if not _get(c, "nullable"):
            text += " NOT NULL"
        return text

    def constraint_body(self, kind, k, mode="native"):
        if kind == "primary_key":
            return f"PRIMARY KEY ({self._cols(_get(k, 'columns'))})"
        if kind == "unique":
            return f"UNIQUE ({self._cols(_get(k, 'columns'))})"
        if kind == "check":
            return f"CHECK ({_get(k, 'expression')})"
        ref = self._ref_relation(_get(k, "ref_unique_id"))
        body = (f"FOREIGN KEY ({self._cols(_get(k, 'columns'))}) REFERENCES {ref} "
                f"({self._cols(_get(k, 'referenced_columns'))})")
        if _get(self.capabilities, "fk_actions") and mode == "native":
            for clause, attr in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                action = _get(k, attr)
                if action != "no_action":
                    body += f" {clause} {action.upper().replace('_', ' ')}"
        return body

    def _constraint_item(self, kind, k, mode):
        return (f"CONSTRAINT {self.quote_identifier(_get(k, 'name'))} "
                f"{self.constraint_body(kind, k, mode)}{self.mode_suffix(kind, mode)}")

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        caps = self.capabilities
        inline = _get(caps, "inline")
        items = [self.column_definition(c) for c in _get(n, "columns") or []]
        constraints = []
        pk = _get(n, "primary_key")
        if pk is not None:
            constraints.append(("primary_key", pk))
        constraints += [("unique", k) for k in _get(n, "unique_keys") or []]
        constraints += [("check", k) for k in _get(n, "checks") or []]
        constraints += [("check", k) for k in self.accepted_value_checks(n)]
        if foreign_keys:
            constraints += [("foreign_key", k) for k in _get(n, "foreign_keys") or []]
        after = []
        for kind, k in constraints:
            mode = modes.get(_get(k, "name"))
            if mode not in _DECLARED:
                continue
            if inline[kind]:
                items.append(self._constraint_item(kind, k, mode))
            else:
                after += self.add_constraint(n, kind, k, mode)
        stmt = (f"CREATE TABLE {self.relation(n)} (\n"
                + ",\n".join("  " + i for i in items)
                + "\n)" + self.table_options(n))
        stmts = [stmt] + after
        stmts += self.comment_table(n)
        for c in _get(n, "columns") or []:
            stmts += self.comment_column(n, c)
        if indexes:
            for i in _get(n, "indexes") or []:
                stmts += self.create_index(n, i)
        return stmts

    def drop_table(self, n):
        return [f"DROP TABLE {self.relation(n)}"]

    def rename_table(self, n, new_name):
        if not _get(self.capabilities, "rename_table"):
            raise self._unsupported("rename_table")
        return [f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"]

    def add_column(self, n, c):
        return [f"ALTER TABLE {self.relation(n)} ADD COLUMN {self.column_definition(c)}"]

    def drop_column(self, n, name):
        return [f"ALTER TABLE {self.relation(n)} DROP COLUMN {self.quote_identifier(name)}"]

    def rename_column(self, n, old, new):
        if not _get(self.capabilities, "rename_column"):
            raise self._unsupported("rename_column")
        return [f"ALTER TABLE {self.relation(n)} RENAME COLUMN "
                f"{self.quote_identifier(old)} TO {self.quote_identifier(new)}"]

    def alter_column_type(self, n, c, *, old=None):
        if not _get(self.capabilities, "alter_type"):
            raise self._unsupported("alter_column_type")
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} SET DATA TYPE "
                f"{self.render_type(_get(c, 'type'))}"]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _get(c, "nullable") else "SET NOT NULL"
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} {action}"]

    def alter_column_default(self, n, c):
        default = _get(c, "default")
        action = "DROP DEFAULT" if default is None else f"SET DEFAULT {self.render_default(default)}"
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} {action}"]

    def add_constraint(self, n, kind, k, m):
        if not _get(self.capabilities, "alter_add")[kind]:
            raise self._unsupported(f"adding a {kind} constraint")
        return [f"ALTER TABLE {self.relation(n)} ADD {self._constraint_item(kind, k, m)}"]

    def drop_constraint(self, n, kind, name):
        if not _get(self.capabilities, "drop_constraint"):
            raise self._unsupported("drop_constraint")
        return [f"ALTER TABLE {self.relation(n)} DROP CONSTRAINT {self.quote_identifier(name)}"]

    def add_constraint_warning(self, n, kind, k, m):
        return None

    def create_index(self, n, i):
        if not _get(self.capabilities, "indexes"):
            return []
        unique = "UNIQUE " if _get(i, "unique") else ""
        return [f"CREATE {unique}INDEX {self.quote_identifier(_get(i, 'name'))} "
                f"ON {self.relation(n)} ({self._cols(_get(i, 'columns'))})"]

    def drop_index(self, n, name):
        if not _get(self.capabilities, "indexes"):
            return []
        return [f"DROP INDEX {self.quote_identifier(_get(n, 'schema'))}.{self.quote_identifier(name)}"]

    def comment_table(self, n):
        description = _get(n, "description")
        if not _get(self.capabilities, "comments") or not description:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(description)}"]

    def comment_column(self, n, c):
        description = _get(c, "description")
        if not _get(self.capabilities, "comments") or not description:
            return []
        return [f"COMMENT ON COLUMN {self.relation(n)}.{self.quote_identifier(_get(c, 'name'))} "
                f"IS {self.string_literal(description)}"]

    def _privilege(self, g):
        privilege = _get(g, "privilege")
        return "ALL PRIVILEGES" if privilege == "all" else privilege.upper()

    def grant(self, n, g):
        if not _get(self.capabilities, "grants"):
            return []
        return [f"GRANT {self._privilege(g)} ON TABLE {self.relation(n)} TO {self.quote_identifier(r)}"
                for r in _get(g, "to") or []]

    def revoke(self, n, g):
        if not _get(self.capabilities, "grants"):
            return []
        return [f"REVOKE {self._privilege(g)} ON TABLE {self.relation(n)} FROM {self.quote_identifier(r)}"
                for r in _get(g, "to") or []]

    def rebuild_table(self, old, new, modes):
        new_name = _get(new, "name")
        tmp = copy.copy(new)
        tmp.name = f"{new_name}__dmt_new"
        # Materialise accepted-value checks under the new table's names so the
        # resolved modes (keyed by those names) still apply to the temp table.
        tmp.checks = list(_get(new, "checks") or []) + self.accepted_value_checks(new)
        columns = []
        for c in _get(new, "columns") or []:
            cc = copy.copy(c)
            cc.accepted_values = None
            columns.append(cc)
        tmp.columns = columns
        stmts = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        old_names = {_get(c, "name") for c in _get(old, "columns") or []}
        shared = self._cols([_get(c, "name") for c in _get(new, "columns") or []
                             if _get(c, "name") in old_names])
        stmts.append(f"INSERT INTO {self.relation(tmp)} ({shared}) "
                     f"SELECT {shared} FROM {self.relation(old)}")
        stmts += self.drop_table(old)
        stmts.append(f"ALTER TABLE {self.relation(tmp)} RENAME TO {self.quote_identifier(new_name)}")
        for i in _get(new, "indexes") or []:
            stmts += self.create_index(new, i)
        return stmts

    def introspection_queries(self, schemas, database=None):
        lit = self.string_literal
        info = (self.quote_identifier(database) + "." if database is not None else "") + "information_schema"
        in_schemas = ", ".join(lit(s.lower()) for s in schemas)
        return {
            "tables": (
                f"SELECT t.table_schema AS table_schema, t.table_name AS table_name, "
                f"CAST(NULL AS VARCHAR(1)) AS comment FROM {info}.tables t "
                f"WHERE LOWER(t.table_schema) IN ({in_schemas}) "
                f"AND t.table_type = {lit('BASE TABLE')}"),
            "columns": (
                f"SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
                f"c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
                f"CASE WHEN c.character_maximum_length IS NOT NULL THEN UPPER(c.data_type) || {lit('(')} "
                f"|| CAST(c.character_maximum_length AS VARCHAR(20)) || {lit(')')} "
                f"WHEN LOWER(c.data_type) IN ({lit('numeric')}, {lit('decimal')}) THEN {lit('DECIMAL(')} "
                f"|| CAST(c.numeric_precision AS VARCHAR(20)) || {lit(',')} "
                f"|| CAST(c.numeric_scale AS VARCHAR(20)) || {lit(')')} "
                f"ELSE UPPER(c.data_type) END AS data_type, "
                f"c.is_nullable AS is_nullable, c.column_default AS column_default, "
                f"CAST(NULL AS VARCHAR(1)) AS comment, c.is_identity AS is_identity "
                f"FROM {info}.columns c WHERE LOWER(c.table_schema) IN ({in_schemas})"),
            "key_constraints": (
                f"SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                f"tc.constraint_name AS constraint_name, tc.constraint_type AS constraint_type, "
                f"kcu.column_name AS column_name, kcu.ordinal_position AS ordinal_position "
                f"FROM {info}.table_constraints tc JOIN {info}.key_column_usage kcu "
                f"ON kcu.constraint_schema = tc.constraint_schema "
                f"AND kcu.constraint_name = tc.constraint_name AND kcu.table_name = tc.table_name "
                f"WHERE LOWER(tc.table_schema) IN ({in_schemas}) "
                f"AND tc.constraint_type IN ({lit('PRIMARY KEY')}, {lit('UNIQUE')})"),
            "foreign_keys": (
                f"SELECT kcu.table_schema AS table_schema, kcu.table_name AS table_name, "
                f"rc.constraint_name AS constraint_name, kcu.column_name AS column_name, "
                f"kcu.ordinal_position AS ordinal_position, rcu.table_schema AS ref_schema, "
                f"rcu.table_name AS ref_table, rcu.column_name AS ref_column, "
                f"rc.delete_rule AS on_delete, rc.update_rule AS on_update "
                f"FROM {info}.referential_constraints rc JOIN {info}.key_column_usage kcu "
                f"ON kcu.constraint_schema = rc.constraint_schema AND kcu.constraint_name = rc.constraint_name "
                f"JOIN {info}.key_column_usage rcu ON rcu.constraint_schema = rc.unique_constraint_schema "
                f"AND rcu.constraint_name = rc.unique_constraint_name "
                f"AND rcu.ordinal_position = kcu.position_in_unique_constraint "
                f"WHERE LOWER(kcu.table_schema) IN ({in_schemas})"),
            "checks": (
                f"SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                f"tc.constraint_name AS constraint_name, cc.check_clause AS check_clause "
                f"FROM {info}.table_constraints tc JOIN {info}.check_constraints cc "
                f"ON cc.constraint_schema = tc.constraint_schema AND cc.constraint_name = tc.constraint_name "
                f"WHERE LOWER(tc.table_schema) IN ({in_schemas}) AND tc.constraint_type = {lit('CHECK')}"),
            "indexes": (
                f"SELECT CAST(NULL AS VARCHAR(1)) AS table_schema, CAST(NULL AS VARCHAR(1)) AS table_name, "
                f"CAST(NULL AS VARCHAR(1)) AS index_name, CAST(NULL AS BOOLEAN) AS is_unique, "
                f"CAST(NULL AS VARCHAR(1)) AS column_name, CAST(NULL AS INTEGER) AS ordinal_position "
                f"FROM {info}.tables t WHERE 1 = 0"),
        }

    def build_catalog(self, rows):
        manifest = _mt.Manifest(project_name=None)
        nodes = {}

        def key(r):
            return (str(r["table_schema"]).lower(), str(r["table_name"]).lower())

        for r in rows.get("tables", []):
            node = _mt.Node(
                resource_type="table", name=r["table_name"], schema=r["table_schema"],
                description=r.get("comment") or "", original_file_path=None)
            node.unique_id = f"table.{_mt.relation_key(node)}"
            nodes[key(r)] = node
            manifest.nodes[node.unique_id] = node

        def grouped(name, by):
            groups = {}
            for r in rows.get(name, []):
                if key(r) in nodes:
                    groups.setdefault((key(r),) + tuple(r[b] for b in by), []).append(r)
            return [(g[0], _by_position(rs)) for g, rs in groups.items()]

        for r in _by_position([r for r in rows.get("columns", []) if key(r) in nodes]):
            data_type = r["data_type"]
            physical = self.normalize_physical(data_type)
            try:
                logical = self.logical_type(data_type)
            except ValueError:
                logical = physical
            nodes[key(r)].columns.append(_mt.Column(
                name=r["column_name"], type=logical, nullable=_flag(r.get("is_nullable")),
                default=self.normalize_default(r.get("column_default")),
                identity=_flag(r.get("is_identity")),
                description=r.get("comment") or "",
                meta={"physical_type": physical}))

        for tkey, rs in grouped("key_constraints", ("constraint_name",)):
            k = _mt.KeyConstraint(name=rs[0]["constraint_name"],
                                  columns=[r["column_name"] for r in rs])
            if rs[0]["constraint_type"] == "PRIMARY KEY":
                nodes[tkey].primary_key = k
            else:
                nodes[tkey].unique_keys.append(k)

        for tkey, rs in grouped("foreign_keys", ("constraint_name",)):
            ref = _mt.Node(resource_type="table", schema=rs[0]["ref_schema"], name=rs[0]["ref_table"])
            nodes[tkey].foreign_keys.append(_mt.ForeignKey(
                name=rs[0]["constraint_name"],
                columns=[r["column_name"] for r in rs],
                ref_unique_id=f"table.{_mt.relation_key(ref)}",
                referenced_columns=[r["ref_column"] for r in rs],
                on_delete=_action(rs[0].get("on_delete")),
                on_update=_action(rs[0].get("on_update"))))

        for r in rows.get("checks", []):
            if key(r) in nodes:
                nodes[key(r)].checks.append(_mt.Check(
                    name=r["constraint_name"], expression=r["check_clause"]))

        for tkey, rs in grouped("indexes", ("index_name",)):
            nodes[tkey].indexes.append(_mt.Index(
                name=rs[0]["index_name"], columns=[r["column_name"] for r in rs],
                unique=_flag(rs[0].get("is_unique"))))

        return manifest

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind in ("primary_key", "unique"):
            cols = [self.quote_identifier(c) for c in _get(k, "columns")]
            col_list = ", ".join(cols)
            not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
            sql = (f"SELECT {col_list}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
                   f"GROUP BY {col_list} HAVING COUNT(*) > 1")
            if kind == "primary_key":
                any_null = " OR ".join(f"{c} IS NULL" for c in cols)
                sql += f" UNION ALL SELECT {col_list}, 1 FROM {rel} WHERE {any_null}"
            return sql
        if kind == "foreign_key":
            ref = self._ref_relation(_get(k, "ref_unique_id"))
            child = [self.quote_identifier(c) for c in _get(k, "columns")]
            parent = [self.quote_identifier(c) for c in _get(k, "referenced_columns")]
            not_null = " AND ".join(f"{c} IS NOT NULL" for c in child)
            join = " AND ".join(f"p.{p} = c.{c}" for p, c in zip(parent, child))
            return (f"SELECT {', '.join(child)} FROM {rel} c WHERE {not_null} "
                    f"AND NOT EXISTS (SELECT 1 FROM {ref} p WHERE {join})")
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_get(k, 'expression')})"
        return f"SELECT * FROM {rel} WHERE {self.quote_identifier(_get(k, 'name'))} IS NULL"

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal)

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
