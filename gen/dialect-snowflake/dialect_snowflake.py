"""Snowflake dialect for dmt.

Renders dmt models as Snowflake DDL: primary, unique and foreign keys are
declared as informational (optionally RELY) constraints, CHECK constraints
as enforced ones.  Maps logical types to Snowflake types and back, and
reads a Snowflake schema through INFORMATION_SCHEMA and SHOW commands.
"""

import importlib.util
import os
import re
import sys


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(here) != "gen":
        parent = os.path.dirname(here)
        if parent == here:
            raise ImportError("no gen directory above " + os.path.abspath(__file__))
        here = parent
    return os.path.dirname(here)


def _load_dep(repo_root, slug, module_name):
    base = os.path.join(repo_root, "gen", slug) if repo_root is not None else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.exists(path):
        path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _snow(node):
    physical = _get(node, "physical") or {}
    return _get(physical, "snowflake") or {}


# ---------------------------------------------------------------------------
# Type mapping tables
# ---------------------------------------------------------------------------

_RENDER = [
    (r"smallint|integer|bigint", "NUMBER(38,0)"),
    (r"decimal\((\d+),(\d+)\)", r"NUMBER(\1,\2)"),
    (r"float32|float64", "FLOAT"),
    (r"timestamp", "TIMESTAMP_NTZ"),
    (r"timestamp_tz", "TIMESTAMP_TZ"),
    (r"binary", "BINARY"),
    (r"binary\((\d+)\)", r"BINARY(\1)"),
    (r"json", "VARIANT"),
    (r"uuid", "VARCHAR(36)"),
    (r"array<.*>", "ARRAY"),
    (r"struct<.*>", "OBJECT"),
    (r"geography", "GEOGRAPHY"),
]

_NORMALIZE = [
    (r"VARCHAR|STRING|TEXT", "VARCHAR(16777216)"),
    (r"(?:TEXT|STRING)\((\d+)\)", r"VARCHAR(\1)"),
    (r"NUMBER|INT|INTEGER|BIGINT|SMALLINT|TINYINT|BYTEINT", "NUMBER(38,0)"),
    (r"(?:DECIMAL|NUMERIC)\((\d+),(\d+)\)", r"NUMBER(\1,\2)"),
    (r"DOUBLE|DOUBLE PRECISION|REAL|FLOAT4|FLOAT8", "FLOAT"),
    (r"TIMESTAMP_NTZ\(9\)|DATETIME|TIMESTAMP", "TIMESTAMP_NTZ"),
    (r"TIMESTAMP_TZ\(9\)", "TIMESTAMP_TZ"),
    (r"TIME\(9\)", "TIME"),
    (r"BINARY\(8388608\)", "BINARY"),
]

_LOGICAL = [
    (r"NUMBER\(38,0\)", "bigint"),
    (r"NUMBER\((\d+),(\d+)\)", r"decimal(\1,\2)"),
    (r"VARCHAR\(16777216\)", "string"),
    (r"VARCHAR\((\d+)\)", r"string(\1)"),
    (r"FLOAT", "float64"),
    (r"TIMESTAMP_NTZ", "timestamp"),
    (r"TIMESTAMP_TZ|TIMESTAMP_LTZ", "timestamp_tz"),
    (r"VARIANT|ARRAY|OBJECT", "json"),
    (r"BINARY", "binary"),
    (r"GEOGRAPHY", "geography"),
]


def _map(table, text):
    for pattern, template in table:
        m = re.fullmatch(pattern, text)
        if m:
            return m.expand(template)
    return None


# ---------------------------------------------------------------------------
# Physical options
# ---------------------------------------------------------------------------

def _is_bool(v):
    return isinstance(v, bool)


def _is_cluster_by(v):
    return isinstance(v, list) and len(v) > 0 and all(isinstance(x, str) for x in v)


def _is_retention(v):
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 90


_OPTIONS = {
    "transient": (_is_bool, "a boolean"),
    "cluster_by": (_is_cluster_by, "a non-empty list of column names"),
    "data_retention_time_in_days": (_is_retention, "an integer between 0 and 90"),
    "change_tracking": (_is_bool, "a boolean"),
    "rely_constraints": (_is_bool, "a boolean"),
    "pipe_loaded": (_is_bool, "a boolean"),
}


_PIPE_MESSAGE = (
    "{rel} is loaded by a Snowpipe pipe (physical.snowflake.pipe_loaded): "
    "Snowflake cannot add or drop its checks and dmt does not rebuild it; "
    "give its checks enforcement: test or change them with the pipe dropped"
)

_CHECK_WARNING = (
    "check {name} on {rel} is added with ENABLE NOVALIDATE: Snowflake does not "
    "check rows already in the table; run dmt plan --preflight to find them"
)


# ---------------------------------------------------------------------------
# Dialect class (built over the loaded dialect-core BaseDialect)
# ---------------------------------------------------------------------------

_CLASSES = {}


def _make_class(core):
    Base = core.BaseDialect
    UnsupportedOperation = core.UnsupportedOperation

    class SnowflakeDialect(Base):
        _suffix_node = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "snowflake"
            self.variant = None
            self.capabilities = core.Capabilities(
                dialect="snowflake",
                modes={"primary_key": ["informational"],
                       "unique": ["informational"],
                       "foreign_key": ["informational"],
                       "check": ["native"]},
                defaults={"primary_key": "informational",
                          "unique": "informational",
                          "foreign_key": "informational",
                          "check": "test"},
                fk_actions=False,
                transactional_ddl=False,
                indexes=False,
                max_identifier_length=255,
            )

        # -- helpers --------------------------------------------------------

        def _enter(self, node):
            prev = self._suffix_node
            self._suffix_node = node
            return prev

        def _refuse_pipe(self, node):
            if _snow(node).get("pipe_loaded"):
                raise UnsupportedOperation(_PIPE_MESSAGE.format(rel=self.relation(node)))

        # -- types ----------------------------------------------------------

        def render_type(self, type_text):
            mapped = _map(_RENDER, type_text)
            if mapped is not None:
                return mapped
            return super().render_type(type_text)

        def normalize_physical(self, text):
            text = super().normalize_physical(text)
            mapped = _map(_NORMALIZE, text)
            if mapped is not None:
                return mapped
            return text

        def logical_type(self, physical):
            text = self.normalize_physical(physical)
            mapped = _map(_LOGICAL, text)
            if mapped is not None:
                return mapped
            return super().logical_type(text)

        # -- hooks ----------------------------------------------------------

        def identity_clause(self, column):
            return "IDENTITY(1,1)"

        def mode_suffix(self, kind, mode):
            if mode == "informational":
                if self._suffix_node is not None and _snow(self._suffix_node).get("rely_constraints"):
                    return " NOT ENFORCED RELY"
                return " NOT ENFORCED"
            return super().mode_suffix(kind, mode)

        def table_options(self, node):
            opts = _snow(node)
            out = ""
            if "cluster_by" in opts:
                cols = ", ".join(self.quote_identifier(c) for c in opts["cluster_by"])
                out += " CLUSTER BY (" + cols + ")"
            if "data_retention_time_in_days" in opts:
                out += " DATA_RETENTION_TIME_IN_DAYS = " + str(opts["data_retention_time_in_days"])
            if "change_tracking" in opts:
                out += " CHANGE_TRACKING = " + ("TRUE" if opts["change_tracking"] else "FALSE")
            return out

        def validate_physical(self, options):
            errors = []
            for key, value in options.items():
                if key not in _OPTIONS:
                    errors.append("unknown physical option " + key)
                    continue
                check, expected = _OPTIONS[key]
                if not check(value):
                    errors.append(key + " must be " + expected)
            return errors

        # -- renderers ------------------------------------------------------

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            prev = self._enter(n)
            try:
                stmts = list(super().create_table(
                    n, modes, foreign_keys=foreign_keys, indexes=indexes))
            finally:
                self._suffix_node = prev
            if _snow(n).get("transient"):
                stmts[0] = "CREATE TRANSIENT TABLE " + stmts[0][len("CREATE TABLE "):]
            return stmts

        def alter_column_default(self, n, c):
            if _get(c, "default") is not None:
                raise UnsupportedOperation(
                    "snowflake cannot set a default on existing column "
                    + str(_get(c, "name")) + " of " + self.relation(n))
            return super().alter_column_default(n, c)

        def _grants(self, verb, prep, n, g):
            priv = _get(g, "privilege")
            priv = "ALL PRIVILEGES" if priv.lower() == "all" else priv.upper()
            rel = self.relation(n)
            return ["%s %s ON TABLE %s %s ROLE %s"
                    % (verb, priv, rel, prep, self.quote_identifier(role))
                    for role in _get(g, "to")]

        def grant(self, n, g):
            return self._grants("GRANT", "TO", n, g)

        def revoke(self, n, g):
            return self._grants("REVOKE", "FROM", n, g)

        def add_constraint(self, n, kind, k, m):
            if kind == "check":
                self._refuse_pipe(n)
            prev = self._enter(n)
            try:
                stmts = list(super().add_constraint(n, kind, k, m))
            finally:
                self._suffix_node = prev
            if kind == "check" and m == "native":
                stmts = [s + " ENABLE NOVALIDATE" for s in stmts]
            return stmts

        def drop_constraint(self, n, kind, name):
            if kind == "check":
                self._refuse_pipe(n)
            return super().drop_constraint(n, kind, name)

        def rebuild_table(self, old, new, modes):
            self._refuse_pipe(new)
            return super().rebuild_table(old, new, modes)

        def add_constraint_warning(self, n, kind, k, m):
            if kind == "check" and m == "native":
                return _CHECK_WARNING.format(name=_get(k, "name"), rel=self.relation(n))
            return None

        # -- introspection --------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            if database is None:
                raise ValueError("snowflake introspection requires a database")
            db = self.quote_identifier(database)
            in_list = ", ".join(self.string_literal(s.upper()) for s in schemas)

            tables = (
                'SELECT TABLE_SCHEMA AS "table_schema", TABLE_NAME AS "table_name", '
                'COMMENT AS "comment" '
                "FROM %s.INFORMATION_SCHEMA.TABLES "
                "WHERE TABLE_TYPE = 'BASE TABLE' AND UPPER(TABLE_SCHEMA) IN (%s) "
                "ORDER BY TABLE_SCHEMA, TABLE_NAME" % (db, in_list)
            )
            columns = (
                'SELECT c.TABLE_SCHEMA AS "table_schema", c.TABLE_NAME AS "table_name", '
                'c.COLUMN_NAME AS "column_name", c.ORDINAL_POSITION AS "ordinal_position", '
                "CASE "
                "WHEN c.DATA_TYPE = 'TEXT' THEN 'VARCHAR(' || c.CHARACTER_MAXIMUM_LENGTH || ')' "
                "WHEN c.DATA_TYPE = 'BINARY' THEN 'BINARY(' || c.CHARACTER_MAXIMUM_LENGTH || ')' "
                "WHEN c.DATA_TYPE = 'NUMBER' THEN 'NUMBER(' || c.NUMERIC_PRECISION || ',' || c.NUMERIC_SCALE || ')' "
                'ELSE c.DATA_TYPE END AS "data_type", '
                'c.IS_NULLABLE AS "is_nullable", c.COLUMN_DEFAULT AS "column_default", '
                'c.COMMENT AS "comment", c.IS_IDENTITY AS "is_identity" '
                "FROM %s.INFORMATION_SCHEMA.COLUMNS c "
                "JOIN %s.INFORMATION_SCHEMA.TABLES t "
                "ON t.TABLE_SCHEMA = c.TABLE_SCHEMA AND t.TABLE_NAME = c.TABLE_NAME "
                "AND t.TABLE_TYPE = 'BASE TABLE' "
                "WHERE UPPER(c.TABLE_SCHEMA) IN (%s) "
                "ORDER BY c.TABLE_SCHEMA, c.TABLE_NAME, c.ORDINAL_POSITION" % (db, db, in_list)
            )

            def key_select(ctype, ref):
                return (
                    'SELECT "schema_name" AS "table_schema", "table_name" AS "table_name", '
                    '"constraint_name" AS "constraint_name", '
                    "'%s' AS \"constraint_type\", "
                    '"column_name" AS "column_name", "key_sequence" AS "ordinal_position" '
                    'FROM %s WHERE UPPER("schema_name") IN (%s)' % (ctype, ref, in_list)
                )

            key_constraints = (
                "SHOW PRIMARY KEYS IN DATABASE %s ->> "
                "SHOW UNIQUE KEYS IN DATABASE %s ->> "
                "%s UNION ALL %s"
                % (db, db, key_select("PRIMARY KEY", "$2"), key_select("UNIQUE", "$1"))
            )
            foreign_keys = (
                "SHOW IMPORTED KEYS IN DATABASE %s ->> "
                'SELECT "fk_schema_name" AS "table_schema", "fk_table_name" AS "table_name", '
                '"fk_name" AS "constraint_name", "fk_column_name" AS "column_name", '
                '"key_sequence" AS "ordinal_position", "pk_schema_name" AS "ref_schema", '
                '"pk_table_name" AS "ref_table", "pk_column_name" AS "ref_column", '
                '"delete_rule" AS "on_delete", "update_rule" AS "on_update" '
                'FROM $1 WHERE UPPER("fk_schema_name") IN (%s)' % (db, in_list)
            )
            checks = (
                'SELECT CONSTRAINT_SCHEMA AS "table_schema", CONSTRAINT_TABLE AS "table_name", '
                'CONSTRAINT_NAME AS "constraint_name", CHECK_CLAUSE AS "check_clause" '
                "FROM %s.INFORMATION_SCHEMA.CHECK_CONSTRAINTS "
                "WHERE UPPER(CONSTRAINT_SCHEMA) IN (%s)" % (db, in_list)
            )
            indexes = (
                'SELECT CAST(NULL AS VARCHAR) AS "table_schema", '
                'CAST(NULL AS VARCHAR) AS "table_name", '
                'CAST(NULL AS VARCHAR) AS "index_name", '
                'CAST(NULL AS BOOLEAN) AS "is_unique", '
                'CAST(NULL AS VARCHAR) AS "column_name", '
                'CAST(NULL AS NUMBER) AS "ordinal_position" '
                "WHERE 1 = 0"
            )
            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
            }

    return SnowflakeDialect


def _dialect_class(repo_root):
    core = _load_dep(repo_root, "dialect-core", "dialect_core")
    cls = _CLASSES.get(core.BaseDialect)
    if cls is None:
        cls = _make_class(core)
        _CLASSES[core.BaseDialect] = cls
    return cls


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("unknown snowflake dialect variant " + str(variant))
    return _dialect_class(repo_root)(quoting=quoting)


def __getattr__(name):
    if name == "SnowflakeDialect":
        return _dialect_class(None)
    raise AttributeError(name)
