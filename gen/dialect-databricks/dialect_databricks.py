"""Databricks dialect: Unity Catalog Delta tables."""

import importlib.util
import os
import re
import sys

__all__ = ["dialect", "DatabricksDialect"]


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _load(slug, modname, repo_root):
    d = os.path.join(repo_root, "gen", slug) if repo_root else None
    if d is None or not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    pkg = os.path.join(d, modname, "__init__.py")
    is_pkg = os.path.isfile(pkg)
    path = pkg if is_pkg else os.path.join(d, modname + ".py")
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        modname,
        path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None,
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _split_top(text):
    parts = []
    depth = 0
    cur = ""
    for ch in text:
        if ch in "<(":
            depth += 1
        elif ch in ">)":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return parts


_SIMPLE_TYPES = {
    "string": "STRING",
    "char": "STRING",
    "uuid": "STRING",
    "integer": "INT",
    "float32": "FLOAT",
    "float64": "DOUBLE",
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

_LIST_MSG = "a list of column names"


def _is_names(v):
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


_OPTION_CHECKS = {
    "partitioned_by": (_is_names, _LIST_MSG),
    "cluster_by": (_is_names, _LIST_MSG),
    "location": (lambda v: isinstance(v, str), "a string"),
    "table_properties": (
        lambda v: isinstance(v, dict)
        and all(isinstance(k, str) and isinstance(x, str) for k, x in v.items()),
        "a mapping of string to string",
    ),
    "column_mapping": (lambda v: isinstance(v, bool), "a bool"),
}

_CLASSES = {}


def _make_class(core):
    class DatabricksDialect(core.BaseDialect):
        quote_open = "`"
        quote_close = "`"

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
            head = re.match(r"[A-Za-z0-9_]*", t).group(0).lower()
            if head == "array":
                return "ARRAY<" + self.render_type(t[t.index("<") + 1:t.rindex(">")]) + ">"
            if head == "struct":
                fields = []
                for f in _split_top(t[t.index("<") + 1:t.rindex(">")]):
                    fname, _, ftype = f.partition(":")
                    fields.append(fname.strip() + ": " + self.render_type(ftype))
                return "STRUCT<" + ", ".join(fields) + ">"
            if head == "time":
                raise core.UnsupportedOperation("databricks does not support type time")
            if head in _SIMPLE_TYPES:
                return _SIMPLE_TYPES[head]
            return super().render_type(t)

        def normalize_physical(self, text):
            out = super().normalize_physical(text)
            for pattern, repl in _NORMALIZE:
                out = pattern.sub(repl, out)
            return out

        def logical_type(self, physical):
            p = self.normalize_physical(physical)
            head = p.split("<", 1)[0]
            if head == "ARRAY":
                return "array<" + self.logical_type(p[6:-1]) + ">"
            if head == "STRUCT":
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
            out = super().column_definition(c)
            description = _get(c, "description")
            if description:
                out += " COMMENT " + self.string_literal(description)
            return out

        def table_options(self, node):
            opts = _get(_get(node, "physical") or {}, "databricks") or {}
            out = " USING DELTA"
            if opts.get("partitioned_by"):
                cols = ", ".join(self.quote_identifier(x) for x in opts["partitioned_by"])
                out += " PARTITIONED BY (" + cols + ")"
            if opts.get("cluster_by"):
                cols = ", ".join(self.quote_identifier(x) for x in opts["cluster_by"])
                out += " CLUSTER BY (" + cols + ")"
            if opts.get("location"):
                out += " LOCATION " + self.string_literal(opts["location"])
            description = _get(node, "description")
            if description:
                out += " COMMENT " + self.string_literal(description)
            props = []
            if opts.get("column_mapping", True):
                props.append(("delta.columnMapping.mode", "name"))
                props.append(("delta.minReaderVersion", "2"))
                props.append(("delta.minWriterVersion", "5"))
            if any(_get(c, "default") is not None for c in _get(node, "columns") or []):
                props.append(("delta.feature.allowColumnDefaults", "supported"))
            user = opts.get("table_properties") or {}
            for k in sorted(user):
                props.append((k, user[k]))
            if props:
                out += " TBLPROPERTIES (" + ", ".join(
                    self.string_literal(k) + " = " + self.string_literal(v) for k, v in props
                ) + ")"
            return out

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            stmts = super().create_table(n, modes, foreign_keys=foreign_keys, indexes=indexes)
            skip = set(self.comment_table(n))
            for c in _get(n, "columns") or []:
                skip.update(self.comment_column(n, c))
            return [s for s in stmts if s not in skip]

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
            p = _get(g, "privilege")
            return _PRIVILEGES.get(p, p.upper())

        def grant(self, n, g):
            priv = self._privilege(g)
            rel = self.relation(n)
            return [
                "GRANT " + priv + " ON TABLE " + rel + " TO `" + p + "`"
                for p in _get(g, "to") or []
            ]

        def revoke(self, n, g):
            priv = self._privilege(g)
            rel = self.relation(n)
            return [
                "REVOKE " + priv + " ON TABLE " + rel + " FROM `" + p + "`"
                for p in _get(g, "to") or []
            ]

        # ---- physical options -------------------------------------------

        def validate_physical(self, options):
            messages = []
            for k, v in options.items():
                if k not in _OPTION_CHECKS:
                    messages.append("unknown physical option " + k)
                    continue
                check, expected = _OPTION_CHECKS[k]
                if not check(v):
                    messages.append(k + " must be " + expected)
            if "partitioned_by" in options and "cluster_by" in options:
                messages.append("partitioned_by and cluster_by cannot be combined")
            return messages

        # ---- introspection ----------------------------------------------

        def introspection_queries(self, schemas, database=None):
            if database is None:
                raise ValueError("databricks introspection requires a database (catalog)")
            info = self.quote_identifier(database) + ".information_schema"
            in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
            return {
                "tables": (
                    "SELECT t.table_schema, t.table_name, t.comment"
                    " FROM " + info + ".tables t"
                    " WHERE lower(t.table_schema) IN (" + in_list + ")"
                ),
                "columns": (
                    "SELECT c.table_schema, c.table_name, c.column_name, c.ordinal_position,"
                    " c.full_data_type AS data_type, c.is_nullable, c.column_default,"
                    " c.comment, c.is_identity"
                    " FROM " + info + ".columns c"
                    " WHERE lower(c.table_schema) IN (" + in_list + ")"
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
                    " JOIN " + info + ".constraint_column_usage ccu"
                    " ON ccu.constraint_catalog = rc.constraint_catalog"
                    " AND ccu.constraint_schema = rc.constraint_schema"
                    " AND ccu.constraint_name = rc.constraint_name"
                    " JOIN " + info + ".key_column_usage pk"
                    " ON pk.constraint_catalog = rc.unique_constraint_catalog"
                    " AND pk.constraint_schema = rc.unique_constraint_schema"
                    " AND pk.constraint_name = rc.unique_constraint_name"
                    " AND pk.column_name = ccu.column_name"
                    " AND pk.ordinal_position = kcu.position_in_unique_constraint"
                    " WHERE lower(kcu.table_schema) IN (" + in_list + ")"
                ),
                "checks": (
                    "SELECT tc.table_schema, tc.table_name, cc.constraint_name, cc.check_clause"
                    " FROM " + info + ".check_constraints cc"
                    " JOIN " + info + ".table_constraints tc"
                    " ON tc.constraint_catalog = cc.constraint_catalog"
                    " AND tc.constraint_schema = cc.constraint_schema"
                    " AND tc.constraint_name = cc.constraint_name"
                    " WHERE tc.constraint_type = 'CHECK'"
                    " AND lower(tc.table_schema) IN (" + in_list + ")"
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


def _dialect_class(core):
    cls = _CLASSES.get(core.BaseDialect)
    if cls is None:
        cls = _CLASSES[core.BaseDialect] = _make_class(core)
    return cls


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("databricks has no variant " + repr(variant))
    core = _load("dialect-core", "dialect_core", repo_root)
    return _dialect_class(core)(quoting=quoting)


def __getattr__(name):
    if name == "DatabricksDialect":
        return _dialect_class(_load("dialect-core", "dialect_core", None))
    raise AttributeError(name)
