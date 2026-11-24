"""Databricks dialect: Unity Catalog Delta tables."""

import importlib.util
import os
import re
import sys

_CORE_NAME = "dialect_core"
_CORE_DIR = os.path.join("gen", "dialect-core")

_CLASSES = {}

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
    (re.compile(r"\bINTEGER\b"), "INT"),
    (re.compile(r"\bLONG\b"), "BIGINT"),
    (re.compile(r"\bSHORT\b"), "SMALLINT"),
    (re.compile(r"\bREAL\b"), "FLOAT"),
    (re.compile(r"\b(?:VAR)?CHAR\(\d+\)"), "STRING"),
    (re.compile(r"\b(?:DEC|NUMERIC)\b"), "DECIMAL"),
    (re.compile(r":\s+"), ":"),
]

_PRIVILEGES = {
    "insert": "MODIFY",
    "update": "MODIFY",
    "delete": "MODIFY",
    "all": "ALL PRIVILEGES",
}

_EXPECTED = {
    "partitioned_by": "a list of column names",
    "cluster_by": "a list of column names",
    "location": "a string",
    "table_properties": "a mapping of string to string",
    "column_mapping": "a bool",
}


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_core(repo_root):
    directory = os.path.join(repo_root, _CORE_DIR) if repo_root is not None else None
    if directory is None or not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), _CORE_DIR)
    path = os.path.join(directory, _CORE_NAME + ".py")
    existing = sys.modules.get(_CORE_NAME)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(_CORE_NAME, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_CORE_NAME] = module
    spec.loader.exec_module(module)
    return module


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


def _valid(key, value):
    if key in ("partitioned_by", "cluster_by"):
        return isinstance(value, list) and all(isinstance(v, str) for v in value)
    if key == "location":
        return isinstance(value, str)
    if key == "table_properties":
        return isinstance(value, dict) and all(
            isinstance(k, str) and isinstance(v, str) for k, v in value.items()
        )
    return isinstance(value, bool)


def _capabilities(core):
    return core.Capabilities(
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


def _dialect_class(core):
    base = core.BaseDialect
    if base in _CLASSES:
        return _CLASSES[base]
    unsupported = core.UnsupportedOperation

    class DatabricksDialect(base):
        name = "databricks"
        variant = None
        quote_open = "`"
        quote_close = "`"

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "databricks"
            self.variant = None
            self.quote_open = "`"
            self.quote_close = "`"
            self.capabilities = _capabilities(core)

        # -- types -----------------------------------------------------

        def render_type(self, type_text):
            text = type_text.strip()
            low = text.lower()
            if low.startswith("array<") and low.endswith(">"):
                return "ARRAY<" + self.render_type(text[6:-1]) + ">"
            if low.startswith("struct<") and low.endswith(">"):
                fields = []
                for field in _split_top(text[7:-1]):
                    fname, _, ftype = field.partition(":")
                    fields.append(fname.strip() + ": " + self.render_type(ftype))
                return "STRUCT<" + ", ".join(fields) + ">"
            head = low.split("(")[0].strip()
            if head in ("time", "geography"):
                raise unsupported("databricks does not support type " + text)
            if head == "decimal":
                return "DECIMAL" + text[len("decimal"):].replace(" ", "")
            if head in _TYPES:
                return _TYPES[head]
            return super().render_type(text)

        def normalize_physical(self, text):
            result = super().normalize_physical(text)
            for pattern, replacement in _NORMALIZE:
                result = pattern.sub(replacement, result)
            return result

        def logical_type(self, physical):
            text = self.normalize_physical(physical)
            if text.startswith("ARRAY<") and text.endswith(">"):
                return "array<" + self.logical_type(text[6:-1]) + ">"
            if text.startswith("STRUCT<") and text.endswith(">"):
                fields = []
                for field in _split_top(text[7:-1]):
                    fname, _, ftype = field.partition(":")
                    fields.append(fname.strip().lower() + ":" + self.logical_type(ftype))
                return "struct<" + ",".join(fields) + ">"
            if text in _LOGICAL:
                return _LOGICAL[text]
            return super().logical_type(text)

        def string_literal(self, value):
            escaped = (
                value.replace("\\", "\\\\")
                .replace("'", "\\'")
                .replace("\n", "\\n")
                .replace("\r", "\\r")
            )
            return "'" + escaped + "'"

        # -- renderers ---------------------------------------------------

        def column_definition(self, c):
            sql = super().column_definition(c)
            description = _get(c, "description")
            if description:
                sql += " COMMENT " + self.string_literal(description)
            return sql

        def table_options(self, node):
            options = _get(_get(node, "physical") or {}, "databricks") or {}
            sql = " USING DELTA"
            partitioned = options.get("partitioned_by")
            if partitioned:
                sql += " PARTITIONED BY (" + ", ".join(
                    self.quote_identifier(c) for c in partitioned) + ")"
            clustered = options.get("cluster_by")
            if clustered:
                sql += " CLUSTER BY (" + ", ".join(
                    self.quote_identifier(c) for c in clustered) + ")"
            location = options.get("location")
            if location:
                sql += " LOCATION " + self.string_literal(location)
            description = _get(node, "description")
            if description:
                sql += " COMMENT " + self.string_literal(description)
            props = []
            if options.get("column_mapping", True):
                props.append(("delta.columnMapping.mode", "name"))
                props.append(("delta.minReaderVersion", "2"))
                props.append(("delta.minWriterVersion", "5"))
            if any(_get(c, "default") is not None for c in (_get(node, "columns") or [])):
                props.append(("delta.feature.allowColumnDefaults", "supported"))
            user = options.get("table_properties") or {}
            for key in sorted(user):
                props.append((key, user[key]))
            if props:
                sql += " TBLPROPERTIES (" + ", ".join(
                    self.string_literal(k) + " = " + self.string_literal(v)
                    for k, v in props) + ")"
            return sql

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            statements = super().create_table(
                n, modes, foreign_keys=foreign_keys, indexes=indexes)
            skip = list(self.comment_table(n))
            for c in _get(n, "columns") or []:
                skip.extend(self.comment_column(n, c))
            return [s for s in statements if s not in skip]

        def comment_column(self, n, c):
            description = _get(c, "description")
            if not description:
                return []
            return [
                "ALTER TABLE " + self.relation(n) + " ALTER COLUMN "
                + self.quote_identifier(_get(c, "name")) + " COMMENT "
                + self.string_literal(description)
            ]

        def _privilege(self, g):
            privilege = _get(g, "privilege")
            return _PRIVILEGES.get(privilege.lower(), privilege.upper())

        def grant(self, n, g):
            privilege = self._privilege(g)
            rel = self.relation(n)
            return [
                "GRANT " + privilege + " ON TABLE " + rel + " TO `" + p + "`"
                for p in _get(g, "to") or []
            ]

        def revoke(self, n, g):
            privilege = self._privilege(g)
            rel = self.relation(n)
            return [
                "REVOKE " + privilege + " ON TABLE " + rel + " FROM `" + p + "`"
                for p in _get(g, "to") or []
            ]

        # -- physical options ---------------------------------------------

        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                if key not in _EXPECTED:
                    messages.append("unknown physical option " + key)
                elif not _valid(key, value):
                    messages.append(key + " must be " + _EXPECTED[key])
            if "partitioned_by" in options and "cluster_by" in options:
                messages.append("partitioned_by and cluster_by cannot be combined")
            return messages

        # -- introspection -------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            if database is None:
                raise ValueError("databricks introspection requires a database (catalog)")
            info = self.quote_identifier(database) + ".information_schema"
            in_list = "(" + ", ".join(
                self.string_literal(s.lower()) for s in schemas) + ")"
            return {
                "tables": (
                    "SELECT table_schema, table_name, comment FROM "
                    + info + ".tables WHERE lower(table_schema) IN " + in_list
                ),
                "columns": (
                    "SELECT table_schema, table_name, column_name, ordinal_position, "
                    "full_data_type AS data_type, is_nullable, column_default, "
                    "comment, is_identity FROM " + info
                    + ".columns WHERE lower(table_schema) IN " + in_list
                ),
                "key_constraints": (
                    "SELECT tc.table_schema, tc.table_name, tc.constraint_name, "
                    "tc.constraint_type, kcu.column_name, kcu.ordinal_position FROM "
                    + info + ".table_constraints tc JOIN " + info
                    + ".key_column_usage kcu ON kcu.constraint_catalog = tc.constraint_catalog"
                    " AND kcu.constraint_schema = tc.constraint_schema"
                    " AND kcu.constraint_name = tc.constraint_name"
                    " WHERE tc.constraint_type = 'PRIMARY KEY'"
                    " AND lower(tc.table_schema) IN " + in_list
                ),
                "foreign_keys": (
                    "SELECT kcu.table_schema, kcu.table_name, rc.constraint_name, "
                    "kcu.column_name, kcu.ordinal_position, ccu.table_schema AS ref_schema, "
                    "ccu.table_name AS ref_table, ccu.column_name AS ref_column, "
                    "rc.delete_rule AS on_delete, rc.update_rule AS on_update FROM "
                    + info + ".referential_constraints rc JOIN " + info
                    + ".key_column_usage kcu ON kcu.constraint_catalog = rc.constraint_catalog"
                    " AND kcu.constraint_schema = rc.constraint_schema"
                    " AND kcu.constraint_name = rc.constraint_name JOIN " + info
                    + ".constraint_column_usage ccu"
                    " ON ccu.constraint_catalog = rc.unique_constraint_catalog"
                    " AND ccu.constraint_schema = rc.unique_constraint_schema"
                    " AND ccu.constraint_name = rc.unique_constraint_name"
                    " WHERE lower(kcu.table_schema) IN " + in_list
                ),
                "checks": (
                    "SELECT tc.table_schema, tc.table_name, cc.constraint_name, "
                    "cc.check_clause FROM " + info + ".check_constraints cc JOIN "
                    + info + ".table_constraints tc"
                    " ON tc.constraint_catalog = cc.constraint_catalog"
                    " AND tc.constraint_schema = cc.constraint_schema"
                    " AND tc.constraint_name = cc.constraint_name"
                    " WHERE lower(tc.table_schema) IN " + in_list
                ),
                "indexes": (
                    "SELECT table_schema, table_name, CAST(NULL AS STRING) AS index_name, "
                    "CAST(NULL AS BOOLEAN) AS is_unique, CAST(NULL AS STRING) AS column_name, "
                    "CAST(NULL AS INT) AS ordinal_position FROM " + info
                    + ".tables WHERE 1 = 0"
                ),
            }

    _CLASSES[base] = DatabricksDialect
    globals()["DatabricksDialect"] = DatabricksDialect
    return DatabricksDialect


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("unknown databricks variant " + str(variant))
    cls = _dialect_class(_load_core(repo_root))
    return cls(quoting=quoting)


def __getattr__(name):
    if name == "DatabricksDialect":
        return _dialect_class(_load_core(None))
    raise AttributeError(name)
