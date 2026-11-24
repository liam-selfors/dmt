"""Databricks dialect: Unity Catalog Delta tables rendered as Databricks SQL."""

import importlib.util
import os
import re
import sys


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_dependency(repo_root, slug, module_name):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
        locations = [os.path.dirname(path)]
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _split_top(text):
    parts = []
    depth = 0
    current = ""
    for ch in text:
        if ch in "<(":
            depth += 1
        elif ch in ">)":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += ch
    parts.append(current)
    return parts


_TYPES = {
    "string": "STRING",
    "char": "STRING",
    "uuid": "STRING",
    "smallint": "SMALLINT",
    "integer": "INT",
    "bigint": "BIGINT",
    "float32": "FLOAT",
    "float64": "DOUBLE",
    "boolean": "BOOLEAN",
    "date": "DATE",
    "timestamp": "TIMESTAMP_NTZ",
    "timestamp_tz": "TIMESTAMP",
    "binary": "BINARY",
    "json": "VARIANT",
}

_LOGICAL = {
    "STRING": "string",
    "INT": "integer",
    "DOUBLE": "float64",
    "FLOAT": "float32",
    "TIMESTAMP_NTZ": "timestamp",
    "TIMESTAMP": "timestamp_tz",
    "BINARY": "binary",
    "VARIANT": "json",
}

_NORMALIZE = [
    (r"\b(?:VAR)?CHAR\(\d+\)", "STRING"),
    (r"\bINTEGER\b", "INT"),
    (r"\bLONG\b", "BIGINT"),
    (r"\bSHORT\b", "SMALLINT"),
    (r"\bREAL\b", "FLOAT"),
    (r"\b(?:DEC|NUMERIC)\b", "DECIMAL"),
    (r":\s+", ":"),
]

_PRIVILEGES = {
    "insert": "MODIFY",
    "update": "MODIFY",
    "delete": "MODIFY",
    "all": "ALL PRIVILEGES",
}


def _is_names(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _is_str_mapping(value):
    return isinstance(value, dict) and all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    )


_OPTIONS = {
    "partitioned_by": (_is_names, "list of column names"),
    "cluster_by": (_is_names, "list of column names"),
    "location": (lambda v: isinstance(v, str), "string"),
    "table_properties": (_is_str_mapping, "mapping of string to string"),
    "column_mapping": (lambda v: isinstance(v, bool), "bool"),
}


def _make_class(core):
    base_class = getattr(core, "BaseDialect")
    capabilities_class = getattr(core, "Capabilities")
    unsupported = getattr(core, "UnsupportedOperation")

    class DatabricksDialect(base_class):
        quote_open = "`"
        quote_close = "`"

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "databricks"
            self.variant = None
            self.quote_open = "`"
            self.quote_close = "`"
            self.capabilities = capabilities_class(
                dialect="databricks",
                modes={
                    "primary_key": ["informational"],
                    "unique": [],
                    "foreign_key": ["informational"],
                    "check": ["native"],
                },
                defaults={
                    "primary_key": "informational",
                    "unique": "test",
                    "foreign_key": "informational",
                    "check": "native",
                },
                inline={
                    "primary_key": True,
                    "unique": False,
                    "foreign_key": True,
                    "check": False,
                },
                alter_add={
                    "primary_key": True,
                    "unique": False,
                    "foreign_key": True,
                    "check": True,
                },
                fk_actions=False,
                transactional_ddl=False,
                indexes=False,
                alter_type=False,
                max_identifier_length=255,
            )

        # Types

        def render_type(self, type_text):
            t = type_text.strip()
            head = re.split(r"[(<\s]", t, 1)[0].lower()
            if head == "array":
                inner = t[t.index("<") + 1:t.rindex(">")]
                return "ARRAY<" + self.render_type(inner) + ">"
            if head == "struct":
                inner = t[t.index("<") + 1:t.rindex(">")]
                fields = []
                for field in _split_top(inner):
                    name, _, field_type = field.partition(":")
                    fields.append(name.strip() + ": " + self.render_type(field_type))
                return "STRUCT<" + ", ".join(fields) + ">"
            if head in ("time", "geography"):
                raise unsupported("databricks does not support type " + t)
            if head == "decimal":
                return re.sub(r"\s+", "", t).upper()
            if head in _TYPES:
                return _TYPES[head]
            return super().render_type(type_text)

        def normalize_physical(self, text):
            s = super().normalize_physical(text)
            for pattern, replacement in _NORMALIZE:
                s = re.sub(pattern, replacement, s)
            return s

        def logical_type(self, physical):
            s = self.normalize_physical(physical)
            head = re.split(r"[(<]", s, 1)[0]
            if head == "ARRAY":
                return "array<" + self.logical_type(s[6:-1]) + ">"
            if head == "STRUCT":
                fields = []
                for field in _split_top(s[7:-1]):
                    name, _, field_type = field.partition(":")
                    fields.append(name.lower() + ":" + self.logical_type(field_type))
                return "struct<" + ",".join(fields) + ">"
            if s in _LOGICAL:
                return _LOGICAL[s]
            return super().logical_type(s)

        def string_literal(self, value):
            escaped = (
                value.replace("\\", "\\\\")
                .replace("'", "\\'")
                .replace("\n", "\\n")
                .replace("\r", "\\r")
            )
            return "'" + escaped + "'"

        # Renderers

        def column_definition(self, column):
            sql = super().column_definition(column)
            description = _get(column, "description")
            if description:
                sql += " COMMENT " + self.string_literal(description)
            return sql

        def table_options(self, node):
            options = _get(node, "physical").get("databricks", {})
            sql = " USING DELTA"
            if "partitioned_by" in options:
                cols = ", ".join(self.quote_identifier(c) for c in options["partitioned_by"])
                sql += " PARTITIONED BY (" + cols + ")"
            elif "cluster_by" in options:
                cols = ", ".join(self.quote_identifier(c) for c in options["cluster_by"])
                sql += " CLUSTER BY (" + cols + ")"
            if "location" in options:
                sql += " LOCATION " + self.string_literal(options["location"])
            description = _get(node, "description")
            if description:
                sql += " COMMENT " + self.string_literal(description)
            props = []
            if options.get("column_mapping", True):
                props.append(("delta.columnMapping.mode", "name"))
                props.append(("delta.minReaderVersion", "2"))
                props.append(("delta.minWriterVersion", "5"))
            if any(_get(c, "default") is not None for c in _get(node, "columns")):
                props.append(("delta.feature.allowColumnDefaults", "supported"))
            user_props = options.get("table_properties", {})
            for key in sorted(user_props):
                props.append((key, user_props[key]))
            if props:
                sql += " TBLPROPERTIES (" + ", ".join(
                    self.string_literal(k) + " = " + self.string_literal(v)
                    for k, v in props
                ) + ")"
            return sql

        def create_table(self, node, modes, *, foreign_keys=True):
            statements = super().create_table(node, modes, foreign_keys=foreign_keys)
            comments = set(self.comment_table(node))
            for column in _get(node, "columns"):
                comments.update(self.comment_column(node, column))
            return [s for s in statements if s not in comments]

        def comment_column(self, node, column):
            description = _get(column, "description")
            if not description:
                return []
            return [
                "ALTER TABLE " + self.relation(node)
                + " ALTER COLUMN " + self.quote_identifier(_get(column, "name"))
                + " COMMENT " + self.string_literal(description)
            ]

        def alter_column_default(self, node, column):
            prefix = (
                "ALTER TABLE " + self.relation(node)
                + " ALTER COLUMN " + self.quote_identifier(_get(column, "name"))
            )
            default = _get(column, "default")
            if default is None:
                return [prefix + " DROP DEFAULT"]
            return [prefix + " SET DEFAULT " + self.render_default(default)]

        def _privilege(self, grant):
            privilege = _get(grant, "privilege")
            return _PRIVILEGES.get(privilege, privilege.upper())

        def grant(self, node, grant):
            privilege = self._privilege(grant)
            rel = self.relation(node)
            return [
                "GRANT " + privilege + " ON TABLE " + rel + " TO `" + p + "`"
                for p in _get(grant, "to")
            ]

        def revoke(self, node, grant):
            privilege = self._privilege(grant)
            rel = self.relation(node)
            return [
                "REVOKE " + privilege + " ON TABLE " + rel + " FROM `" + p + "`"
                for p in _get(grant, "to")
            ]

        # Physical options

        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                if key not in _OPTIONS:
                    messages.append("unknown physical option " + key)
                    continue
                check, expected = _OPTIONS[key]
                if not check(value):
                    messages.append(key + " must be " + expected)
            if "partitioned_by" in options and "cluster_by" in options:
                messages.append("partitioned_by and cluster_by cannot be combined")
            return messages

        # Introspection

        def introspection_queries(self, schemas, database=None):
            if database is None:
                raise ValueError("databricks introspection requires a database (catalog)")
            info = self.quote_identifier(database) + ".information_schema"
            in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
            return {
                "tables": (
                    "SELECT table_schema, table_name, comment"
                    " FROM " + info + ".tables"
                    " WHERE lower(table_schema) IN (" + in_list + ")"
                    " AND table_type <> 'VIEW'"
                ),
                "columns": (
                    "SELECT table_schema, table_name, column_name, ordinal_position,"
                    " full_data_type AS data_type, is_nullable, column_default,"
                    " comment, is_identity"
                    " FROM " + info + ".columns"
                    " WHERE lower(table_schema) IN (" + in_list + ")"
                ),
                "key_constraints": (
                    "SELECT tc.table_schema, tc.table_name, tc.constraint_name,"
                    " tc.constraint_type, kcu.column_name, kcu.ordinal_position"
                    " FROM " + info + ".table_constraints tc"
                    " JOIN " + info + ".key_column_usage kcu"
                    " ON kcu.constraint_catalog = tc.constraint_catalog"
                    " AND kcu.constraint_schema = tc.constraint_schema"
                    " AND kcu.constraint_name = tc.constraint_name"
                    " WHERE tc.constraint_type = 'PRIMARY KEY'"
                    " AND lower(tc.table_schema) IN (" + in_list + ")"
                ),
                "foreign_keys": (
                    "SELECT kcu.table_schema, kcu.table_name, kcu.constraint_name,"
                    " kcu.column_name, kcu.ordinal_position,"
                    " ccu.table_schema AS ref_schema, ccu.table_name AS ref_table,"
                    " ccu.column_name AS ref_column,"
                    " rc.delete_rule AS on_delete, rc.update_rule AS on_update"
                    " FROM " + info + ".referential_constraints rc"
                    " JOIN " + info + ".key_column_usage kcu"
                    " ON kcu.constraint_catalog = rc.constraint_catalog"
                    " AND kcu.constraint_schema = rc.constraint_schema"
                    " AND kcu.constraint_name = rc.constraint_name"
                    " JOIN " + info + ".key_column_usage pk"
                    " ON pk.constraint_catalog = rc.unique_constraint_catalog"
                    " AND pk.constraint_schema = rc.unique_constraint_schema"
                    " AND pk.constraint_name = rc.unique_constraint_name"
                    " AND pk.ordinal_position = kcu.position_in_unique_constraint"
                    " JOIN " + info + ".constraint_column_usage ccu"
                    " ON ccu.constraint_catalog = rc.unique_constraint_catalog"
                    " AND ccu.constraint_schema = rc.unique_constraint_schema"
                    " AND ccu.constraint_name = rc.unique_constraint_name"
                    " AND ccu.column_name = pk.column_name"
                    " WHERE lower(kcu.table_schema) IN (" + in_list + ")"
                ),
                "checks": (
                    "SELECT tc.table_schema, tc.table_name, cc.constraint_name,"
                    " cc.check_clause"
                    " FROM " + info + ".check_constraints cc"
                    " JOIN " + info + ".table_constraints tc"
                    " ON tc.constraint_catalog = cc.constraint_catalog"
                    " AND tc.constraint_schema = cc.constraint_schema"
                    " AND tc.constraint_name = cc.constraint_name"
                    " WHERE lower(tc.table_schema) IN (" + in_list + ")"
                ),
                "indexes": (
                    "SELECT CAST(NULL AS STRING) AS table_schema,"
                    " CAST(NULL AS STRING) AS table_name,"
                    " CAST(NULL AS STRING) AS index_name,"
                    " CAST(NULL AS BOOLEAN) AS is_unique,"
                    " CAST(NULL AS STRING) AS column_name,"
                    " CAST(NULL AS INT) AS ordinal_position"
                    " WHERE 1 = 0"
                ),
            }

    return DatabricksDialect


_CLASSES = {}


def _dialect_class(core):
    if core not in _CLASSES:
        _CLASSES[core] = _make_class(core)
    return _CLASSES[core]


_core = _load_dependency(None, "dialect-core", "dialect_core")
DatabricksDialect = _dialect_class(_core)


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("databricks dialect has no variant " + repr(variant))
    core = _load_dependency(repo_root, "dialect-core", "dialect_core")
    return _dialect_class(core)(quoting=quoting)
