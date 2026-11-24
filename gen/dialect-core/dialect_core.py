"""Dialect core: capabilities, enforcement resolution and the ANSI base dialect."""

import copy
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

_DEPS: Dict[str, Any] = {}


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            raise ImportError("no gen directory above " + __file__)
        p = parent


def _load(slug, mod_name):
    if mod_name in _DEPS:
        return _DEPS[mod_name]
    base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, mod_name + ".py")
    pkg = os.path.join(base, mod_name, "__init__.py")
    if os.path.isfile(flat):
        path, search = flat, None
    else:
        path, search = pkg, [os.path.dirname(pkg)]
    real = os.path.realpath(path)
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        _DEPS[mod_name] = existing
        return existing
    spec = importlib.util.spec_from_file_location(
        mod_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    _DEPS[mod_name] = module
    return module


def _mt():
    return _load("manifest-types", "manifest_types")


def _ts():
    return _load("type-system", "type_system")


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# Errors and data
# ---------------------------------------------------------------------------


class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


def _all_kinds(value):
    return lambda: {
        "primary_key": copy.copy(value),
        "unique": copy.copy(value),
        "foreign_key": copy.copy(value),
        "check": copy.copy(value),
    }


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: Dict[str, List[str]] = field(default_factory=_all_kinds(["native"]))
    defaults: Dict[str, str] = field(default_factory=_all_kinds("native"))
    inline: Dict[str, bool] = field(default_factory=_all_kinds(True))
    alter_add: Dict[str, bool] = field(default_factory=_all_kinds(True))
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
    modes: Dict[str, str] = field(default_factory=dict)
    kinds: Dict[str, str] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Module functions
# ---------------------------------------------------------------------------


def sql_string(value):
    return "'" + value.replace("'", "''") + "'"


def _value_text(v, literal):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, str):
        return literal(v)
    if isinstance(v, float):
        return repr(v)
    return str(v)


def accepted_value_checks(node, *, literal=sql_string):
    Check = _mt().Check
    entity = _g(node, "name")
    out = []
    for c in _g(node, "columns"):
        values = _g(c, "accepted_values")
        if values is None:
            continue
        col = _g(c, "name")
        rendered = ", ".join(_value_text(v, literal) for v in values)
        out.append(
            Check(
                name=f"ck_{entity}_{col}_values",
                expression=f"{col} IN ({rendered})",
                enforcement="auto",
            )
        )
    return out


def resolve_enforcement(node, capabilities, *, strict=False):
    dialect = _g(capabilities, "dialect")
    allowed = _g(capabilities, "modes")
    defaults = _g(capabilities, "defaults")
    items = []
    pk = _g(node, "primary_key")
    if pk is not None:
        items.append(("primary_key", pk))
    items += [("unique", k) for k in _g(node, "unique_keys")]
    items += [("foreign_key", k) for k in _g(node, "foreign_keys")]
    items += [("check", k) for k in _g(node, "checks")]
    items += [("check", k) for k in accepted_value_checks(node)]
    result = ResolvedEnforcement()
    for kind, k in items:
        name = _g(k, "name")
        requested = _g(k, "enforcement")
        if requested == "auto":
            mode = defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in allowed[kind]:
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


def _flag(v):
    if isinstance(v, str):
        return v.upper() == "YES"
    return bool(v)


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PORTABLE_DEFAULTS = {
    "current_timestamp": "CURRENT_TIMESTAMP",
    "current_date": "CURRENT_DATE",
    "true": "TRUE",
    "false": "FALSE",
}
_CAST_RE = re.compile(r"::[A-Za-z_][A-Za-z0-9_ ]*(\([0-9, ]*\))?$")


def _outer_parens(s):
    if not (s.startswith("(") and s.endswith(")")):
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
    physical_aliases: Dict[str, str] = {}
    RESERVED = frozenset(
        "SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY "
        "FOREIGN KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT "
        "UPDATE DELETE JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH "
        "VALUES INTO DESC ASC CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT "
        "GRANT UNIQUE".split()
    )
    TYPE_NAMES = {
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

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self._manifest = None

    # -- binding ------------------------------------------------------------

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _ref_relation(self, unique_id):
        nodes = _g(self._manifest, "nodes", None) or {}
        target = nodes.get(unique_id)
        if target is None:
            raise ValueError(f"foreign key target {unique_id} is not in the bound manifest")
        return self.relation(target)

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
            + name.replace(self.quote_close, self.quote_close * 2)
            + self.quote_close
        )

    def relation(self, node):
        parts = [_g(node, "database"), _g(node, "schema"), _g(node, "name")]
        return ".".join(self.quote_identifier(p) for p in parts if p)

    def render_type(self, type_text):
        t = _ts().parse_type(type_text)
        tname = _g(t, "name")
        if tname not in self.TYPE_NAMES:
            raise UnsupportedOperation(
                f"type {type_text} is not supported on {self.name}"
            )
        base = self.TYPE_NAMES[tname]
        if tname == "decimal":
            return f"{base}({_g(t, 'precision')},{_g(t, 'scale')})"
        length = _g(t, "length")
        if length is not None:
            return f"{base}({length})"
        return base

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", text.upper().strip())
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        text = self.normalize_physical(physical)
        for pattern, logical in self.physical_aliases.items():
            m = re.match(pattern, text)
            if m:
                text = m.expand(logical)
                break
        ts = _ts()
        return ts.format_type(ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        return _PORTABLE_DEFAULTS.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if _outer_parens(s):
            s = s[1:-1].strip()
        s = _CAST_RE.sub("", s).strip()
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

    # -- helpers ------------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(x) for x in names)

    def _caps(self, key):
        return _g(self.capabilities, key)

    # -- renderers ----------------------------------------------------------

    def create_schema(self, schema, database=None):
        target = self.quote_identifier(schema)
        if database is not None:
            target = self.quote_identifier(database) + "." + target
        return [f"CREATE SCHEMA IF NOT EXISTS {target}"]

    def column_definition(self, c):
        out = f"{self.quote_identifier(_g(c, 'name'))} {self.render_type(_g(c, 'type'))}"
        if _g(c, "identity"):
            out += " " + self.identity_clause(c)
        default = _g(c, "default")
        if default is not None:
            out += f" DEFAULT {self.render_default(default)}"
        if not _g(c, "nullable"):
            out += " NOT NULL"
        return out

    def constraint_body(self, kind, k, mode="native"):
        cols = self._cols(_g(k, "columns", []))
        if kind == "primary_key":
            return f"PRIMARY KEY ({cols})"
        if kind == "unique":
            return f"UNIQUE ({cols})"
        if kind == "check":
            return f"CHECK ({_g(k, 'expression')})"
        ref = self._ref_relation(_g(k, "ref_unique_id"))
        out = (
            f"FOREIGN KEY ({cols}) REFERENCES {ref} "
            f"({self._cols(_g(k, 'referenced_columns'))})"
        )
        if self._caps("fk_actions") and mode == "native":
            for label, key in (("DELETE", "on_delete"), ("UPDATE", "on_update")):
                action = _g(k, key)
                if action != "no_action":
                    out += f" ON {label} {action.upper().replace('_', ' ')}"
        return out

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        items = [self.column_definition(c) for c in _g(n, "columns")]
        constraints = []
        pk = _g(n, "primary_key")
        if pk is not None:
            constraints.append(("primary_key", pk))
        constraints += [("unique", k) for k in _g(n, "unique_keys")]
        constraints += [("check", k) for k in _g(n, "checks")]
        constraints += [("check", k) for k in self.accepted_value_checks(n)]
        if foreign_keys:
            constraints += [("foreign_key", k) for k in _g(n, "foreign_keys")]
        inline = self._caps("inline")
        post = []
        for kind, k in constraints:
            mode = modes.get(_g(k, "name"))
            if mode not in ("native", "informational"):
                continue
            if inline[kind]:
                items.append(
                    f"CONSTRAINT {self.quote_identifier(_g(k, 'name'))} "
                    f"{self.constraint_body(kind, k, mode)}{self.mode_suffix(kind, mode)}"
                )
            else:
                post.extend(self.add_constraint(n, kind, k, mode))
        stmt = (
            f"CREATE TABLE {self.relation(n)} (\n"
            + ",\n".join("  " + i for i in items)
            + "\n)"
            + self.table_options(n)
        )
        out = [stmt] + post
        out += self.comment_table(n)
        for c in _g(n, "columns"):
            out += self.comment_column(n, c)
        if indexes:
            for i in _g(n, "indexes"):
                out += self.create_index(n, i)
        return out

    def drop_table(self, n):
        return [f"DROP TABLE {self.relation(n)}"]

    def rename_table(self, n, new_name):
        if not self._caps("rename_table"):
            raise UnsupportedOperation(f"rename_table is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"]

    def add_column(self, n, c):
        return [f"ALTER TABLE {self.relation(n)} ADD COLUMN {self.column_definition(c)}"]

    def drop_column(self, n, name):
        return [f"ALTER TABLE {self.relation(n)} DROP COLUMN {self.quote_identifier(name)}"]

    def rename_column(self, n, old, new):
        if not self._caps("rename_column"):
            raise UnsupportedOperation(f"rename_column is not supported on {self.name}")
        return [
            f"ALTER TABLE {self.relation(n)} RENAME COLUMN "
            f"{self.quote_identifier(old)} TO {self.quote_identifier(new)}"
        ]

    def alter_column_type(self, n, c, *, old=None):
        if not self._caps("alter_type"):
            raise UnsupportedOperation(f"alter_column_type is not supported on {self.name}")
        return [
            f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
            f"{self.quote_identifier(_g(c, 'name'))} SET DATA TYPE {self.render_type(_g(c, 'type'))}"
        ]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _g(c, "nullable") else "SET NOT NULL"
        return [
            f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
            f"{self.quote_identifier(_g(c, 'name'))} {action}"
        ]

    def alter_column_default(self, n, c):
        default = _g(c, "default")
        if default is None:
            action = "DROP DEFAULT"
        else:
            action = f"SET DEFAULT {self.render_default(default)}"
        return [
            f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
            f"{self.quote_identifier(_g(c, 'name'))} {action}"
        ]

    def add_constraint(self, n, kind, k, m):
        if not self._caps("alter_add")[kind]:
            raise UnsupportedOperation(
                f"adding a {kind} constraint is not supported on {self.name}"
            )
        return [
            f"ALTER TABLE {self.relation(n)} ADD CONSTRAINT "
            f"{self.quote_identifier(_g(k, 'name'))} "
            f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}"
        ]

    def drop_constraint(self, n, kind, name):
        if not self._caps("drop_constraint"):
            raise UnsupportedOperation(f"drop_constraint is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} DROP CONSTRAINT {self.quote_identifier(name)}"]

    def create_index(self, n, i):
        if not self._caps("indexes"):
            return []
        unique = "UNIQUE " if _g(i, "unique") else ""
        return [
            f"CREATE {unique}INDEX {self.quote_identifier(_g(i, 'name'))} "
            f"ON {self.relation(n)} ({self._cols(_g(i, 'columns'))})"
        ]

    def drop_index(self, n, name):
        if not self._caps("indexes"):
            return []
        return [
            f"DROP INDEX {self.quote_identifier(_g(n, 'schema'))}.{self.quote_identifier(name)}"
        ]

    def comment_table(self, n):
        desc = _g(n, "description")
        if not self._caps("comments") or not desc:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(desc)}"]

    def comment_column(self, n, c):
        desc = _g(c, "description")
        if not self._caps("comments") or not desc:
            return []
        return [
            f"COMMENT ON COLUMN {self.relation(n)}.{self.quote_identifier(_g(c, 'name'))} "
            f"IS {self.string_literal(desc)}"
        ]

    def _privilege(self, g):
        priv = _g(g, "privilege")
        return "ALL PRIVILEGES" if priv == "all" else priv.upper()

    def grant(self, n, g):
        if not self._caps("grants"):
            return []
        priv = self._privilege(g)
        return [
            f"GRANT {priv} ON TABLE {self.relation(n)} TO {self.quote_identifier(role)}"
            for role in _g(g, "to")
        ]

    def revoke(self, n, g):
        if not self._caps("grants"):
            return []
        priv = self._privilege(g)
        return [
            f"REVOKE {priv} ON TABLE {self.relation(n)} FROM {self.quote_identifier(role)}"
            for role in _g(g, "to")
        ]

    def rebuild_table(self, old, new, modes):
        name = _g(new, "name")
        tmp = copy.copy(new)
        tmp.name = f"{name}__dmt_new"
        # keep the accepted-value check names of `new` on the temporary table
        tmp.checks = list(_g(new, "checks")) + self.accepted_value_checks(new)
        columns = []
        for c in _g(new, "columns"):
            cc = copy.copy(c)
            cc.accepted_values = None
            columns.append(cc)
        tmp.columns = columns
        tmp_rel = self.relation(tmp)
        old_names = {_g(c, "name") for c in _g(old, "columns")}
        shared = self._cols(
            [_g(c, "name") for c in _g(new, "columns") if _g(c, "name") in old_names]
        )
        out = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        out.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} FROM {self.relation(old)}")
        out += self.drop_table(old)
        out.append(f"ALTER TABLE {tmp_rel} RENAME TO {self.quote_identifier(name)}")
        for i in _g(new, "indexes"):
            out += self.create_index(new, i)
        return out

    # -- introspection ------------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        lit = self.string_literal
        isc = "information_schema"
        if database is not None:
            isc = self.quote_identifier(database) + "." + isc
        in_schemas = ", ".join(lit(s.upper()) for s in schemas)
        base_table = lit("BASE TABLE")
        num = lambda col: f"CAST({col} AS VARCHAR(20))"  # noqa: E731
        dt = (
            f"CASE WHEN c.character_maximum_length IS NOT NULL THEN UPPER(c.data_type) || "
            f"{lit('(')} || {num('c.character_maximum_length')} || {lit(')')} "
            f"WHEN UPPER(c.data_type) IN ({lit('NUMERIC')}, {lit('DECIMAL')}) THEN UPPER(c.data_type) || "
            f"{lit('(')} || {num('c.numeric_precision')} || {lit(',')} || "
            f"{num('c.numeric_scale')} || {lit(')')} ELSE UPPER(c.data_type) END"
        )
        return {
            "tables": (
                f"SELECT t.table_schema, t.table_name, CAST(NULL AS VARCHAR(1)) AS comment "
                f"FROM {isc}.tables t WHERE t.table_type = {base_table} "
                f"AND UPPER(t.table_schema) IN ({in_schemas})"
            ),
            "columns": (
                f"SELECT c.table_schema, c.table_name, c.column_name, c.ordinal_position, "
                f"{dt} AS data_type, c.is_nullable, c.column_default, "
                f"CAST(NULL AS VARCHAR(1)) AS comment, c.is_identity "
                f"FROM {isc}.columns c JOIN {isc}.tables t "
                f"ON t.table_schema = c.table_schema AND t.table_name = c.table_name "
                f"WHERE t.table_type = {base_table} AND UPPER(c.table_schema) IN ({in_schemas})"
            ),
            "key_constraints": (
                f"SELECT tc.table_schema, tc.table_name, tc.constraint_name, tc.constraint_type, "
                f"kcu.column_name, kcu.ordinal_position "
                f"FROM {isc}.table_constraints tc JOIN {isc}.key_column_usage kcu "
                f"ON kcu.constraint_schema = tc.constraint_schema "
                f"AND kcu.constraint_name = tc.constraint_name "
                f"AND kcu.table_name = tc.table_name "
                f"WHERE tc.constraint_type IN ({lit('PRIMARY KEY')}, {lit('UNIQUE')}) "
                f"AND UPPER(tc.table_schema) IN ({in_schemas})"
            ),
            "foreign_keys": (
                f"SELECT tc.table_schema, tc.table_name, tc.constraint_name, kcu.column_name, "
                f"kcu.ordinal_position, rk.table_schema AS ref_schema, rk.table_name AS ref_table, "
                f"rk.column_name AS ref_column, rc.delete_rule AS on_delete, "
                f"rc.update_rule AS on_update "
                f"FROM {isc}.table_constraints tc JOIN {isc}.key_column_usage kcu "
                f"ON kcu.constraint_schema = tc.constraint_schema "
                f"AND kcu.constraint_name = tc.constraint_name "
                f"AND kcu.table_name = tc.table_name "
                f"JOIN {isc}.referential_constraints rc "
                f"ON rc.constraint_schema = tc.constraint_schema "
                f"AND rc.constraint_name = tc.constraint_name "
                f"JOIN {isc}.key_column_usage rk "
                f"ON rk.constraint_schema = rc.unique_constraint_schema "
                f"AND rk.constraint_name = rc.unique_constraint_name "
                f"AND rk.ordinal_position = kcu.position_in_unique_constraint "
                f"WHERE tc.constraint_type = {lit('FOREIGN KEY')} "
                f"AND UPPER(tc.table_schema) IN ({in_schemas})"
            ),
            "checks": (
                f"SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
                f"FROM {isc}.table_constraints tc JOIN {isc}.check_constraints cc "
                f"ON cc.constraint_schema = tc.constraint_schema "
                f"AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = {lit('CHECK')} "
                f"AND UPPER(tc.table_schema) IN ({in_schemas})"
            ),
            "indexes": (
                "SELECT CAST(NULL AS VARCHAR(1)) AS table_schema, "
                "CAST(NULL AS VARCHAR(1)) AS table_name, "
                "CAST(NULL AS VARCHAR(1)) AS index_name, "
                "CAST(NULL AS BOOLEAN) AS is_unique, "
                "CAST(NULL AS VARCHAR(1)) AS column_name, "
                "CAST(NULL AS INTEGER) AS ordinal_position "
                f"FROM {isc}.tables WHERE 1 = 0"
            ),
        }

    def build_catalog(self, rows):
        mt = _mt()

        def tkey(r):
            return (str(r["table_schema"]).lower(), str(r["table_name"]).lower())

        def ordered(rs):
            return sorted(rs, key=lambda r: int(r["ordinal_position"]))

        def grouped(rs, name_field):
            groups = {}
            for r in rs:
                groups.setdefault((tkey(r), r[name_field]), []).append(r)
            return [(k[0], k[1], ordered(v)) for k, v in groups.items()]

        def action(v):
            return "no_action" if v is None else str(v).lower().replace(" ", "_")

        by_key = {}
        nodes = {}
        for r in rows.get("tables", []):
            node = mt.Node(
                resource_type="table",
                name=r["table_name"],
                schema=r["table_schema"],
                description=r.get("comment") or "",
            )
            node.unique_id = "table." + mt.relation_key(node)
            by_key[tkey(r)] = node
            nodes[node.unique_id] = node

        col_groups = {}
        for r in rows.get("columns", []):
            col_groups.setdefault(tkey(r), []).append(r)
        for key, rs in col_groups.items():
            node = by_key[key]
            for r in ordered(rs):
                physical = self.normalize_physical(r["data_type"])
                try:
                    logical = self.logical_type(r["data_type"])
                except Exception:
                    logical = physical
                node.columns.append(
                    mt.Column(
                        name=r["column_name"],
                        type=logical,
                        nullable=_flag(r.get("is_nullable")),
                        default=self.normalize_default(r.get("column_default")),
                        identity=_flag(r.get("is_identity")),
                        description=r.get("comment") or "",
                        meta={"physical_type": physical},
                    )
                )

        for key, name, rs in grouped(rows.get("key_constraints", []), "constraint_name"):
            node = by_key[key]
            k = mt.KeyConstraint(name=name, columns=[r["column_name"] for r in rs])
            if rs[0]["constraint_type"] == "PRIMARY KEY":
                node.primary_key = k
            else:
                node.unique_keys.append(k)

        for key, name, rs in grouped(rows.get("foreign_keys", []), "constraint_name"):
            first = rs[0]
            ref = mt.Node(name=first["ref_table"], schema=first["ref_schema"])
            by_key[key].foreign_keys.append(
                mt.ForeignKey(
                    name=name,
                    columns=[r["column_name"] for r in rs],
                    ref_unique_id="table." + mt.relation_key(ref),
                    referenced_columns=[r["ref_column"] for r in rs],
                    on_delete=action(first.get("on_delete")),
                    on_update=action(first.get("on_update")),
                )
            )

        for r in rows.get("checks", []):
            by_key[tkey(r)].checks.append(
                mt.Check(name=r["constraint_name"], expression=r["check_clause"])
            )

        for key, name, rs in grouped(rows.get("indexes", []), "index_name"):
            by_key[key].indexes.append(
                mt.Index(
                    name=name,
                    columns=[r["column_name"] for r in rs],
                    unique=_flag(rs[0].get("is_unique")),
                )
            )

        return mt.Manifest(project_name=None, nodes=nodes)

    # -- queries ------------------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind == "not_null":
            return f"SELECT * FROM {rel} WHERE {self.quote_identifier(_g(k, 'name'))} IS NULL"
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_g(k, 'expression')})"
        quoted = [self.quote_identifier(c) for c in _g(k, "columns")]
        cols = ", ".join(quoted)
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in quoted)
        if kind == "foreign_key":
            ref = self._ref_relation(_g(k, "ref_unique_id"))
            join = " AND ".join(
                f"p.{self.quote_identifier(rc)} = c.{c}"
                for rc, c in zip(_g(k, "referenced_columns"), quoted)
            )
            return (
                f"SELECT {cols} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                f"(SELECT 1 FROM {ref} p WHERE {join})"
            )
        sql = (
            f"SELECT {cols}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
            f"GROUP BY {cols} HAVING COUNT(*) > 1"
        )
        if kind == "primary_key":
            any_null = " OR ".join(f"{c} IS NULL" for c in quoted)
            sql += f" UNION ALL SELECT {cols}, 1 FROM {rel} WHERE {any_null}"
        return sql

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal)

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
