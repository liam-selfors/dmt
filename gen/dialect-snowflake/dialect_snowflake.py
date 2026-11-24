"""Snowflake dialect for dmt."""

import importlib.util
import os
import re
import sys


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load(repo_root, slug, modname):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, modname + ".py")
    if os.path.isfile(flat):
        path, search = flat, None
    else:
        path = os.path.join(base, modname, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


_NORMALIZE_RULES = [
    (r"VARCHAR|STRING|TEXT", "VARCHAR(16777216)"),
    (r"(?:STRING|TEXT)\((\d+)\)", r"VARCHAR(\1)"),
    (r"NUMBER|INT|INTEGER|BIGINT|SMALLINT|TINYINT|BYTEINT", "NUMBER(38,0)"),
    (r"(?:DECIMAL|NUMERIC)\((\d+),(\d+)\)", r"NUMBER(\1,\2)"),
    (r"DOUBLE|DOUBLE PRECISION|REAL|FLOAT4|FLOAT8", "FLOAT"),
    (r"TIMESTAMP_NTZ\(9\)|DATETIME|TIMESTAMP", "TIMESTAMP_NTZ"),
    (r"TIMESTAMP_TZ\(9\)", "TIMESTAMP_TZ"),
    (r"TIME\(9\)", "TIME"),
    (r"BINARY\(8388608\)", "BINARY"),
]

_LOGICAL_RULES = [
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

_SIMPLE_TYPES = {
    "string": "VARCHAR",
    "smallint": "NUMBER(38,0)",
    "integer": "NUMBER(38,0)",
    "bigint": "NUMBER(38,0)",
    "float32": "FLOAT",
    "float64": "FLOAT",
    "boolean": "BOOLEAN",
    "date": "DATE",
    "time": "TIME",
    "timestamp": "TIMESTAMP_NTZ",
    "timestamp_tz": "TIMESTAMP_TZ",
    "binary": "BINARY",
    "json": "VARIANT",
    "uuid": "VARCHAR(36)",
    "geography": "GEOGRAPHY",
}

_PARAM_TYPES = {
    "string": "VARCHAR",
    "char": "CHAR",
    "decimal": "NUMBER",
    "binary": "BINARY",
}

_BOOL_OPTIONS = ("transient", "change_tracking", "rely_constraints")

_CLASSES = {}


def _build_class(core):
    base = core.BaseDialect

    class SnowflakeDialect(base):
        name = "snowflake"
        variant = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "snowflake"
            self.variant = None
            self._node = None
            self.capabilities = core.Capabilities(
                dialect="snowflake",
                modes={
                    "primary_key": ["informational"],
                    "unique": ["informational"],
                    "foreign_key": ["informational"],
                    "check": [],
                },
                defaults={
                    "primary_key": "informational",
                    "unique": "informational",
                    "foreign_key": "informational",
                    "check": "test",
                },
                inline={
                    "primary_key": True,
                    "unique": True,
                    "foreign_key": True,
                    "check": False,
                },
                alter_add={
                    "primary_key": True,
                    "unique": True,
                    "foreign_key": True,
                    "check": False,
                },
                fk_actions=False,
                transactional_ddl=False,
                indexes=False,
                max_identifier_length=255,
            )

        # -- options -------------------------------------------------------

        @staticmethod
        def _options(n):
            physical = _get(n, "physical") or {}
            return physical.get("snowflake") or {}

        # -- types ---------------------------------------------------------

        def render_type(self, type_text):
            text = type_text.strip().lower()
            if text.startswith("array<"):
                return "ARRAY"
            if text.startswith("struct<"):
                return "OBJECT"
            m = re.fullmatch(r"([a-z0-9_]+)(?:\((.*)\))?", text)
            if m:
                kind, args = m.group(1), m.group(2)
                if args is None and kind in _SIMPLE_TYPES:
                    return _SIMPLE_TYPES[kind]
                if args is not None and kind in _PARAM_TYPES:
                    return "%s(%s)" % (_PARAM_TYPES[kind], re.sub(r"\s+", "", args))
            return super().render_type(type_text)

        def normalize_physical(self, text):
            normalized = super().normalize_physical(text)
            for pattern, replacement in _NORMALIZE_RULES:
                m = re.fullmatch(pattern, normalized)
                if m:
                    return m.expand(replacement)
            return normalized

        def logical_type(self, physical):
            normalized = self.normalize_physical(physical)
            for pattern, replacement in _LOGICAL_RULES:
                m = re.fullmatch(pattern, normalized)
                if m:
                    return m.expand(replacement)
            return super().logical_type(normalized)

        # -- renderers -----------------------------------------------------

        def identity_clause(self, column):
            return "IDENTITY(1,1)"

        def mode_suffix(self, kind, mode):
            if mode == "informational":
                if self._node is not None and self._options(self._node).get("rely_constraints"):
                    return " NOT ENFORCED RELY"
                return " NOT ENFORCED"
            return super().mode_suffix(kind, mode)

        def table_options(self, node):
            opts = self._options(node)
            text = ""
            if "cluster_by" in opts:
                cols = ", ".join(self.quote_identifier(c) for c in opts["cluster_by"])
                text += " CLUSTER BY (%s)" % cols
            if "data_retention_time_in_days" in opts:
                text += " DATA_RETENTION_TIME_IN_DAYS = %d" % opts["data_retention_time_in_days"]
            if "change_tracking" in opts:
                text += " CHANGE_TRACKING = %s" % ("TRUE" if opts["change_tracking"] else "FALSE")
            return text

        def validate_physical(self, options):
            errors = []
            for key, value in options.items():
                if key in _BOOL_OPTIONS:
                    if not isinstance(value, bool):
                        errors.append("%s must be a boolean" % key)
                elif key == "cluster_by":
                    if not (
                        isinstance(value, list)
                        and value
                        and all(isinstance(c, str) for c in value)
                    ):
                        errors.append("cluster_by must be a non-empty list of column names")
                elif key == "data_retention_time_in_days":
                    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 90:
                        errors.append(
                            "data_retention_time_in_days must be an integer between 0 and 90"
                        )
                else:
                    errors.append("unknown physical option %s" % key)
            return errors

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            previous = self._node
            self._node = n
            try:
                statements = super().create_table(
                    n, modes, foreign_keys=foreign_keys, indexes=indexes
                )
            finally:
                self._node = previous
            if self._options(n).get("transient"):
                statements = list(statements)
                statements[0] = "CREATE TRANSIENT TABLE " + statements[0][len("CREATE TABLE "):]
            return statements

        def add_constraint(self, n, kind, k, m):
            previous = self._node
            self._node = n
            try:
                return super().add_constraint(n, kind, k, m)
            finally:
                self._node = previous

        def alter_column_default(self, n, c):
            if _get(c, "default") is not None:
                raise core.UnsupportedOperation(
                    "snowflake cannot set a default on an existing column %s" % _get(c, "name")
                )
            return super().alter_column_default(n, c)

        def grant(self, n, g):
            return [" TO ROLE ".join(s.rsplit(" TO ", 1)) for s in super().grant(n, g)]

        def revoke(self, n, g):
            return [" FROM ROLE ".join(s.rsplit(" FROM ", 1)) for s in super().revoke(n, g)]

        # -- introspection -------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            if database is None:
                raise ValueError("snowflake introspection requires a database")
            db = self.quote_identifier(database)
            lit = self.string_literal
            schema_list = ", ".join(lit(s.upper()) for s in schemas)

            tables = (
                'SELECT table_schema AS "table_schema", table_name AS "table_name", '
                'comment AS "comment" '
                "FROM %s.INFORMATION_SCHEMA.TABLES "
                "WHERE table_type = %s AND UPPER(table_schema) IN (%s) "
                "ORDER BY table_schema, table_name"
            ) % (db, lit("BASE TABLE"), schema_list)

            columns = (
                'SELECT c.table_schema AS "table_schema", c.table_name AS "table_name", '
                'c.column_name AS "column_name", c.ordinal_position AS "ordinal_position", '
                "CASE "
                "WHEN c.data_type = %(number)s THEN %(number)s || %(open)s || c.numeric_precision || %(comma)s || c.numeric_scale || %(close)s "
                "WHEN c.data_type = %(text)s THEN %(varchar)s || %(open)s || c.character_maximum_length || %(close)s "
                "WHEN c.data_type = %(binary)s THEN %(binary)s || %(open)s || c.character_maximum_length || %(close)s "
                'ELSE c.data_type END AS "data_type", '
                'c.is_nullable AS "is_nullable", c.column_default AS "column_default", '
                'c.comment AS "comment", c.is_identity AS "is_identity" '
                "FROM %(db)s.INFORMATION_SCHEMA.COLUMNS c "
                "JOIN %(db)s.INFORMATION_SCHEMA.TABLES t "
                "ON t.table_schema = c.table_schema AND t.table_name = c.table_name "
                "WHERE t.table_type = %(base)s AND UPPER(c.table_schema) IN (%(schemas)s) "
                "ORDER BY c.table_schema, c.table_name, c.ordinal_position"
            ) % {
                "number": lit("NUMBER"),
                "text": lit("TEXT"),
                "varchar": lit("VARCHAR"),
                "binary": lit("BINARY"),
                "open": lit("("),
                "comma": lit(","),
                "close": lit(")"),
                "db": db,
                "base": lit("BASE TABLE"),
                "schemas": schema_list,
            }

            key_select = (
                'SELECT "schema_name" AS "table_schema", "table_name" AS "table_name", '
                '"constraint_name" AS "constraint_name", %s AS "constraint_type", '
                '"column_name" AS "column_name", "key_sequence" AS "ordinal_position" '
                'FROM %s WHERE UPPER("schema_name") IN (%s)'
            )
            key_constraints = (
                "SHOW PRIMARY KEYS IN DATABASE %s ->> SHOW UNIQUE KEYS IN DATABASE %s ->> "
                "%s UNION ALL %s"
            ) % (
                db,
                db,
                key_select % (lit("PRIMARY KEY"), "$2", schema_list),
                key_select % (lit("UNIQUE"), "$1", schema_list),
            )

            foreign_keys = (
                "SHOW IMPORTED KEYS IN DATABASE %s ->> "
                'SELECT "fk_schema_name" AS "table_schema", "fk_table_name" AS "table_name", '
                '"fk_name" AS "constraint_name", "fk_column_name" AS "column_name", '
                '"key_sequence" AS "ordinal_position", "pk_schema_name" AS "ref_schema", '
                '"pk_table_name" AS "ref_table", "pk_column_name" AS "ref_column", '
                '"delete_rule" AS "on_delete", "update_rule" AS "on_update" '
                'FROM $1 WHERE UPPER("fk_schema_name") IN (%s)'
            ) % (db, schema_list)

            checks = (
                'SELECT table_schema AS "table_schema", table_name AS "table_name", '
                'NULL AS "constraint_name", NULL AS "check_clause" '
                "FROM %s.INFORMATION_SCHEMA.TABLES WHERE 1 = 0"
            ) % db

            indexes = (
                'SELECT table_schema AS "table_schema", table_name AS "table_name", '
                'NULL AS "index_name", NULL AS "is_unique", NULL AS "column_name", '
                'NULL AS "ordinal_position" '
                "FROM %s.INFORMATION_SCHEMA.TABLES WHERE 1 = 0"
            ) % db

            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
            }

    return SnowflakeDialect


def _class_for(core):
    key = id(core)
    entry = _CLASSES.get(key)
    if entry is None or entry[0] is not core:
        entry = (core, _build_class(core))
        _CLASSES[key] = entry
    return entry[1]


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("unknown snowflake variant %s" % variant)
    core = _load(repo_root, "dialect-core", "dialect_core")
    return _class_for(core)(quoting=quoting)


def __getattr__(name):
    if name == "SnowflakeDialect":
        return _class_for(_load(None, "dialect-core", "dialect_core"))
    raise AttributeError(name)
