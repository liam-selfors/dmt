"""Snowflake dialect for dmt.

Renders dmt models as Snowflake DDL, maps logical types to Snowflake types
and back, and builds the introspection queries that read a Snowflake
schema through INFORMATION_SCHEMA and SHOW commands.
"""

import importlib.util
import os
import re
import sys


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


def _load_dep(repo_root, slug, modname):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    package_dir = None
    if not os.path.isfile(path):
        package_dir = os.path.join(base, modname)
        path = os.path.join(package_dir, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(modname)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    if package_dir is None:
        spec = importlib.util.spec_from_file_location(modname, path)
    else:
        spec = importlib.util.spec_from_file_location(
            modname, path, submodule_search_locations=[os.path.dirname(path)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _load_core(repo_root):
    return _load_dep(repo_root, "dialect-core", "dialect_core")


# ---------------------------------------------------------------------------
# Type mapping
# ---------------------------------------------------------------------------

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

_NORMALIZE_RULES = [
    (r"VARCHAR|STRING|TEXT", "VARCHAR(16777216)"),
    (r"(?:TEXT|STRING)\((\d+)\)", r"VARCHAR(\1)"),
    (r"NUMBER|INT|INTEGER|BIGINT|SMALLINT|TINYINT|BYTEINT", "NUMBER(38,0)"),
    (r"(?:DECIMAL|NUMERIC)\((\d+,\d+)\)", r"NUMBER(\1)"),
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

_BOOL_OPTIONS = ("transient", "change_tracking", "rely_constraints", "pipe_loaded")


def _apply_rules(rules, text):
    for pattern, replacement in rules:
        m = re.fullmatch(pattern, text)
        if m:
            return m.expand(replacement)
    return None


def _snowflake(node):
    if node is None:
        return {}
    return (node.physical or {}).get("snowflake") or {}


# ---------------------------------------------------------------------------
# Dialect class (built per loaded dialect-core module)
# ---------------------------------------------------------------------------

_CLASSES = {}


def _make_class(core):
    Base = core.BaseDialect
    Unsupported = core.UnsupportedOperation

    class SnowflakeDialect(Base):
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
            self._snowflake_node = None

        # -- identifiers and types ------------------------------------------

        def fold_identifier(self, name):
            return name.upper()

        def render_type(self, type_text):
            t = type_text.strip().lower()
            if t.startswith("array<"):
                return "ARRAY"
            if t.startswith("struct<"):
                return "OBJECT"
            if t in _SIMPLE_TYPES:
                return _SIMPLE_TYPES[t]
            m = re.fullmatch(r"(\w+)\s*\((.*)\)", t)
            args = re.sub(r"\s+", "", m.group(2))
            return _PARAM_TYPES[m.group(1)] + "(" + args + ")"

        def normalize_physical(self, text):
            t = super().normalize_physical(text)
            mapped = _apply_rules(_NORMALIZE_RULES, t)
            return t if mapped is None else mapped

        def logical_type(self, physical):
            t = self.normalize_physical(physical)
            mapped = _apply_rules(_LOGICAL_RULES, t)
            if mapped is None:
                return super().logical_type(t)
            return mapped

        # -- pipe guard -----------------------------------------------------

        def _refuse_pipe_loaded(self, n):
            if _snowflake(n).get("pipe_loaded"):
                raise Unsupported(
                    self.relation(n)
                    + " is loaded by a Snowpipe pipe (physical.snowflake.pipe_loaded):"
                    " Snowflake cannot add or drop its checks and dmt does not rebuild it;"
                    " give its checks enforcement: test or change them with the pipe dropped")

        # -- renderers ------------------------------------------------------

        def identity_clause(self, column):
            return "IDENTITY(1,1)"

        def mode_suffix(self, kind, mode):
            if mode == "informational":
                if _snowflake(self._snowflake_node).get("rely_constraints"):
                    return " NOT ENFORCED RELY"
                return " NOT ENFORCED"
            return super().mode_suffix(kind, mode)

        def table_options(self, n):
            opts = _snowflake(n)
            text = ""
            if "cluster_by" in opts:
                cols = ", ".join(self.quote_identifier(c) for c in opts["cluster_by"])
                text += " CLUSTER BY (" + cols + ")"
            if "data_retention_time_in_days" in opts:
                text += " DATA_RETENTION_TIME_IN_DAYS = " + str(opts["data_retention_time_in_days"])
            if "change_tracking" in opts:
                text += " CHANGE_TRACKING = " + ("TRUE" if opts["change_tracking"] else "FALSE")
            return text

        def validate_physical(self, options):
            messages = []
            for k, v in options.items():
                if k in _BOOL_OPTIONS:
                    if not isinstance(v, bool):
                        messages.append(k + " must be a boolean")
                elif k == "cluster_by":
                    if not (isinstance(v, list) and v and all(isinstance(c, str) for c in v)):
                        messages.append("cluster_by must be a non-empty list of column names")
                elif k == "data_retention_time_in_days":
                    if not (isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 90):
                        messages.append(
                            "data_retention_time_in_days must be an integer between 0 and 90")
                else:
                    messages.append("unknown physical option " + k)
            return messages

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            previous = self._snowflake_node
            self._snowflake_node = n
            try:
                statements = super().create_table(
                    n, modes, foreign_keys=foreign_keys, indexes=indexes)
            finally:
                self._snowflake_node = previous
            if _snowflake(n).get("transient"):
                statements[0] = "CREATE TRANSIENT TABLE " + statements[0][len("CREATE TABLE "):]
            return statements

        def add_constraint(self, n, kind, k, m, *, not_valid=False):
            if kind == "check":
                self._refuse_pipe_loaded(n)
            previous = self._snowflake_node
            self._snowflake_node = n
            try:
                statements = super().add_constraint(n, kind, k, m, not_valid=not_valid)
            finally:
                self._snowflake_node = previous
            if kind == "check" and m == "native":
                statements = [s + " ENABLE NOVALIDATE" for s in statements]
            return statements

        def add_constraint_warning(self, n, kind, k, m):
            if kind == "check" and m == "native":
                return ("check " + k.name + " on " + self.relation(n)
                        + " is added with ENABLE NOVALIDATE: Snowflake does not check rows"
                        " already in the table; run dmt plan --preflight to find them")
            return None

        def drop_constraint(self, n, kind, name):
            if kind == "check":
                self._refuse_pipe_loaded(n)
            return super().drop_constraint(n, kind, name)

        def rebuild_table(self, old, new, modes):
            self._refuse_pipe_loaded(new)
            return super().rebuild_table(old, new, modes)

        def alter_column_default(self, n, c):
            if c.default is None:
                return super().alter_column_default(n, c)
            raise Unsupported(
                self.relation(n) + ": Snowflake cannot set a default on existing column "
                + c.name)

        def _privilege(self, g):
            return "ALL PRIVILEGES" if g.privilege.lower() == "all" else g.privilege.upper()

        def grant(self, n, g):
            rel = self.relation(n)
            priv = self._privilege(g)
            return ["GRANT " + priv + " ON TABLE " + rel + " TO ROLE " + self.quote_identifier(r)
                    for r in g.to]

        def revoke(self, n, g):
            rel = self.relation(n)
            priv = self._privilege(g)
            return ["REVOKE " + priv + " ON TABLE " + rel + " FROM ROLE "
                    + self.quote_identifier(r) for r in g.to]

        # -- introspection --------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            if database is None:
                raise ValueError("snowflake introspection requires a database")
            db = self.quote_identifier(database)
            in_list = "(" + ", ".join(self.string_literal(s.upper()) for s in schemas) + ")"

            tables = (
                "SELECT TABLE_SCHEMA AS table_schema, TABLE_NAME AS table_name, "
                "COMMENT AS comment "
                "FROM " + db + ".INFORMATION_SCHEMA.TABLES "
                "WHERE TABLE_TYPE = 'BASE TABLE' AND UPPER(TABLE_SCHEMA) IN " + in_list + " "
                "ORDER BY TABLE_SCHEMA, TABLE_NAME")

            columns = (
                "SELECT c.TABLE_SCHEMA AS table_schema, c.TABLE_NAME AS table_name, "
                "c.COLUMN_NAME AS column_name, c.ORDINAL_POSITION AS ordinal_position, "
                "CASE WHEN c.DATA_TYPE = 'NUMBER' THEN 'NUMBER(' || c.NUMERIC_PRECISION || ',' "
                "|| c.NUMERIC_SCALE || ')' "
                "WHEN c.DATA_TYPE = 'TEXT' THEN 'VARCHAR(' || c.CHARACTER_MAXIMUM_LENGTH || ')' "
                "WHEN c.DATA_TYPE = 'BINARY' THEN 'BINARY(' || c.CHARACTER_MAXIMUM_LENGTH || ')' "
                "ELSE c.DATA_TYPE END AS data_type, "
                "c.IS_NULLABLE AS is_nullable, c.COLUMN_DEFAULT AS column_default, "
                "c.COMMENT AS comment, c.IS_IDENTITY AS is_identity "
                "FROM " + db + ".INFORMATION_SCHEMA.COLUMNS c "
                "JOIN " + db + ".INFORMATION_SCHEMA.TABLES t "
                "ON t.TABLE_SCHEMA = c.TABLE_SCHEMA AND t.TABLE_NAME = c.TABLE_NAME "
                "WHERE t.TABLE_TYPE = 'BASE TABLE' AND UPPER(c.TABLE_SCHEMA) IN " + in_list + " "
                "ORDER BY c.TABLE_SCHEMA, c.TABLE_NAME, c.ORDINAL_POSITION")

            def key_select(constraint_type, source):
                return (
                    "SELECT \"schema_name\" AS table_schema, \"table_name\" AS table_name, "
                    "\"constraint_name\" AS constraint_name, '" + constraint_type
                    + "' AS constraint_type, \"column_name\" AS column_name, "
                    "\"key_sequence\" AS ordinal_position FROM " + source + " "
                    "WHERE UPPER(\"schema_name\") IN " + in_list)

            key_constraints = (
                "SHOW PRIMARY KEYS IN DATABASE " + db + " ->> "
                "SHOW UNIQUE KEYS IN DATABASE " + db + " ->> "
                + key_select("PRIMARY KEY", "$2") + " UNION ALL "
                + key_select("UNIQUE", "$1"))

            foreign_keys = (
                "SHOW IMPORTED KEYS IN DATABASE " + db + " ->> "
                "SELECT \"fk_schema_name\" AS table_schema, \"fk_table_name\" AS table_name, "
                "\"fk_name\" AS constraint_name, \"fk_column_name\" AS column_name, "
                "\"key_sequence\" AS ordinal_position, \"pk_schema_name\" AS ref_schema, "
                "\"pk_table_name\" AS ref_table, \"pk_column_name\" AS ref_column, "
                "\"delete_rule\" AS on_delete, \"update_rule\" AS on_update "
                "FROM $1 WHERE UPPER(\"fk_schema_name\") IN " + in_list)

            checks = (
                "SELECT CONSTRAINT_SCHEMA AS table_schema, CONSTRAINT_TABLE AS table_name, "
                "CONSTRAINT_NAME AS constraint_name, CHECK_CLAUSE AS check_clause "
                "FROM " + db + ".INFORMATION_SCHEMA.CHECK_CONSTRAINTS "
                "WHERE UPPER(CONSTRAINT_SCHEMA) IN " + in_list)

            indexes = (
                "SELECT NULL AS table_schema, NULL AS table_name, NULL AS index_name, "
                "NULL AS is_unique, NULL AS column_name, NULL AS ordinal_position "
                "WHERE 1 = 0")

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
    cls = _CLASSES.get(core)
    if cls is None:
        cls = _make_class(core)
        _CLASSES[core] = cls
    return cls


SnowflakeDialect = _class_for(_load_core(None))


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("unknown snowflake variant " + repr(variant))
    cls = _class_for(_load_core(repo_root))
    return cls(quoting=quoting)
