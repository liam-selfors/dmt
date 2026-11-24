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
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(slug, modname):
    if modname in _DEPS:
        return _DEPS[modname]
    base = os.path.join(_tool_root() or os.getcwd(), "gen", slug)
    flat = os.path.join(base, modname + ".py")
    pkg = os.path.join(base, modname, "__init__.py")
    if os.path.isfile(flat):
        path, search = flat, None
    else:
        path, search = pkg, [os.path.dirname(pkg)]
    real = os.path.realpath(path)
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == real:
        _DEPS[modname] = existing
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    _DEPS[modname] = mod
    return mod


def _mt():
    return _load("manifest-types", "manifest_types")


def _ts():
    return _load("type-system", "type_system")


def _g(obj, name, default=None):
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


def _kind_map(value):
    return lambda: {k: value for k in _KINDS}


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: dict = field(default_factory=lambda: {k: ["native"] for k in _KINDS})
    defaults: dict = field(default_factory=_kind_map("native"))
    inline: dict = field(default_factory=_kind_map(True))
    alter_add: dict = field(default_factory=_kind_map(True))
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
    modes: dict = field(default_factory=dict)
    kinds: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Functions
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
    Check = _mt().Check
    out = []
    entity = _g(node, "name")
    for col in _g(node, "columns") or []:
        values = _g(col, "accepted_values")
        if values is None:
            continue
        cname = _g(col, "name")
        out.append(
            Check(
                name=f"ck_{entity}_{cname}_values",
                expression=f"{cname} IN ({', '.join(_literal(v) for v in values)})",
                enforcement="auto",
            )
        )
    return out


def _resolution_order(node):
    pk = _g(node, "primary_key")
    if pk is not None:
        yield "primary_key", pk
    for k in _g(node, "unique_keys") or []:
        yield "unique", k
    for k in _g(node, "foreign_keys") or []:
        yield "foreign_key", k
    for k in _g(node, "checks") or []:
        yield "check", k
    for k in accepted_value_checks(node):
        yield "check", k


def resolve_enforcement(node, capabilities, *, strict=False):
    result = ResolvedEnforcement()
    dialect = capabilities.dialect
    for kind, k in _resolution_order(node):
        name = _g(k, "name")
        requested = _g(k, "enforcement")
        if requested == "auto":
            mode = capabilities.defaults[kind]
        elif requested in ("native", "informational"):
            if requested in capabilities.modes[kind]:
                mode = requested
            else:
                result.errors.append(
                    f"{name}: {requested} enforcement of {kind} is not supported on {dialect}"
                )
                mode = "test"
        else:
            mode = "test"
        if strict and mode == "test":
            result.errors.append(
                f"{name}: {kind} can only be enforced by dmt test on {dialect} (strict_constraints)"
            )
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


# ---------------------------------------------------------------------------
# Base dialect
# ---------------------------------------------------------------------------

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class BaseDialect:
    name = "ansi"
    variant = None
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
        "string": "VARCHAR",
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

    # -- binding -----------------------------------------------------------

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _ref_node(self, unique_id):
        nodes = _g(self._manifest, "nodes") if self._manifest is not None else None
        if not nodes or unique_id not in nodes:
            raise ValueError(f"foreign key target {unique_id} is not in the bound manifest")
        return nodes[unique_id]

    # -- hooks -------------------------------------------------------------

    def quote_identifier(self, name):
        if (
            not self.quoting
            and _IDENT_RE.match(name)
            and name.upper() not in self.RESERVED
        ):
            return name
        return (
            self.quote_open
            + name.replace(self.quote_close, self.quote_close + self.quote_close)
            + self.quote_close
        )

    def relation(self, node):
        parts = []
        database = _g(node, "database")
        if database:
            parts.append(database)
        parts.append(_g(node, "schema"))
        parts.append(_g(node, "name"))
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = _ts().parse_type(type_text)
        name = _g(t, "name")
        if name in ("geography", "array", "struct"):
            raise UnsupportedOperation(f"type {type_text} is not supported on {self.name}")
        length = _g(t, "length")
        if name == "char":
            return f"CHAR({length})"
        if name == "decimal":
            return f"DECIMAL({_g(t, 'precision')},{_g(t, 'scale')})"
        base = self.TYPE_NAMES[name]
        if length is not None:
            return f"{base}({length})"
        return base

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", text.upper()).strip()
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        text = self.normalize_physical(physical)
        for pattern, logical in self.physical_aliases.items():
            m = re.search(pattern, text)
            if m:
                text = m.expand(logical)
                break
        ts = _ts()
        return ts.format_type(ts.parse_type(text))

    _DEFAULT_KEYWORDS = {
        "current_timestamp": "CURRENT_TIMESTAMP",
        "current_date": "CURRENT_DATE",
        "true": "TRUE",
        "false": "FALSE",
    }

    def render_default(self, text):
        s = str(text)
        return self._DEFAULT_KEYWORDS.get(s, s)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if s.startswith("(") and s.endswith(")"):
            s = s[1:-1].strip()
        s = re.sub(
            r"::[A-Za-z_][A-Za-z0-9_ ]*(\([0-9, ]*\))?(\[\])?$", "", s
        ).strip()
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
        return [f"unknown physical option {k}" for k in options]

    # -- helpers -----------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def _table_order(self, node):
        pk = _g(node, "primary_key")
        if pk is not None:
            yield "primary_key", pk
        for k in _g(node, "unique_keys") or []:
            yield "unique", k
        for k in _g(node, "checks") or []:
            yield "check", k
        for k in accepted_value_checks(node):
            yield "check", k
        for k in _g(node, "foreign_keys") or []:
            yield "foreign_key", k

    # -- renderers ---------------------------------------------------------

    def create_schema(self, schema, database=None):
        target = self.quote_identifier(schema)
        if database is not None:
            target = self.quote_identifier(database) + "." + target
        return [f"CREATE SCHEMA IF NOT EXISTS {target}"]

    def column_definition(self, c):
        s = f"{self.quote_identifier(_g(c, 'name'))} {self.render_type(_g(c, 'type'))}"
        if _g(c, "identity"):
            s += " " + self.identity_clause(c)
        default = _g(c, "default")
        if default is not None:
            s += " DEFAULT " + self.render_default(default)
        if not _g(c, "nullable"):
            s += " NOT NULL"
        return s

    def constraint_body(self, kind, k, mode="native"):
        if kind == "primary_key":
            return f"PRIMARY KEY ({self._cols(_g(k, 'columns'))})"
        if kind == "unique":
            return f"UNIQUE ({self._cols(_g(k, 'columns'))})"
        if kind == "check":
            return f"CHECK ({_g(k, 'expression')})"
        ref = self.relation(self._ref_node(_g(k, "ref_unique_id")))
        s = (
            f"FOREIGN KEY ({self._cols(_g(k, 'columns'))}) REFERENCES {ref} "
            f"({self._cols(_g(k, 'referenced_columns'))})"
        )
        if self.capabilities.fk_actions and mode == "native":
            for label, attr in (("DELETE", "on_delete"), ("UPDATE", "on_update")):
                action = _g(k, attr)
                if action != "no_action":
                    s += f" ON {label} {action.upper().replace('_', ' ')}"
        return s

    def create_table(self, n, modes, *, foreign_keys=True):
        items = [self.column_definition(c) for c in _g(n, "columns") or []]
        later = []
        for kind, k in self._table_order(n):
            name = _g(k, "name")
            m = modes.get(name)
            if m not in ("native", "informational"):
                continue
            if kind == "foreign_key" and not foreign_keys:
                continue
            if self.capabilities.inline[kind]:
                items.append(
                    f"CONSTRAINT {self.quote_identifier(name)} "
                    f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}"
                )
            else:
                later.extend(self.add_constraint(n, kind, k, m))
        stmt = (
            f"CREATE TABLE {self.relation(n)} (\n  "
            + ",\n  ".join(items)
            + "\n)"
            + self.table_options(n)
        )
        out = [stmt] + later
        out.extend(self.comment_table(n))
        for c in _g(n, "columns") or []:
            out.extend(self.comment_column(n, c))
        for i in _g(n, "indexes") or []:
            out.extend(self.create_index(n, i))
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
        return [
            f"ALTER TABLE {self.relation(n)} RENAME COLUMN "
            f"{self.quote_identifier(old)} TO {self.quote_identifier(new)}"
        ]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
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
            action = "SET DEFAULT " + self.render_default(default)
        return [
            f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
            f"{self.quote_identifier(_g(c, 'name'))} {action}"
        ]

    def add_constraint(self, n, kind, k, m):
        if not self.capabilities.alter_add[kind]:
            raise UnsupportedOperation(f"adding a {kind} is not supported on {self.name}")
        return [
            f"ALTER TABLE {self.relation(n)} ADD CONSTRAINT "
            f"{self.quote_identifier(_g(k, 'name'))} "
            f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}"
        ]

    def drop_constraint(self, n, kind, name):
        if not self.capabilities.drop_constraint:
            raise UnsupportedOperation(f"drop_constraint is not supported on {self.name}")
        return [f"ALTER TABLE {self.relation(n)} DROP CONSTRAINT {self.quote_identifier(name)}"]

    def create_index(self, n, i):
        if not self.capabilities.indexes:
            return []
        unique = "UNIQUE " if _g(i, "unique") else ""
        return [
            f"CREATE {unique}INDEX {self.quote_identifier(_g(i, 'name'))} "
            f"ON {self.relation(n)} ({self._cols(_g(i, 'columns'))})"
        ]

    def drop_index(self, n, name):
        if not self.capabilities.indexes:
            return []
        return [
            f"DROP INDEX {self.quote_identifier(_g(n, 'schema'))}.{self.quote_identifier(name)}"
        ]

    def comment_table(self, n):
        description = _g(n, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {sql_string(description)}"]

    def comment_column(self, n, c):
        description = _g(c, "description")
        if not self.capabilities.comments or not description:
            return []
        return [
            f"COMMENT ON COLUMN {self.relation(n)}.{self.quote_identifier(_g(c, 'name'))} "
            f"IS {sql_string(description)}"
        ]

    def _privilege(self, g):
        privilege = _g(g, "privilege")
        return "ALL PRIVILEGES" if privilege == "all" else privilege.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        return [
            f"GRANT {priv} ON TABLE {self.relation(n)} TO {self.quote_identifier(role)}"
            for role in _g(g, "to") or []
        ]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        priv = self._privilege(g)
        return [
            f"REVOKE {priv} ON TABLE {self.relation(n)} FROM {self.quote_identifier(role)}"
            for role in _g(g, "to") or []
        ]

    def rebuild_table(self, old, new, modes):
        tmp = copy.copy(new)
        new_name = _g(new, "name")
        tmp.name = f"{new_name}__dmt_new"
        old_names = {_g(c, "name") for c in _g(old, "columns") or []}
        shared = [
            _g(c, "name") for c in _g(new, "columns") or [] if _g(c, "name") in old_names
        ]
        cols = self._cols(shared)
        out = list(self.create_table(tmp, modes, foreign_keys=False))
        out.append(
            f"INSERT INTO {self.relation(tmp)} ({cols}) SELECT {cols} FROM {self.relation(old)}"
        )
        out.extend(self.drop_table(old))
        out.append(f"ALTER TABLE {self.relation(tmp)} RENAME TO {self.quote_identifier(new_name)}")
        return out

    # -- introspection -----------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        isc = "information_schema"
        if database is not None:
            isc = f"{self.quote_identifier(database)}.information_schema"
        in_list = ", ".join(sql_string(s.upper()) for s in schemas)

        def filt(alias):
            return f"UPPER({alias}.table_schema) IN ({in_list})"

        return {
            "tables": (
                "SELECT t.table_schema AS table_schema, t.table_name AS table_name, "
                "CAST(NULL AS VARCHAR(4000)) AS comment "
                f"FROM {isc}.tables t "
                f"WHERE t.table_type = 'BASE TABLE' AND {filt('t')}"
            ),
            "columns": (
                "SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
                "c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
                "CASE WHEN c.character_maximum_length IS NOT NULL "
                "THEN c.data_type || '(' || CAST(c.character_maximum_length AS VARCHAR(20)) || ')' "
                "WHEN c.data_type IN ('NUMERIC', 'DECIMAL') "
                "THEN c.data_type || '(' || CAST(c.numeric_precision AS VARCHAR(20)) || ',' "
                "|| CAST(c.numeric_scale AS VARCHAR(20)) || ')' "
                "ELSE c.data_type END AS data_type, "
                "c.is_nullable AS is_nullable, c.column_default AS column_default, "
                "CAST(NULL AS VARCHAR(4000)) AS comment, c.is_identity AS is_identity "
                f"FROM {isc}.columns c "
                f"WHERE {filt('c')}"
            ),
            "key_constraints": (
                "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                "tc.constraint_name AS constraint_name, tc.constraint_type AS constraint_type, "
                "k.column_name AS column_name, k.ordinal_position AS ordinal_position "
                f"FROM {isc}.table_constraints tc "
                f"JOIN {isc}.key_column_usage k "
                "ON k.constraint_schema = tc.constraint_schema "
                "AND k.constraint_name = tc.constraint_name "
                "AND k.table_name = tc.table_name "
                f"WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') AND {filt('tc')}"
            ),
            "foreign_keys": (
                "SELECT k.table_schema AS table_schema, k.table_name AS table_name, "
                "k.constraint_name AS constraint_name, k.column_name AS column_name, "
                "k.ordinal_position AS ordinal_position, r.table_schema AS ref_schema, "
                "r.table_name AS ref_table, r.column_name AS ref_column, "
                "rc.delete_rule AS on_delete, rc.update_rule AS on_update "
                f"FROM {isc}.referential_constraints rc "
                f"JOIN {isc}.key_column_usage k "
                "ON k.constraint_schema = rc.constraint_schema "
                "AND k.constraint_name = rc.constraint_name "
                f"JOIN {isc}.key_column_usage r "
                "ON r.constraint_schema = rc.unique_constraint_schema "
                "AND r.constraint_name = rc.unique_constraint_name "
                "AND r.ordinal_position = k.position_in_unique_constraint "
                f"WHERE {filt('k')}"
            ),
            "checks": (
                "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                "tc.constraint_name AS constraint_name, cc.check_clause AS check_clause "
                f"FROM {isc}.table_constraints tc "
                f"JOIN {isc}.check_constraints cc "
                "ON cc.constraint_schema = tc.constraint_schema "
                "AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = 'CHECK' AND {filt('tc')}"
            ),
            "indexes": (
                "SELECT CAST(NULL AS VARCHAR(128)) AS table_schema, "
                "CAST(NULL AS VARCHAR(128)) AS table_name, "
                "CAST(NULL AS VARCHAR(128)) AS index_name, "
                "CAST(NULL AS BOOLEAN) AS is_unique, "
                "CAST(NULL AS VARCHAR(128)) AS column_name, "
                "CAST(NULL AS INTEGER) AS ordinal_position "
                f"FROM {isc}.tables t WHERE 1 = 0"
            ),
        }

    def build_catalog(self, rows):
        mt = _mt()

        def key(r):
            return (str(r["table_schema"]).upper(), str(r["table_name"]).upper())

        def flag(v):
            if isinstance(v, str):
                return v.upper() == "YES"
            return bool(v)

        def action(v):
            return "no_action" if v is None else v.lower().replace(" ", "_")

        def grouped(name, group_field):
            groups = {}
            for r in rows.get(name, []):
                groups.setdefault((key(r), r[group_field]), []).append(r)
            for g in groups.values():
                g.sort(key=lambda r: r["ordinal_position"])
            return groups

        nodes = {}
        by_key = {}
        for r in rows.get("tables", []):
            node = mt.Node(
                resource_type="table",
                name=r["table_name"],
                schema=r["table_schema"],
                description=r.get("comment") or "",
            )
            node.unique_id = "table." + mt.relation_key(node)
            nodes[node.unique_id] = node
            by_key[key(r)] = node

        for r in sorted(rows.get("columns", []), key=lambda r: r["ordinal_position"]):
            node = by_key.get(key(r))
            if node is None:
                continue
            raw_type = r["data_type"]
            physical = self.normalize_physical(raw_type)
            try:
                logical = self.logical_type(raw_type)
            except Exception:
                logical = physical
            node.columns.append(
                mt.Column(
                    name=r["column_name"],
                    type=logical,
                    nullable=flag(r["is_nullable"]),
                    default=self.normalize_default(r.get("column_default")),
                    identity=flag(r.get("is_identity")),
                    description=r.get("comment") or "",
                    meta={"physical_type": physical},
                )
            )

        for (tkey, cname), g in grouped("key_constraints", "constraint_name").items():
            node = by_key.get(tkey)
            if node is None:
                continue
            k = mt.KeyConstraint(name=cname, columns=[r["column_name"] for r in g])
            if g[0]["constraint_type"] == "PRIMARY KEY":
                node.primary_key = k
            else:
                node.unique_keys.append(k)

        for (tkey, cname), g in grouped("foreign_keys", "constraint_name").items():
            node = by_key.get(tkey)
            if node is None:
                continue
            ref = mt.Node(name=g[0]["ref_table"], schema=g[0]["ref_schema"])
            node.foreign_keys.append(
                mt.ForeignKey(
                    name=cname,
                    columns=[r["column_name"] for r in g],
                    ref_unique_id="table." + mt.relation_key(ref),
                    referenced_columns=[r["ref_column"] for r in g],
                    on_delete=action(g[0].get("on_delete")),
                    on_update=action(g[0].get("on_update")),
                )
            )

        for r in rows.get("checks", []):
            node = by_key.get(key(r))
            if node is None:
                continue
            node.checks.append(mt.Check(name=r["constraint_name"], expression=r["check_clause"]))

        for (tkey, iname), g in grouped("indexes", "index_name").items():
            node = by_key.get(tkey)
            if node is None:
                continue
            node.indexes.append(
                mt.Index(
                    name=iname,
                    columns=[r["column_name"] for r in g],
                    unique=flag(g[0]["is_unique"]),
                )
            )

        return mt.Manifest(project_name=None, nodes=nodes)

    # -- queries -----------------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind == "not_null":
            return f"SELECT * FROM {rel} WHERE {self.quote_identifier(_g(k, 'name'))} IS NULL"
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_g(k, 'expression')})"
        cols = [self.quote_identifier(c) for c in _g(k, "columns")]
        col_list = ", ".join(cols)
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
        if kind == "foreign_key":
            ref = self.relation(self._ref_node(_g(k, "ref_unique_id")))
            refs = [self.quote_identifier(c) for c in _g(k, "referenced_columns")]
            join = " AND ".join(f"p.{rc} = c.{cc}" for rc, cc in zip(refs, cols))
            return (
                f"SELECT {col_list} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                f"(SELECT 1 FROM {ref} p WHERE {join})"
            )
        sql = (
            f"SELECT {col_list}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
            f"GROUP BY {col_list} HAVING COUNT(*) > 1"
        )
        if kind == "primary_key":
            any_null = " OR ".join(f"{c} IS NULL" for c in cols)
            sql += f" UNION ALL SELECT {col_list}, 1 FROM {rel} WHERE {any_null}"
        return sql

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
