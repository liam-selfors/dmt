"""Dialect Core: capabilities, enforcement resolution and the ANSI base dialect."""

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

_DEPS = {}


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(here) != "gen":
        here = os.path.dirname(here)
    return os.path.dirname(here)


def _load(slug, module_name, repo_root=None):
    base = None
    if repo_root is not None:
        candidate = os.path.join(str(repo_root), "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    if os.path.isfile(flat):
        path = flat
        search = None
    else:
        path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(path)]
    key = os.path.realpath(path)
    if key in _DEPS:
        return _DEPS[key]
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    _DEPS[key] = module
    return module


def _mt():
    return _load("manifest-types", "manifest_types")


def _ts():
    return _load("type-system", "type_system")


def _get(obj, key, default=None):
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


def _per_kind(value):
    def factory():
        return {k: copy.copy(value) for k in _KINDS}

    return factory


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


def _literal(v):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, str):
        return sql_string(v)
    if isinstance(v, float):
        return repr(v)
    return str(v)


def accepted_value_checks(node):
    mt = _mt()
    entity = _get(node, "name")
    out = []
    for col in _get(node, "columns", []):
        values = _get(col, "accepted_values")
        if values is None:
            continue
        cname = _get(col, "name")
        expr = "%s IN (%s)" % (cname, ", ".join(_literal(v) for v in values))
        out.append(
            mt.Check(
                name="ck_%s_%s_values" % (entity, cname),
                expression=expr,
                enforcement="auto",
            )
        )
    return out


def _constraints(node):
    items = []
    pk = _get(node, "primary_key")
    if pk is not None:
        items.append(("primary_key", pk))
    items.extend(("unique", k) for k in _get(node, "unique_keys", []))
    items.extend(("foreign_key", k) for k in _get(node, "foreign_keys", []))
    items.extend(("check", k) for k in _get(node, "checks", []))
    items.extend(("check", k) for k in accepted_value_checks(node))
    return items


def resolve_enforcement(node, capabilities, *, strict=False):
    dialect = _get(capabilities, "dialect")
    cap_modes = _get(capabilities, "modes")
    cap_defaults = _get(capabilities, "defaults")
    result = ResolvedEnforcement()
    for kind, k in _constraints(node):
        name = _get(k, "name")
        requested = _get(k, "enforcement")
        if requested == "auto":
            mode = cap_defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in cap_modes[kind]:
            mode = requested
        else:
            result.errors.append(
                "%s: %s enforcement of %s is not supported on %s"
                % (name, requested, kind, dialect)
            )
            mode = "test"
        if strict and mode == "test":
            result.errors.append(
                "%s: %s can only be enforced by dmt test on %s (strict_constraints)"
                % (name, kind, dialect)
            )
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _flag(v):
    return str(v).upper() in ("YES", "TRUE")


def _strip_outer_parens(s):
    if not (s.startswith("(") and s.endswith(")")):
        return s
    depth = 0
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i < len(s) - 1:
                return s
    return s[1:-1]


class BaseDialect:
    name = "ansi"
    variant = None
    capabilities = Capabilities()
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}

    RESERVED = frozenset(
        """SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY
        FOREIGN KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT
        UPDATE DELETE JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH
        VALUES INTO DESC ASC CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT
        GRANT UNIQUE""".split()
    )

    TYPE_NAMES = {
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

    LENGTH_TYPE_NAMES = {"string": "VARCHAR", "char": "CHAR", "binary": "VARBINARY"}

    _ANSI_PHYSICAL = (
        (r"VARCHAR|CHARACTER VARYING", "string"),
        (r"(?:VARCHAR|CHARACTER VARYING)\((\d+)\)", r"string(\1)"),
        (r"(?:CHAR|CHARACTER)\((\d+)\)", r"char(\1)"),
        (r"SMALLINT", "smallint"),
        (r"INTEGER|INT", "integer"),
        (r"BIGINT", "bigint"),
        (r"(?:DECIMAL|NUMERIC)\((\d+),(\d+)\)", r"decimal(\1,\2)"),
        (r"REAL", "float32"),
        (r"DOUBLE PRECISION|DOUBLE", "float64"),
        (r"BOOLEAN", "boolean"),
        (r"DATE", "date"),
        (r"TIME", "time"),
        (r"TIMESTAMP", "timestamp"),
        (r"TIMESTAMP WITH TIME ZONE", "timestamp_tz"),
        (r"VARBINARY|BINARY VARYING", "binary"),
        (r"(?:VARBINARY|BINARY VARYING)\((\d+)\)", r"binary(\1)"),
        (r"JSON", "json"),
        (r"UUID", "uuid"),
    )

    _DEFAULT_KEYWORDS = {
        "current_timestamp": "CURRENT_TIMESTAMP",
        "current_date": "CURRENT_DATE",
        "true": "TRUE",
        "false": "FALSE",
    }

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self._manifest = None

    # -- binding ------------------------------------------------------------

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _ref_relation(self, fk):
        uid = _get(fk, "ref_unique_id")
        nodes = _get(self._manifest, "nodes", {})
        if uid not in nodes:
            raise ValueError("foreign key target %s is not in the bound manifest" % uid)
        return self.relation(nodes[uid])

    def _unsupported(self, what):
        raise UnsupportedOperation("%s is not supported on %s" % (what, self.name))

    # -- hooks --------------------------------------------------------------

    def quote_identifier(self, name):
        if (
            not self.quoting
            and _IDENT.match(name)
            and name.upper() not in self.RESERVED
        ):
            return name
        return (
            self.quote_open
            + name.replace(self.quote_close, self.quote_close * 2)
            + self.quote_close
        )

    def relation(self, node):
        parts = [_get(node, "schema"), _get(node, "name")]
        database = _get(node, "database")
        if database:
            parts.insert(0, database)
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = _ts().parse_type(type_text)
        tname = _get(t, "name")
        if tname in self.TYPE_NAMES:
            return self.TYPE_NAMES[tname]
        if tname in self.LENGTH_TYPE_NAMES:
            base = self.LENGTH_TYPE_NAMES[tname]
            length = _get(t, "length")
            return base if length is None else "%s(%s)" % (base, length)
        if tname == "decimal":
            return "DECIMAL(%s,%s)" % (_get(t, "precision"), _get(t, "scale"))
        self._unsupported("type %s" % type_text)

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", text.strip().upper())
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        text = self.normalize_physical(physical)
        for pattern, repl in list(self.physical_aliases.items()) + list(self._ANSI_PHYSICAL):
            m = re.fullmatch(pattern, text)
            if m:
                text = m.expand(repl)
                break
        ts = _ts()
        return ts.format_type(ts.parse_type(text))

    def render_default(self, text):
        return self._DEFAULT_KEYWORDS.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = _strip_outer_parens(str(raw).strip())
        s = re.sub(r"::[^:'()]+(\([^()]*\))?$", "", s)
        if s.lower() in self._DEFAULT_KEYWORDS:
            return s.lower()
        return s

    def identity_clause(self, column):
        return "GENERATED BY DEFAULT AS IDENTITY"

    def mode_suffix(self, kind, mode):
        return " NOT ENFORCED" if mode == "informational" else ""

    def table_options(self, node):
        return ""

    def validate_physical(self, options):
        return ["unknown physical option %s" % k for k in options]

    # -- renderers ----------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def create_schema(self, schema, database=None):
        s = self.quote_identifier(schema)
        if database:
            s = self.quote_identifier(database) + "." + s
        return ["CREATE SCHEMA IF NOT EXISTS %s" % s]

    def column_definition(self, c):
        parts = [self.quote_identifier(_get(c, "name")), self.render_type(_get(c, "type"))]
        if _get(c, "identity"):
            parts.append(self.identity_clause(c))
        default = _get(c, "default")
        if default is not None:
            parts.append("DEFAULT %s" % self.render_default(default))
        if not _get(c, "nullable", True):
            parts.append("NOT NULL")
        return " ".join(parts)

    def constraint_body(self, kind, k, mode="native"):
        if kind == "primary_key":
            return "PRIMARY KEY (%s)" % self._cols(_get(k, "columns"))
        if kind == "unique":
            return "UNIQUE (%s)" % self._cols(_get(k, "columns"))
        if kind == "check":
            return "CHECK (%s)" % _get(k, "expression")
        body = "FOREIGN KEY (%s) REFERENCES %s (%s)" % (
            self._cols(_get(k, "columns")),
            self._ref_relation(k),
            self._cols(_get(k, "referenced_columns")),
        )
        if self.capabilities.fk_actions and mode == "native":
            for label, key in (("DELETE", "on_delete"), ("UPDATE", "on_update")):
                action = _get(k, key, "no_action")
                if action != "no_action":
                    body += " ON %s %s" % (label, action.upper().replace("_", " "))
        return body

    def create_table(self, n, modes, *, foreign_keys=True):
        caps = self.capabilities
        ordered = []
        pk = _get(n, "primary_key")
        if pk is not None:
            ordered.append(("primary_key", pk))
        ordered.extend(("unique", k) for k in _get(n, "unique_keys", []))
        ordered.extend(("check", k) for k in _get(n, "checks", []))
        ordered.extend(("check", k) for k in accepted_value_checks(n))
        if foreign_keys:
            ordered.extend(("foreign_key", k) for k in _get(n, "foreign_keys", []))
        items = [self.column_definition(c) for c in _get(n, "columns", [])]
        post = []
        for kind, k in ordered:
            cname = _get(k, "name")
            mode = modes.get(cname)
            if mode not in ("native", "informational"):
                continue
            if caps.inline[kind]:
                items.append(
                    "CONSTRAINT %s %s%s"
                    % (
                        self.quote_identifier(cname),
                        self.constraint_body(kind, k, mode),
                        self.mode_suffix(kind, mode),
                    )
                )
            else:
                post.extend(self.add_constraint(n, kind, k, mode))
        stmt = (
            "CREATE TABLE %s (\n  " % self.relation(n)
            + ",\n  ".join(items)
            + "\n)"
            + self.table_options(n)
        )
        out = [stmt] + post
        out.extend(self.comment_table(n))
        for c in _get(n, "columns", []):
            out.extend(self.comment_column(n, c))
        for i in _get(n, "indexes", []):
            out.extend(self.create_index(n, i))
        return out

    def drop_table(self, n):
        return ["DROP TABLE %s" % self.relation(n)]

    def rename_table(self, n, new_name):
        if not self.capabilities.rename_table:
            self._unsupported("rename_table")
        return ["ALTER TABLE %s RENAME TO %s" % (self.relation(n), self.quote_identifier(new_name))]

    def add_column(self, n, c):
        return ["ALTER TABLE %s ADD COLUMN %s" % (self.relation(n), self.column_definition(c))]

    def drop_column(self, n, name):
        return ["ALTER TABLE %s DROP COLUMN %s" % (self.relation(n), self.quote_identifier(name))]

    def rename_column(self, n, old, new):
        if not self.capabilities.rename_column:
            self._unsupported("rename_column")
        return [
            "ALTER TABLE %s RENAME COLUMN %s TO %s"
            % (self.relation(n), self.quote_identifier(old), self.quote_identifier(new))
        ]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
            self._unsupported("alter_column_type")
        return [
            "ALTER TABLE %s ALTER COLUMN %s SET DATA TYPE %s"
            % (
                self.relation(n),
                self.quote_identifier(_get(c, "name")),
                self.render_type(_get(c, "type")),
            )
        ]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _get(c, "nullable", True) else "SET NOT NULL"
        return [
            "ALTER TABLE %s ALTER COLUMN %s %s"
            % (self.relation(n), self.quote_identifier(_get(c, "name")), action)
        ]

    def alter_column_default(self, n, c):
        default = _get(c, "default")
        action = "DROP DEFAULT" if default is None else "SET DEFAULT %s" % self.render_default(default)
        return [
            "ALTER TABLE %s ALTER COLUMN %s %s"
            % (self.relation(n), self.quote_identifier(_get(c, "name")), action)
        ]

    def add_constraint(self, n, kind, k, m):
        if not self.capabilities.alter_add[kind]:
            self._unsupported("adding a %s constraint" % kind)
        return [
            "ALTER TABLE %s ADD CONSTRAINT %s %s%s"
            % (
                self.relation(n),
                self.quote_identifier(_get(k, "name")),
                self.constraint_body(kind, k, m),
                self.mode_suffix(kind, m),
            )
        ]

    def drop_constraint(self, n, kind, name):
        if not self.capabilities.drop_constraint:
            self._unsupported("drop_constraint")
        return ["ALTER TABLE %s DROP CONSTRAINT %s" % (self.relation(n), self.quote_identifier(name))]

    def create_index(self, n, i):
        if not self.capabilities.indexes:
            return []
        unique = "UNIQUE " if _get(i, "unique") else ""
        return [
            "CREATE %sINDEX %s ON %s (%s)"
            % (
                unique,
                self.quote_identifier(_get(i, "name")),
                self.relation(n),
                self._cols(_get(i, "columns")),
            )
        ]

    def drop_index(self, n, name):
        if not self.capabilities.indexes:
            return []
        return [
            "DROP INDEX %s.%s"
            % (self.quote_identifier(_get(n, "schema")), self.quote_identifier(name))
        ]

    def comment_table(self, n):
        desc = _get(n, "description")
        if not self.capabilities.comments or not desc:
            return []
        return ["COMMENT ON TABLE %s IS %s" % (self.relation(n), sql_string(desc))]

    def comment_column(self, n, c):
        desc = _get(c, "description")
        if not self.capabilities.comments or not desc:
            return []
        return [
            "COMMENT ON COLUMN %s.%s IS %s"
            % (self.relation(n), self.quote_identifier(_get(c, "name")), sql_string(desc))
        ]

    def _privilege(self, g):
        priv = _get(g, "privilege")
        return "ALL PRIVILEGES" if priv == "all" else priv.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [
            "GRANT %s ON TABLE %s TO %s" % (priv, rel, self.quote_identifier(r))
            for r in _get(g, "to", [])
        ]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [
            "REVOKE %s ON TABLE %s FROM %s" % (priv, rel, self.quote_identifier(r))
            for r in _get(g, "to", [])
        ]

    def rebuild_table(self, old, new, modes):
        name = _get(new, "name")
        if isinstance(new, dict):
            tmp = dict(new)
            tmp["name"] = name + "__dmt_new"
        else:
            tmp = copy.copy(new)
            tmp.name = name + "__dmt_new"
        old_names = {_get(c, "name") for c in _get(old, "columns", [])}
        shared = [
            _get(c, "name") for c in _get(new, "columns", []) if _get(c, "name") in old_names
        ]
        cols = self._cols(shared)
        out = list(self.create_table(tmp, modes, foreign_keys=False))
        out.append(
            "INSERT INTO %s (%s) SELECT %s FROM %s"
            % (self.relation(tmp), cols, cols, self.relation(old))
        )
        out.extend(self.drop_table(old))
        out.append(
            "ALTER TABLE %s RENAME TO %s" % (self.relation(tmp), self.quote_identifier(name))
        )
        return out

    # -- introspection ------------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        isch = "information_schema"
        if database:
            isch = self.quote_identifier(database) + "." + isch
        in_list = ", ".join(sql_string(s.lower()) for s in schemas)

        def where(alias):
            return "LOWER(%s.table_schema) IN (%s)" % (alias, in_list)

        return {
            "tables": (
                "SELECT t.table_schema, t.table_name, CAST(NULL AS VARCHAR) AS comment "
                "FROM %s.tables t WHERE t.table_type = 'BASE TABLE' AND %s"
                % (isch, where("t"))
            ),
            "columns": (
                "SELECT c.table_schema, c.table_name, c.column_name, c.ordinal_position, "
                "CASE WHEN c.character_maximum_length IS NOT NULL "
                "THEN c.data_type || '(' || CAST(c.character_maximum_length AS VARCHAR) || ')' "
                "WHEN UPPER(c.data_type) IN ('DECIMAL', 'NUMERIC') AND c.numeric_precision IS NOT NULL "
                "THEN c.data_type || '(' || CAST(c.numeric_precision AS VARCHAR) || ',' "
                "|| CAST(c.numeric_scale AS VARCHAR) || ')' "
                "ELSE c.data_type END AS data_type, "
                "c.is_nullable, c.column_default, CAST(NULL AS VARCHAR) AS comment, c.is_identity "
                "FROM %s.columns c WHERE %s" % (isch, where("c"))
            ),
            "key_constraints": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, tc.constraint_type, "
                "kcu.column_name, kcu.ordinal_position "
                "FROM %s.table_constraints tc JOIN %s.key_column_usage kcu "
                "ON kcu.constraint_schema = tc.constraint_schema "
                "AND kcu.constraint_name = tc.constraint_name "
                "AND kcu.table_name = tc.table_name "
                "WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') AND %s"
                % (isch, isch, where("tc"))
            ),
            "foreign_keys": (
                "SELECT kcu.table_schema, kcu.table_name, rc.constraint_name, kcu.column_name, "
                "kcu.ordinal_position, pk.table_schema AS ref_schema, pk.table_name AS ref_table, "
                "pk.column_name AS ref_column, rc.delete_rule AS on_delete, "
                "rc.update_rule AS on_update "
                "FROM %s.referential_constraints rc JOIN %s.key_column_usage kcu "
                "ON kcu.constraint_schema = rc.constraint_schema "
                "AND kcu.constraint_name = rc.constraint_name "
                "JOIN %s.key_column_usage pk "
                "ON pk.constraint_schema = rc.unique_constraint_schema "
                "AND pk.constraint_name = rc.unique_constraint_name "
                "AND pk.ordinal_position = kcu.position_in_unique_constraint "
                "WHERE %s" % (isch, isch, isch, where("kcu"))
            ),
            "checks": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
                "FROM %s.table_constraints tc JOIN %s.check_constraints cc "
                "ON cc.constraint_schema = tc.constraint_schema "
                "AND cc.constraint_name = tc.constraint_name "
                "WHERE tc.constraint_type = 'CHECK' AND %s" % (isch, isch, where("tc"))
            ),
            "indexes": (
                "SELECT CAST(NULL AS VARCHAR) AS table_schema, CAST(NULL AS VARCHAR) AS table_name, "
                "CAST(NULL AS VARCHAR) AS index_name, CAST(NULL AS BOOLEAN) AS is_unique, "
                "CAST(NULL AS VARCHAR) AS column_name, CAST(NULL AS INTEGER) AS ordinal_position "
                "FROM %s.tables WHERE 1 = 0" % isch
            ),
        }

    def build_catalog(self, rows):
        mt = _mt()

        def tkey(r, s="table_schema", t="table_name"):
            return (str(_get(r, s)).lower(), str(_get(r, t)).lower())

        def ordinal(r):
            return int(_get(r, "ordinal_position"))

        def groups(query, name_col):
            out = {}
            for r in rows.get(query, []):
                out.setdefault((tkey(r), _get(r, name_col)), []).append(r)
            for v in out.values():
                v.sort(key=ordinal)
            return out

        nodes = {}
        by_key = {}
        for r in rows.get("tables", []):
            node = mt.Node(
                resource_type="table",
                name=_get(r, "table_name"),
                schema=_get(r, "table_schema"),
                description=_get(r, "comment") or "",
            )
            node.unique_id = "table." + mt.relation_key(node)
            nodes[node.unique_id] = node
            by_key[tkey(r)] = node

        for r in sorted(rows.get("columns", []), key=ordinal):
            node = by_key.get(tkey(r))
            if node is None:
                continue
            data_type = _get(r, "data_type")
            physical = self.normalize_physical(data_type)
            try:
                logical = self.logical_type(data_type)
            except ValueError:
                logical = physical
            node.columns.append(
                mt.Column(
                    name=_get(r, "column_name"),
                    type=logical,
                    nullable=_flag(_get(r, "is_nullable")),
                    default=self.normalize_default(_get(r, "column_default")),
                    identity=_flag(_get(r, "is_identity")),
                    description=_get(r, "comment") or "",
                    meta={"physical_type": physical},
                )
            )

        for (key, cname), grp in groups("key_constraints", "constraint_name").items():
            node = by_key.get(key)
            if node is None:
                continue
            kc = mt.KeyConstraint(name=cname, columns=[_get(r, "column_name") for r in grp])
            if str(_get(grp[0], "constraint_type")).upper() == "PRIMARY KEY":
                node.primary_key = kc
            else:
                node.unique_keys.append(kc)

        def action(v):
            return (v or "no action").lower().replace(" ", "_")

        for (key, cname), grp in groups("foreign_keys", "constraint_name").items():
            node = by_key.get(key)
            if node is None:
                continue
            first = grp[0]
            ref = mt.Node(schema=_get(first, "ref_schema"), name=_get(first, "ref_table"))
            node.foreign_keys.append(
                mt.ForeignKey(
                    name=cname,
                    columns=[_get(r, "column_name") for r in grp],
                    ref_unique_id="table." + mt.relation_key(ref),
                    referenced_columns=[_get(r, "ref_column") for r in grp],
                    on_delete=action(_get(first, "on_delete")),
                    on_update=action(_get(first, "on_update")),
                )
            )

        for r in rows.get("checks", []):
            node = by_key.get(tkey(r))
            if node is None:
                continue
            node.checks.append(
                mt.Check(name=_get(r, "constraint_name"), expression=_get(r, "check_clause"))
            )

        for (key, iname), grp in groups("indexes", "index_name").items():
            node = by_key.get(key)
            if node is None:
                continue
            node.indexes.append(
                mt.Index(
                    name=iname,
                    columns=[_get(r, "column_name") for r in grp],
                    unique=_flag(_get(grp[0], "is_unique")),
                )
            )

        return mt.Manifest(project_name=None, nodes=nodes)

    # -- queries ------------------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind == "not_null":
            return "SELECT * FROM %s WHERE %s IS NULL" % (rel, self.quote_identifier(_get(k, "name")))
        if kind == "check":
            return "SELECT * FROM %s WHERE NOT (%s)" % (rel, _get(k, "expression"))
        cols = [self.quote_identifier(c) for c in _get(k, "columns")]
        col_list = ", ".join(cols)
        not_null = " AND ".join("%s IS NOT NULL" % c for c in cols)
        if kind == "foreign_key":
            refs = [self.quote_identifier(c) for c in _get(k, "referenced_columns")]
            join = " AND ".join("p.%s = c.%s" % (rc, c) for rc, c in zip(refs, cols))
            return (
                "SELECT %s FROM %s c WHERE %s AND NOT EXISTS (SELECT 1 FROM %s p WHERE %s)"
                % (col_list, rel, not_null, self._ref_relation(k), join)
            )
        sql = (
            "SELECT %s, COUNT(*) AS dmt_count FROM %s WHERE %s GROUP BY %s HAVING COUNT(*) > 1"
            % (col_list, rel, not_null, col_list)
        )
        if kind == "primary_key":
            any_null = " OR ".join("%s IS NULL" % c for c in cols)
            sql += " UNION ALL SELECT %s, 1 FROM %s WHERE %s" % (col_list, rel, any_null)
        return sql

    def count_query(self, sql):
        return "SELECT COUNT(*) AS dmt_count FROM (%s) dmt_c" % sql

    def limit_query(self, sql, n):
        return "SELECT * FROM (%s) dmt_s LIMIT %s" % (sql, n)
