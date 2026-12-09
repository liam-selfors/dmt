"""Databricks SQL dialect for dmt (Unity Catalog Delta tables)."""

import importlib.util
import os
import re
import sys


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(repo_root, slug, mod):
    d = os.path.join(repo_root, "gen", slug) if repo_root else None
    if not d or not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(d, mod + ".py")
    if not os.path.isfile(path):
        path = os.path.join(d, mod, "__init__.py")
    real = os.path.realpath(path)
    existing = sys.modules.get(mod)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    locations = [os.path.dirname(path)] if path.endswith("__init__.py") else None
    spec = importlib.util.spec_from_file_location(
        mod, path, submodule_search_locations=locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod] = module
    spec.loader.exec_module(module)
    return module


def _split_top(text):
    parts = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch in "<(":
            depth += 1
        elif ch in ">)":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


_RENDER = {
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

_UNSUPPORTED = ("time", "geography")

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

_PRIVILEGES = {
    "insert": "MODIFY",
    "update": "MODIFY",
    "delete": "MODIFY",
    "all": "ALL PRIVILEGES",
}


def _is_str_list(v):
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _is_str_map(v):
    return isinstance(v, dict) and all(
        isinstance(k, str) and isinstance(x, str) for k, x in v.items()
    )


_OPTIONS = {
    "partitioned_by": (_is_str_list, "a list of column names"),
    "cluster_by": (_is_str_list, "a list of column names"),
    "location": (lambda v: isinstance(v, str), "a string"),
    "table_properties": (_is_str_map, "a mapping of string to string"),
    "column_mapping": (lambda v: isinstance(v, bool), "a bool"),
}

_CLASSES = {}


def _dialect_class(core):
    base = core.BaseDialect
    if base in _CLASSES:
        return _CLASSES[base]

    class DatabricksDialect(base):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "databricks"
            self.variant = None
            self.quote_open = "`"
            self.quote_close = "`"
            self.capabilities = core.Capabilities(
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

        # ---- types -------------------------------------------------------

        def render_type(self, type_text):
            t = type_text.strip()
            low = t.lower()
            if low.startswith("array<") and low.endswith(">"):
                return "ARRAY<" + self.render_type(t[6:-1]) + ">"
            if low.startswith("struct<") and low.endswith(">"):
                fields = []
                for f in _split_top(t[7:-1]):
                    fname, _, ftype = f.partition(":")
                    fields.append(fname.strip() + ": " + self.render_type(ftype))
                return "STRUCT<" + ", ".join(fields) + ">"
            compact = low.replace(" ", "")
            head = compact.split("(", 1)[0]
            if head in _UNSUPPORTED:
                raise core.UnsupportedOperation(
                    "databricks does not support type " + t
                )
            if head == "decimal":
                return compact.upper()
            if head in _RENDER:
                return _RENDER[head]
            return super().render_type(type_text)

        def normalize_physical(self, text):
            s = super().normalize_physical(text)
            s = re.sub(r"\bINTEGER\b", "INT", s)
            s = re.sub(r"\bLONG\b", "BIGINT", s)
            s = re.sub(r"\bSHORT\b", "SMALLINT", s)
            s = re.sub(r"\bREAL\b", "FLOAT", s)
            s = re.sub(r"\b(?:VAR)?CHAR\(\d+\)", "STRING", s)
            s = re.sub(r"\b(?:DEC|NUMERIC)\b", "DECIMAL", s)
            return re.sub(r":\s+", ":", s)

        def logical_type(self, physical):
            p = self.normalize_physical(physical)
            if p.startswith("ARRAY<") and p.endswith(">"):
                return "array<" + self.logical_type(p[6:-1]) + ">"
            if p.startswith("STRUCT<") and p.endswith(">"):
                fields = []
                for f in _split_top(p[7:-1]):
                    fname, _, ftype = f.partition(":")
                    fields.append(fname.lower() + ":" + self.logical_type(ftype))
                return "struct<" + ",".join(fields) + ">"
            if p in _LOGICAL:
                return _LOGICAL[p]
            return super().logical_type(p)

        def string_literal(self, value):
            escaped = (
                value.replace("\\", "\\\\")
                .replace("'", "\\'")
                .replace("\n", "\\n")
                .replace("\r", "\\r")
            )
            return "'" + escaped + "'"

        # ---- renderers ---------------------------------------------------

        def column_definition(self, c):
            sql = super().column_definition(c)
            if c.description:
                sql += " COMMENT " + self.string_literal(c.description)
            return sql

        def table_options(self, node):
            opts = node.physical.get("databricks", {})
            sql = " USING DELTA"
            if "partitioned_by" in opts:
                sql += " PARTITIONED BY (" + self._cols(opts["partitioned_by"]) + ")"
            if "cluster_by" in opts:
                sql += " CLUSTER BY (" + self._cols(opts["cluster_by"]) + ")"
            if "location" in opts:
                sql += " LOCATION " + self.string_literal(opts["location"])
            if node.description:
                sql += " COMMENT " + self.string_literal(node.description)
            props = []
            if opts.get("column_mapping", True):
                props.append(("delta.columnMapping.mode", "name"))
                props.append(("delta.minReaderVersion", "2"))
                props.append(("delta.minWriterVersion", "5"))
            if any(c.default is not None for c in node.columns):
                props.append(("delta.feature.allowColumnDefaults", "supported"))
            user = opts.get("table_properties", {})
            for k in sorted(user):
                props.append((k, user[k]))
            if props:
                sql += " TBLPROPERTIES (" + ", ".join(
                    self.string_literal(k) + " = " + self.string_literal(v)
                    for k, v in props
                ) + ")"
            return sql

        def _cols(self, cols):
            return ", ".join(self.quote_identifier(c) for c in cols)

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            stmts = super().create_table(
                n, modes, foreign_keys=foreign_keys, indexes=indexes
            )
            comments = set(self.comment_table(n))
            for c in n.columns:
                comments.update(self.comment_column(n, c))
            return [s for s in stmts if s not in comments]

        def comment_column(self, n, c):
            if not c.description:
                return []
            return [
                "ALTER TABLE " + self.relation(n)
                + " ALTER COLUMN " + self.quote_identifier(c.name)
                + " COMMENT " + self.string_literal(c.description)
            ]

        def _privilege(self, g):
            return _PRIVILEGES.get(g.privilege, g.privilege.upper())

        def grant(self, n, g):
            priv = self._privilege(g)
            rel = self.relation(n)
            return [
                "GRANT " + priv + " ON TABLE " + rel + " TO `" + p + "`"
                for p in g.to
            ]

        def revoke(self, n, g):
            priv = self._privilege(g)
            rel = self.relation(n)
            return [
                "REVOKE " + priv + " ON TABLE " + rel + " FROM `" + p + "`"
                for p in g.to
            ]

        # ---- physical options -------------------------------------------

        def validate_physical(self, options):
            errors = []
            for k, v in options.items():
                if k not in _OPTIONS:
                    errors.append("unknown physical option " + k)
                    continue
                check, expected = _OPTIONS[k]
                if not check(v):
                    errors.append(k + " must be " + expected)
            if "partitioned_by" in options and "cluster_by" in options:
                errors.append("partitioned_by and cluster_by cannot be combined")
            return errors

        # ---- introspection ----------------------------------------------

        def introspection_queries(self, schemas, database=None):
            if database is None:
                raise ValueError("databricks introspection requires a database")
            info = self.quote_identifier(database) + ".information_schema"
            in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)

            def where(alias):
                return "lower(" + alias + "table_schema) IN (" + in_list + ")"

            return {
                "tables": (
                    "SELECT table_schema, table_name, comment"
                    " FROM " + info + ".tables"
                    " WHERE " + where("")
                ),
                "columns": (
                    "SELECT table_schema, table_name, column_name, ordinal_position,"
                    " full_data_type AS data_type, is_nullable, column_default,"
                    " comment, is_identity"
                    " FROM " + info + ".columns"
                    " WHERE " + where("")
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
                    " AND " + where("tc.")
                ),
                "foreign_keys": (
                    "SELECT kcu.table_schema, kcu.table_name, rc.constraint_name,"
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
                    " ON ccu.constraint_catalog = rc.constraint_catalog"
                    " AND ccu.constraint_schema = rc.constraint_schema"
                    " AND ccu.constraint_name = rc.constraint_name"
                    " AND ccu.column_name = pk.column_name"
                    " WHERE " + where("kcu.")
                ),
                "checks": (
                    "SELECT tc.table_schema, tc.table_name, cc.constraint_name,"
                    " cc.check_clause"
                    " FROM " + info + ".check_constraints cc"
                    " JOIN " + info + ".table_constraints tc"
                    " ON tc.constraint_catalog = cc.constraint_catalog"
                    " AND tc.constraint_schema = cc.constraint_schema"
                    " AND tc.constraint_name = cc.constraint_name"
                    " WHERE " + where("tc.")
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

    DatabricksDialect.__module__ = __name__
    DatabricksDialect.__qualname__ = "DatabricksDialect"
    _CLASSES[base] = DatabricksDialect
    return DatabricksDialect


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("databricks dialect has no variant " + repr(variant))
    core = _load(repo_root, "dialect-core", "dialect_core")
    return _dialect_class(core)(quoting=quoting)


def __getattr__(name):
    if name == "DatabricksDialect":
        return _dialect_class(_load(None, "dialect-core", "dialect_core"))
    raise AttributeError(name)
