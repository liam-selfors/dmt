"""Dialect core: capabilities, enforcement resolution and the ANSI base dialect."""

import copy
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
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_dependency(slug, module_name):
    base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    package = os.path.join(base, module_name, "__init__.py")
    path = flat if os.path.isfile(flat) else package
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    if path == package:
        spec = importlib.util.spec_from_file_location(
            module_name, path, submodule_search_locations=[os.path.dirname(path)])
    else:
        spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_mt = _load_dependency("manifest-types", "manifest_types")
_ts = _load_dependency("type-system", "type_system")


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


_KINDS = ("primary_key", "unique", "foreign_key", "check")


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: Dict[str, List[str]] = field(
        default_factory=lambda: {k: ["native"] for k in _KINDS})
    defaults: Dict[str, str] = field(
        default_factory=lambda: {k: "native" for k in _KINDS})
    inline: Dict[str, bool] = field(
        default_factory=lambda: {k: True for k in _KINDS})
    alter_add: Dict[str, bool] = field(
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


def _value_literal(v, literal):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, int):
        return str(v)
    return literal(v)


def accepted_value_checks(node, *, literal=sql_string):
    checks = []
    entity = _g(node, "name")
    for c in _g(node, "columns"):
        values = _g(c, "accepted_values")
        if values is None:
            continue
        col = _g(c, "name")
        rendered = ", ".join(_value_literal(v, literal) for v in values)
        checks.append(_mt.Check(
            name=f"ck_{entity}_{col}_values",
            expression=f"{col} IN ({rendered})",
            enforcement="auto"))
    return checks


def resolve_enforcement(node, capabilities, *, strict=False):
    constraints = []
    pk = _g(node, "primary_key")
    if pk is not None:
        constraints.append(("primary_key", pk))
    constraints += [("unique", k) for k in _g(node, "unique_keys")]
    constraints += [("foreign_key", k) for k in _g(node, "foreign_keys")]
    constraints += [("check", k) for k in _g(node, "checks")]
    constraints += [("check", k) for k in accepted_value_checks(node)]

    dialect = capabilities.dialect
    result = ResolvedEnforcement()
    for kind, k in constraints:
        name = _g(k, "name")
        requested = _g(k, "enforcement")
        if requested == "auto":
            mode = capabilities.defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in capabilities.modes[kind]:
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


def _flag(value):
    if isinstance(value, str):
        return value.upper() == "YES"
    return bool(value)


def _validated(row):
    value = row.get("is_validated")
    return value is None or _flag(value)


def _action(value):
    if value is None:
        return "no_action"
    return value.lower().replace(" ", "_")


def _table_key(schema, name):
    return (schema.lower(), name.lower())


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class BaseDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'
    RESERVED = frozenset("""
        SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY
        FOREIGN KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT
        UPDATE DELETE JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH
        VALUES INTO DESC ASC CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT
        GRANT UNIQUE
    """.split())
    physical_aliases = {}
    type_names = {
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
    default_keywords = {
        "current_timestamp": "CURRENT_TIMESTAMP",
        "current_date": "CURRENT_DATE",
        "true": "TRUE",
        "false": "FALSE",
    }

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self.capabilities = Capabilities()
        self._manifest = None

    # -- binding ----------------------------------------------------------

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _ref_node(self, fk):
        ref = _g(fk, "ref_unique_id")
        nodes = _g(self._manifest, "nodes") or {}
        if ref not in nodes:
            raise ValueError(f"foreign key target {ref} is not in the bound manifest")
        return nodes[ref]

    # -- hooks ------------------------------------------------------------

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT_RE.match(name)
                and name.upper() not in self.RESERVED):
            return name
        return self.quote_open + name.replace(
            self.quote_close, self.quote_close + self.quote_close) + self.quote_close

    def relation(self, node):
        parts = [_g(node, "schema"), _g(node, "name")]
        database = _g(node, "database")
        if database:
            parts.insert(0, database)
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = _ts.parse_type(type_text)
        name = _g(t, "name")
        if name in ("geography", "array", "struct"):
            raise UnsupportedOperation(f"type {type_text} is not supported on {self.name}")
        if name == "decimal":
            return f"DECIMAL({_g(t, 'precision')},{_g(t, 'scale')})"
        base = self.type_names[name]
        length = _g(t, "length")
        return base if length is None else f"{base}({length})"

    def normalize_physical(self, text):
        text = re.sub(r"\s+", " ", text.upper().strip())
        return re.sub(r"\s*([(),])\s*", r"\1", text)

    def logical_type(self, physical):
        text = self.normalize_physical(physical)
        for pattern, logical in self.physical_aliases.items():
            m = re.match(pattern, text)
            if m:
                text = m.expand(logical)
                break
        return _ts.format_type(_ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        return self.default_keywords.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        text = raw
        if text.startswith("(") and text.endswith(")"):
            text = text[1:-1]
        text = re.sub(r"::[^:']+$", "", text)
        if text.lower() in self.default_keywords:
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

    # -- helpers ----------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal)

    # -- renderers --------------------------------------------------------

    def create_schema(self, schema, database=None):
        prefix = self.quote_identifier(database) + "." if database is not None else ""
        return [f"CREATE SCHEMA IF NOT EXISTS {prefix}{self.quote_identifier(schema)}"]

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
        ref = self.relation(self._ref_node(k))
        sql = (f"FOREIGN KEY ({self._cols(_g(k, 'columns'))}) REFERENCES {ref} "
               f"({self._cols(_g(k, 'referenced_columns'))})")
        if self.capabilities.fk_actions and mode == "native":
            for clause, attr in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                action = _g(k, attr)
                if action != "no_action":
                    sql += f" {clause} {action.upper().replace('_', ' ')}"
        return sql

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        q = self.quote_identifier
        rel = self.relation(n)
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
        later = []
        for kind, k in constraints:
            name = _g(k, "name")
            mode = modes.get(name)
            if mode not in ("native", "informational"):
                continue
            if self.capabilities.inline[kind]:
                items.append(f"CONSTRAINT {q(name)} "
                             f"{self.constraint_body(kind, k, mode)}{self.mode_suffix(kind, mode)}")
            else:
                later += self.add_constraint(n, kind, k, mode)
        stmts = [f"CREATE TABLE {rel} (\n"
                 + ",\n".join("  " + i for i in items)
                 + "\n)" + self.table_options(n)]
        stmts += later
        stmts += self.comment_table(n)
        for c in _g(n, "columns"):
            stmts += self.comment_column(n, c)
        if indexes:
            for i in _g(n, "indexes"):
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
        q = self.quote_identifier
        return [f"ALTER TABLE {self.relation(n)} RENAME COLUMN {q(old)} TO {q(new)}"]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
            raise UnsupportedOperation(f"alter_column_type is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_g(c, 'name'))} SET DATA TYPE {self.render_type(_g(c, 'type'))}"]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _g(c, "nullable") else "SET NOT NULL"
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_g(c, 'name'))} {action}"]

    def alter_column_default(self, n, c):
        default = _g(c, "default")
        action = "DROP DEFAULT" if default is None else "SET DEFAULT " + self.render_default(default)
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_g(c, 'name'))} {action}"]

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        if not self.capabilities.alter_add[kind]:
            raise UnsupportedOperation(f"adding a {kind} to an existing table is not supported on {self.name}")
        sql = (f"ALTER TABLE {self.relation(n)} ADD CONSTRAINT {self.quote_identifier(_g(k, 'name'))} "
               f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}")
        if not_valid:
            sql += " NOT VALID"
        return [sql]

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
        unique = "UNIQUE " if _g(i, "unique") else ""
        return [f"CREATE {unique}INDEX {self.quote_identifier(_g(i, 'name'))} ON "
                f"{self.relation(n)} ({self._cols(_g(i, 'columns'))})"]

    def drop_index(self, n, name):
        if not self.capabilities.indexes:
            return []
        q = self.quote_identifier
        return [f"DROP INDEX {q(_g(n, 'schema'))}.{q(name)}"]

    def comment_table(self, n):
        description = _g(n, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(description)}"]

    def comment_column(self, n, c):
        description = _g(c, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON COLUMN {self.relation(n)}.{self.quote_identifier(_g(c, 'name'))} "
                f"IS {self.string_literal(description)}"]

    def _privilege(self, g):
        privilege = _g(g, "privilege")
        return "ALL PRIVILEGES" if privilege.lower() == "all" else privilege.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [f"GRANT {priv} ON TABLE {rel} TO {self.quote_identifier(r)}" for r in _g(g, "to")]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [f"REVOKE {priv} ON TABLE {rel} FROM {self.quote_identifier(r)}" for r in _g(g, "to")]

    def rebuild_table(self, old, new, modes):
        name = _g(new, "name")
        tmp = copy.copy(new)
        tmp.name = f"{name}__dmt_new"
        old_names = {_g(c, "name") for c in _g(old, "columns")}
        shared = self._cols([_g(c, "name") for c in _g(new, "columns") if _g(c, "name") in old_names])
        tmp_rel = self.relation(tmp)
        stmts = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        stmts.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} FROM {self.relation(old)}")
        stmts += self.drop_table(old)
        stmts.append(f"ALTER TABLE {tmp_rel} RENAME TO {self.quote_identifier(name)}")
        for i in _g(new, "indexes"):
            stmts += self.create_index(new, i)
        return stmts

    # -- introspection ----------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        lit = self.string_literal
        isch = (self.quote_identifier(database) + "." if database is not None else "") + "information_schema"
        in_list = ", ".join(lit(s.lower()) for s in schemas)
        data_type = (
            f"CASE WHEN c.character_maximum_length IS NOT NULL THEN UPPER(c.data_type) || {lit('(')} || "
            f"CAST(c.character_maximum_length AS VARCHAR(20)) || {lit(')')} "
            f"WHEN UPPER(c.data_type) IN ({lit('DECIMAL')}, {lit('NUMERIC')}) THEN UPPER(c.data_type) || "
            f"{lit('(')} || CAST(c.numeric_precision AS VARCHAR(20)) || {lit(',')} || "
            f"CAST(c.numeric_scale AS VARCHAR(20)) || {lit(')')} ELSE UPPER(c.data_type) END")
        return {
            "tables": (
                f"SELECT t.table_schema AS table_schema, t.table_name AS table_name, NULL AS comment "
                f"FROM {isch}.tables t WHERE t.table_type = {lit('BASE TABLE')} "
                f"AND LOWER(t.table_schema) IN ({in_list})"),
            "columns": (
                f"SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
                f"c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
                f"{data_type} AS data_type, c.is_nullable AS is_nullable, "
                f"c.column_default AS column_default, NULL AS comment, c.is_identity AS is_identity "
                f"FROM {isch}.columns c WHERE LOWER(c.table_schema) IN ({in_list})"),
            "key_constraints": (
                f"SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                f"tc.constraint_name AS constraint_name, tc.constraint_type AS constraint_type, "
                f"k.column_name AS column_name, k.ordinal_position AS ordinal_position "
                f"FROM {isch}.table_constraints tc JOIN {isch}.key_column_usage k "
                f"ON k.constraint_schema = tc.constraint_schema AND k.constraint_name = tc.constraint_name "
                f"AND k.table_schema = tc.table_schema AND k.table_name = tc.table_name "
                f"WHERE tc.constraint_type IN ({lit('PRIMARY KEY')}, {lit('UNIQUE')}) "
                f"AND LOWER(tc.table_schema) IN ({in_list})"),
            "foreign_keys": (
                f"SELECT k.table_schema AS table_schema, k.table_name AS table_name, "
                f"k.constraint_name AS constraint_name, k.column_name AS column_name, "
                f"k.ordinal_position AS ordinal_position, p.table_schema AS ref_schema, "
                f"p.table_name AS ref_table, p.column_name AS ref_column, "
                f"rc.delete_rule AS on_delete, rc.update_rule AS on_update "
                f"FROM {isch}.referential_constraints rc JOIN {isch}.key_column_usage k "
                f"ON k.constraint_schema = rc.constraint_schema AND k.constraint_name = rc.constraint_name "
                f"JOIN {isch}.key_column_usage p ON p.constraint_schema = rc.unique_constraint_schema "
                f"AND p.constraint_name = rc.unique_constraint_name "
                f"AND p.ordinal_position = k.position_in_unique_constraint "
                f"WHERE LOWER(k.table_schema) IN ({in_list})"),
            "checks": (
                f"SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                f"tc.constraint_name AS constraint_name, cc.check_clause AS check_clause "
                f"FROM {isch}.table_constraints tc JOIN {isch}.check_constraints cc "
                f"ON cc.constraint_schema = tc.constraint_schema AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = {lit('CHECK')} AND LOWER(tc.table_schema) IN ({in_list})"),
            "indexes": (
                f"SELECT CAST(NULL AS VARCHAR(128)) AS table_schema, CAST(NULL AS VARCHAR(128)) AS table_name, "
                f"CAST(NULL AS VARCHAR(128)) AS index_name, CAST(NULL AS BOOLEAN) AS is_unique, "
                f"CAST(NULL AS VARCHAR(128)) AS column_name, CAST(NULL AS INTEGER) AS ordinal_position "
                f"FROM {isch}.tables WHERE 1 = 0"),
        }

    def build_catalog(self, rows):
        nodes = {}
        by_key = {}
        for r in rows.get("tables", []):
            node = _mt.Node(resource_type="table", name=r["table_name"], schema=r["table_schema"],
                            description=r.get("comment") or "", original_file_path=None)
            node.unique_id = "table." + _mt.relation_key(node)
            nodes[node.unique_id] = node
            by_key[_table_key(r["table_schema"], r["table_name"])] = node

        def ordered(name):
            return sorted(rows.get(name, []), key=lambda r: r["ordinal_position"])

        def owner(r):
            return by_key.get(_table_key(r["table_schema"], r["table_name"]))

        for r in ordered("columns"):
            node = owner(r)
            if node is None:
                continue
            physical = self.normalize_physical(r["data_type"])
            try:
                logical = self.logical_type(r["data_type"])
            except Exception:
                logical = physical
            node.columns.append(_mt.Column(
                name=r["column_name"], type=logical, nullable=_flag(r["is_nullable"]),
                default=self.normalize_default(r.get("column_default")),
                identity=_flag(r.get("is_identity")),
                description=r.get("comment") or "",
                meta={"physical_type": physical}))

        keys = {}
        for r in ordered("key_constraints"):
            node = owner(r)
            if node is None:
                continue
            gkey = (node.unique_id, r["constraint_name"])
            if gkey not in keys:
                k = _mt.KeyConstraint(name=r["constraint_name"])
                keys[gkey] = k
                if r["constraint_type"].upper() == "PRIMARY KEY":
                    node.primary_key = k
                else:
                    node.unique_keys.append(k)
            keys[gkey].columns.append(r["column_name"])

        unvalidated = {}
        fks = {}
        for r in ordered("foreign_keys"):
            node = owner(r)
            if node is None:
                continue
            gkey = (node.unique_id, r["constraint_name"])
            if gkey not in fks:
                ref = _mt.Node(schema=r["ref_schema"], name=r["ref_table"])
                fk = _mt.ForeignKey(
                    name=r["constraint_name"],
                    ref_unique_id="table." + _mt.relation_key(ref),
                    on_delete=_action(r.get("on_delete")),
                    on_update=_action(r.get("on_update")))
                fks[gkey] = fk
                node.foreign_keys.append(fk)
                if not _validated(r):
                    unvalidated.setdefault(node.unique_id, ([], []))[0].append(fk.name)
            fks[gkey].columns.append(r["column_name"])
            fks[gkey].referenced_columns.append(r["ref_column"])

        for r in rows.get("checks", []):
            node = owner(r)
            if node is None:
                continue
            node.checks.append(_mt.Check(name=r["constraint_name"], expression=r["check_clause"]))
            if not _validated(r):
                unvalidated.setdefault(node.unique_id, ([], []))[1].append(r["constraint_name"])

        indexes = {}
        for r in ordered("indexes"):
            node = owner(r)
            if node is None:
                continue
            gkey = (node.unique_id, r["index_name"])
            if gkey not in indexes:
                ix = _mt.Index(name=r["index_name"], unique=_flag(r["is_unique"]))
                indexes[gkey] = ix
                node.indexes.append(ix)
            indexes[gkey].columns.append(r["column_name"])

        for uid, (fk_names, check_names) in unvalidated.items():
            nodes[uid].meta["unvalidated_constraints"] = sorted(fk_names) + sorted(check_names)

        return _mt.Manifest(project_name=None, nodes=nodes)

    # -- queries ----------------------------------------------------------

    def integrity_query(self, n, kind, k):
        q = self.quote_identifier
        rel = self.relation(n)
        if kind in ("primary_key", "unique"):
            cols = [q(c) for c in _g(k, "columns")]
            cl = ", ".join(cols)
            not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
            sql = (f"SELECT {cl}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
                   f"GROUP BY {cl} HAVING COUNT(*) > 1")
            if kind == "primary_key":
                any_null = " OR ".join(f"{c} IS NULL" for c in cols)
                sql += f" UNION ALL SELECT {cl}, 1 FROM {rel} WHERE {any_null}"
            return sql
        if kind == "foreign_key":
            child = [q(c) for c in _g(k, "columns")]
            parent = [q(c) for c in _g(k, "referenced_columns")]
            ref = self.relation(self._ref_node(k))
            not_null = " AND ".join(f"{c} IS NOT NULL" for c in child)
            join = " AND ".join(f"p.{p} = c.{c}" for p, c in zip(parent, child))
            return (f"SELECT {', '.join(child)} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                    f"(SELECT 1 FROM {ref} p WHERE {join})")
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_g(k, 'expression')})"
        return f"SELECT * FROM {rel} WHERE {q(_g(k, 'name'))} IS NULL"

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
