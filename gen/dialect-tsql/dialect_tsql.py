"""T-SQL dialect: SQL Server / Azure SQL, Azure Synapse dedicated pools, Fabric Warehouse."""

import copy
import importlib.util
import os
import re
import sys

VARIANTS = ("sqlserver", "synapse", "fabric")


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen" and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    return os.path.dirname(path)


def _load(name, slug, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# Capabilities
# ---------------------------------------------------------------------------

_KINDS = ("primary_key", "unique", "foreign_key", "check")


def _per_kind(values):
    return dict(zip(_KINDS, values))


_CAPS = {
    "sqlserver": dict(
        modes=_per_kind([["native"], ["native"], ["native"], ["native"]]),
        defaults=_per_kind(["native", "native", "native", "native"]),
        inline=_per_kind([True, True, True, True]),
        alter_add=_per_kind([True, True, True, True]),
        fk_actions=True, transactional_ddl=True,
        indexes=True, identity=True, comments=True,
        alter_type=True, rename_column=True,
    ),
    "synapse": dict(
        modes=_per_kind([["informational"], ["informational"], [], []]),
        defaults=_per_kind(["informational", "informational", "test", "test"]),
        inline=_per_kind([True, True, False, False]),
        alter_add=_per_kind([True, True, False, False]),
        fk_actions=False, transactional_ddl=False,
        indexes=True, identity=True, comments=False,
        alter_type=True, rename_column=True,
    ),
    "fabric": dict(
        modes=_per_kind([["informational"], ["informational"], ["informational"], []]),
        defaults=_per_kind(["informational", "informational", "informational", "test"]),
        inline=_per_kind([False, False, False, False]),
        alter_add=_per_kind([True, True, True, False]),
        fk_actions=False, transactional_ddl=False,
        indexes=False, identity=False, comments=False,
        alter_type=False, rename_column=False,
    ),
}


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

def _const(text):
    return lambda args: text


def _join(args):
    return ",".join(args)


_COMMON_TYPES = {
    "smallint": _const("SMALLINT"),
    "integer": _const("INT"),
    "bigint": _const("BIGINT"),
    "decimal()": lambda a: "DECIMAL(%s)" % _join(a),
    "float32": _const("REAL"),
    "float64": _const("FLOAT"),
    "boolean": _const("BIT"),
    "date": _const("DATE"),
    "uuid": _const("UNIQUEIDENTIFIER"),
    "binary()": lambda a: "VARBINARY(%s)" % a[0],
}

_TYPES = {
    "sqlserver": dict(_COMMON_TYPES, **{
        "string": _const("NVARCHAR(MAX)"),
        "string()": lambda a: "NVARCHAR(MAX)" if int(a[0]) > 4000 else "NVARCHAR(%s)" % a[0],
        "char()": lambda a: "NCHAR(%s)" % a[0],
        "time": _const("TIME"),
        "timestamp": _const("DATETIME2"),
        "timestamp_tz": _const("DATETIMEOFFSET"),
        "binary": _const("VARBINARY(MAX)"),
        "json": _const("NVARCHAR(MAX)"),
        "geography": _const("GEOGRAPHY"),
    }),
    "synapse": dict(_COMMON_TYPES, **{
        "string": _const("NVARCHAR(4000)"),
        "string()": lambda a: None if int(a[0]) > 4000 else "NVARCHAR(%s)" % a[0],
        "char()": lambda a: "NCHAR(%s)" % a[0],
        "time": _const("TIME"),
        "timestamp": _const("DATETIME2"),
        "timestamp_tz": _const("DATETIMEOFFSET"),
        "binary": _const("VARBINARY(8000)"),
        "json": _const("NVARCHAR(4000)"),
        "geography": _const(None),
    }),
    "fabric": dict(_COMMON_TYPES, **{
        "string": _const("VARCHAR(8000)"),
        "string()": lambda a: None if int(a[0]) > 8000 else "VARCHAR(%s)" % a[0],
        "char()": lambda a: "CHAR(%s)" % a[0],
        "time": _const("TIME(6)"),
        "timestamp": _const("DATETIME2(6)"),
        "timestamp_tz": _const(None),
        "binary": _const("VARBINARY(8000)"),
        "json": _const("VARCHAR(8000)"),
        "geography": _const(None),
    }),
}

_LOGICAL = [(re.compile(p), t) for p, t in [
    (r"INT", "integer"),
    (r"FLOAT", "float64"),
    (r"BIT", "boolean"),
    (r"DATETIME2(\(\d+\))?", "timestamp"),
    (r"DATETIMEOFFSET(\(\d+\))?", "timestamp_tz"),
    (r"UNIQUEIDENTIFIER", "uuid"),
    (r"N?VARCHAR\(MAX\)", "string"),
    (r"N?VARCHAR\((\d+)\)", r"string(\1)"),
    (r"NCHAR\((\d+)\)", r"char(\1)"),
    (r"VARBINARY\(MAX\)", "binary"),
    (r"MONEY", "decimal(19,4)"),
    (r"DATETIME", "timestamp"),
    (r"TINYINT", "smallint"),
]]

_DEFAULTS = {
    "true": "1",
    "false": "0",
    "current_date": "CAST(GETDATE() AS DATE)",
}

_NONCLUSTERED = {
    "primary_key": "PRIMARY KEY NONCLUSTERED",
    "unique": "UNIQUE NONCLUSTERED",
}


# ---------------------------------------------------------------------------
# Physical options
# ---------------------------------------------------------------------------

_PHYSICAL = {
    "sqlserver": {
        "data_compression": ("one of none, row, page",
                             lambda v: v in ("none", "row", "page")),
    },
    "synapse": {
        "distribution": ("one of round_robin, hash, replicate",
                         lambda v: v in ("round_robin", "hash", "replicate")),
        "distribution_column": ("a column name", lambda v: True),
        "index": ("one of clustered_columnstore, heap or a list of columns",
                  lambda v: isinstance(v, list) or v in ("clustered_columnstore", "heap")),
    },
    "fabric": {},
}

_SYNAPSE_INDEX = {
    "clustered_columnstore": "CLUSTERED COLUMNSTORE INDEX",
    "heap": "HEAP",
}


def _sqlserver_options(dialect, opts):
    if "data_compression" not in opts:
        return ""
    return " WITH (DATA_COMPRESSION = %s)" % opts["data_compression"].upper()


def _synapse_options(dialect, opts):
    if not opts:
        return ""
    dist = opts.get("distribution", "round_robin")
    dist_sql = ("HASH(%s)" % dialect.quote_identifier(opts["distribution_column"])
                if dist == "hash" else dist.upper())
    index = opts.get("index", "clustered_columnstore")
    index_sql = ("CLUSTERED INDEX (%s)" % dialect._cols(index)
                 if isinstance(index, list) else _SYNAPSE_INDEX[index])
    return " WITH (DISTRIBUTION = %s, %s)" % (dist_sql, index_sql)


def _fabric_options(dialect, opts):
    return ""


_TABLE_OPTIONS = {
    "sqlserver": _sqlserver_options,
    "synapse": _synapse_options,
    "fabric": _fabric_options,
}


# ---------------------------------------------------------------------------
# Defaults normalization
# ---------------------------------------------------------------------------

def _wrapped(text):
    """True when text is '(' ... ')' with the first paren closing at the end."""
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth = 0
    for i, ch in enumerate(text):
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if depth == 0:
            return i == len(text) - 1
    return False


# ---------------------------------------------------------------------------
# Introspection
# ---------------------------------------------------------------------------

_TABLES_SQL = (
    "SELECT s.name AS [table_schema], t.name AS [table_name], "
    "CAST(ep.value AS NVARCHAR(MAX)) AS [comment] "
    "FROM sys.tables t "
    "JOIN sys.schemas s ON s.schema_id = t.schema_id "
    "LEFT JOIN sys.extended_properties ep ON ep.class = 1 AND ep.major_id = t.object_id "
    "AND ep.minor_id = 0 AND ep.name = 'MS_Description' "
    "WHERE LOWER(s.name) IN ({schemas})"
)

_COLUMNS_SQL = (
    "SELECT s.name AS [table_schema], t.name AS [table_name], c.name AS [column_name], "
    "c.column_id AS [ordinal_position], "
    "CASE WHEN ty.name IN ('nchar', 'nvarchar') THEN UPPER(ty.name) + '(' + "
    "CASE WHEN c.max_length = -1 THEN 'MAX' ELSE CAST(c.max_length / 2 AS VARCHAR(10)) END + ')' "
    "WHEN ty.name IN ('char', 'varchar', 'binary', 'varbinary') THEN UPPER(ty.name) + '(' + "
    "CASE WHEN c.max_length = -1 THEN 'MAX' ELSE CAST(c.max_length AS VARCHAR(10)) END + ')' "
    "WHEN ty.name IN ('decimal', 'numeric') THEN UPPER(ty.name) + '(' + "
    "CAST(c.precision AS VARCHAR(10)) + ',' + CAST(c.scale AS VARCHAR(10)) + ')' "
    "ELSE UPPER(ty.name) END AS [data_type], "
    "CASE WHEN c.is_nullable = 1 THEN 'YES' ELSE 'NO' END AS [is_nullable], "
    "dc.definition AS [column_default], "
    "CAST(ep.value AS NVARCHAR(MAX)) AS [comment], "
    "CASE WHEN c.is_identity = 1 THEN 'YES' ELSE 'NO' END AS [is_identity] "
    "FROM sys.columns c "
    "JOIN sys.tables t ON t.object_id = c.object_id "
    "JOIN sys.schemas s ON s.schema_id = t.schema_id "
    "JOIN sys.types ty ON ty.user_type_id = c.user_type_id "
    "LEFT JOIN sys.default_constraints dc ON dc.object_id = c.default_object_id "
    "LEFT JOIN sys.extended_properties ep ON ep.class = 1 AND ep.major_id = c.object_id "
    "AND ep.minor_id = c.column_id AND ep.name = 'MS_Description' "
    "WHERE LOWER(s.name) IN ({schemas})"
)

_KEYS_SQL = (
    "SELECT s.name AS [table_schema], t.name AS [table_name], kc.name AS [constraint_name], "
    "CASE WHEN kc.type = 'PK' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END AS [constraint_type], "
    "c.name AS [column_name], ic.key_ordinal AS [ordinal_position] "
    "FROM sys.key_constraints kc "
    "JOIN sys.tables t ON t.object_id = kc.parent_object_id "
    "JOIN sys.schemas s ON s.schema_id = t.schema_id "
    "JOIN sys.index_columns ic ON ic.object_id = kc.parent_object_id AND ic.index_id = kc.unique_index_id "
    "JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id "
    "WHERE LOWER(s.name) IN ({schemas})"
)

_FKS_SQL = (
    "SELECT s.name AS [table_schema], t.name AS [table_name], fk.name AS [constraint_name], "
    "pc.name AS [column_name], fkc.constraint_column_id AS [ordinal_position], "
    "rs.name AS [ref_schema], rt.name AS [ref_table], rc.name AS [ref_column], "
    "fk.delete_referential_action_desc AS [on_delete], "
    "fk.update_referential_action_desc AS [on_update] "
    "FROM sys.foreign_keys fk "
    "JOIN sys.tables t ON t.object_id = fk.parent_object_id "
    "JOIN sys.schemas s ON s.schema_id = t.schema_id "
    "JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id = fk.object_id "
    "JOIN sys.columns pc ON pc.object_id = fkc.parent_object_id AND pc.column_id = fkc.parent_column_id "
    "JOIN sys.tables rt ON rt.object_id = fkc.referenced_object_id "
    "JOIN sys.schemas rs ON rs.schema_id = rt.schema_id "
    "JOIN sys.columns rc ON rc.object_id = fkc.referenced_object_id AND rc.column_id = fkc.referenced_column_id "
    "WHERE LOWER(s.name) IN ({schemas})"
)

_CHECKS_SQL = (
    "SELECT s.name AS [table_schema], t.name AS [table_name], cc.name AS [constraint_name], "
    "cc.definition AS [check_clause] "
    "FROM sys.check_constraints cc "
    "JOIN sys.tables t ON t.object_id = cc.parent_object_id "
    "JOIN sys.schemas s ON s.schema_id = t.schema_id "
    "WHERE LOWER(s.name) IN ({schemas})"
)

_INDEXES_SQL = (
    "SELECT s.name AS [table_schema], t.name AS [table_name], i.name AS [index_name], "
    "i.is_unique AS [is_unique], c.name AS [column_name], ic.key_ordinal AS [ordinal_position] "
    "FROM sys.indexes i "
    "JOIN sys.tables t ON t.object_id = i.object_id "
    "JOIN sys.schemas s ON s.schema_id = t.schema_id "
    "JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id "
    "JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id "
    "WHERE i.is_primary_key = 0 AND i.is_unique_constraint = 0 AND i.type <> 0 "
    "AND ic.is_included_column = 0 AND LOWER(s.name) IN ({schemas})"
)

_QUERIES = {
    "tables": _TABLES_SQL,
    "columns": _COLUMNS_SQL,
    "key_constraints": _KEYS_SQL,
    "foreign_keys": _FKS_SQL,
    "checks": _CHECKS_SQL,
    "indexes": _INDEXES_SQL,
}


# ---------------------------------------------------------------------------
# Dialect class
# ---------------------------------------------------------------------------

_CLASSES = {}


def _class_for(core):
    cls = _CLASSES.get(core)
    if cls is None:
        cls = _CLASSES[core] = _build(core)
    return cls


def _build(core):
    unsupported = core.UnsupportedOperation

    class TSQLDialect(core.BaseDialect):
        """T-SQL dialect for the sqlserver, synapse and fabric variants."""

        _table = None

        def __init__(self, variant="sqlserver", *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "tsql"
            self.variant = variant
            self.quote_open = "["
            self.quote_close = "]"
            self.capabilities = core.Capabilities(
                dialect="tsql", max_identifier_length=128,
                **copy.deepcopy(_CAPS[variant]))

        # -- helpers -------------------------------------------------------

        def _cols(self, names):
            return ", ".join(self.quote_identifier(c) for c in names)

        def _df_name(self, table, column):
            return self.quote_identifier("df_%s_%s" % (table, column))

        # -- types ---------------------------------------------------------

        def render_type(self, type_text):
            head, _, rest = type_text.strip().partition("(")
            name = head.strip().lower()
            args = [a.strip() for a in rest.rstrip(") ").split(",")] if rest else None
            rule = _TYPES[self.variant].get(name if args is None else name + "()")
            if rule is None:
                return super().render_type(type_text)
            rendered = rule(args)
            if rendered is None:
                raise unsupported("type %s is not supported by tsql variant %s"
                                  % (type_text, self.variant))
            return rendered

        def logical_type(self, physical):
            text = self.normalize_physical(physical)
            for pattern, template in _LOGICAL:
                match = pattern.fullmatch(text)
                if match:
                    return match.expand(template)
            return super().logical_type(physical)

        # -- defaults ------------------------------------------------------

        def render_default(self, text):
            rendered = _DEFAULTS.get(text)
            if rendered is None:
                return super().render_default(text)
            return rendered

        def normalize_default(self, raw):
            if raw is None:
                return None
            text = raw.strip()
            while _wrapped(text):
                text = text[1:-1].strip()
            if re.fullmatch(r"[Nn]'.*'", text, re.S):
                text = text[1:]
            return {"getdate()": "current_timestamp"}.get(text.lower(), text)

        # -- columns and constraints ---------------------------------------

        def identity_clause(self, column):
            return "IDENTITY(1,1)"

        def column_definition(self, c):
            name = _g(c, "name")
            parts = [self.quote_identifier(name), self.render_type(_g(c, "type"))]
            if _g(c, "identity"):
                parts.append(self.identity_clause(c))
            default = _g(c, "default")
            if default is not None:
                parts.append("CONSTRAINT %s DEFAULT %s"
                             % (self._df_name(self._table, name), self.render_default(default)))
            parts.append("NULL" if _g(c, "nullable") else "NOT NULL")
            return " ".join(parts)

        def constraint_body(self, kind, k, mode="native"):
            keyword = _NONCLUSTERED.get(kind) if mode == "informational" else None
            if keyword is None:
                return super().constraint_body(kind, k, mode=mode)
            return "%s (%s)" % (keyword, self._cols(_g(k, "columns")))

        # -- DDL -----------------------------------------------------------

        def create_schema(self, schema, database=None):
            return ["IF SCHEMA_ID(%s) IS NULL EXEC(%s)" % (
                self.string_literal(schema),
                self.string_literal("CREATE SCHEMA " + self.quote_identifier(schema)))]

        def create_table(self, n, modes, **options):
            self._table = _g(n, "name")
            return super().create_table(n, modes, **options)

        def table_options(self, node):
            opts = _g(node, "physical").get(self.variant, {})
            return _TABLE_OPTIONS[self.variant](self, opts)

        def validate_physical(self, options):
            allowed = _PHYSICAL[self.variant]
            messages = []
            for key, value in options.items():
                if key not in allowed:
                    messages.append("unknown physical option %s" % key)
                    continue
                expected, accepts = allowed[key]
                if not accepts(value):
                    messages.append("%s must be %s" % (key, expected))
            if ("distribution" in allowed and options.get("distribution") == "hash"
                    and not options.get("distribution_column")):
                messages.append("distribution_column is required for hash distribution")
            return messages

        def add_column(self, n, c):
            self._table = _g(n, "name")
            return ["ALTER TABLE %s ADD %s" % (self.relation(n), self.column_definition(c))]

        def _alter_column(self, n, c):
            return ["ALTER TABLE %s ALTER COLUMN %s %s %s" % (
                self.relation(n), self.quote_identifier(_g(c, "name")),
                self.render_type(_g(c, "type")),
                "NULL" if _g(c, "nullable") else "NOT NULL")]

        def alter_column_type(self, n, c, *, old=None):
            return self._alter_column(n, c)

        def alter_column_nullable(self, n, c):
            return self._alter_column(n, c)

        def alter_column_default(self, n, c, *, old=None):
            rel = self.relation(n)
            name = _g(c, "name")
            constraint = self._df_name(_g(n, "name"), name)
            default = _g(c, "default")
            had_default = default is None if old is None else _g(old, "default") is not None
            statements = []
            if had_default:
                statements.append("ALTER TABLE %s DROP CONSTRAINT %s" % (rel, constraint))
            if default is not None:
                statements.append("ALTER TABLE %s ADD CONSTRAINT %s DEFAULT %s FOR %s" % (
                    rel, constraint, self.render_default(default), self.quote_identifier(name)))
            return statements

        def rename_column(self, n, old, new):
            target = "%s.%s.%s" % (_g(n, "schema"), _g(n, "name"), old)
            return ["EXEC sp_rename %s, %s, 'COLUMN'"
                    % (self.string_literal(target), self.string_literal(new))]

        def rename_table(self, n, new_name):
            if self.variant == "synapse":
                return ["RENAME OBJECT %s TO %s"
                        % (self.relation(n), self.quote_identifier(new_name))]
            target = "%s.%s" % (_g(n, "schema"), _g(n, "name"))
            return ["EXEC sp_rename %s, %s"
                    % (self.string_literal(target), self.string_literal(new_name))]

        def drop_index(self, n, name):
            return ["DROP INDEX %s ON %s" % (self.quote_identifier(name), self.relation(n))]

        # -- comments ------------------------------------------------------

        def _extended_property(self, n, description, column=None):
            if not description:
                return []
            rel = self.string_literal(self.relation(n))
            args = ("@name = N'MS_Description', @value = N%s, @level0type = N'SCHEMA', "
                    "@level0name = N%s, @level1type = N'TABLE', @level1name = N%s" % (
                        self.string_literal(description),
                        self.string_literal(_g(n, "schema")),
                        self.string_literal(_g(n, "name"))))
            minor = "0"
            if column is not None:
                minor = "COLUMNPROPERTY(OBJECT_ID(%s), %s, 'ColumnId')" % (
                    rel, self.string_literal(column))
                args += ", @level2type = N'COLUMN', @level2name = N%s" % self.string_literal(column)
            return ["IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = "
                    "OBJECT_ID(%s) AND minor_id = %s AND name = N'MS_Description') "
                    "BEGIN EXEC sp_updateextendedproperty %s END "
                    "ELSE BEGIN EXEC sp_addextendedproperty %s END" % (rel, minor, args, args)]

        def comment_table(self, n):
            return self._extended_property(n, _g(n, "description"))

        def comment_column(self, n, c):
            return self._extended_property(n, _g(c, "description"), _g(c, "name"))

        # -- queries -------------------------------------------------------

        def limit_query(self, sql, n):
            return "SELECT TOP %s * FROM (%s) dmt_s" % (n, sql)

        def introspection_queries(self, schemas, database=None):
            listed = ", ".join(self.string_literal(s.lower()) for s in schemas)
            return {name: sql.format(schemas=listed) for name, sql in _QUERIES.items()}

        # -- grants --------------------------------------------------------

        def _quote_role(self, role):
            return self.quote_open + role.replace(
                self.quote_close, self.quote_close * 2) + self.quote_close

        def _privilege(self, g):
            privilege = _g(g, "privilege")
            if privilege.lower() == "all":
                return "SELECT, INSERT, UPDATE, DELETE"
            return privilege.upper()

        def grant(self, n, g):
            return ["GRANT %s ON %s TO %s" % (self._privilege(g), self.relation(n),
                                              self._quote_role(role))
                    for role in _g(g, "to")]

        def revoke(self, n, g):
            return ["REVOKE %s ON %s FROM %s" % (self._privilege(g), self.relation(n),
                                                 self._quote_role(role))
                    for role in _g(g, "to")]

    TSQLDialect.__module__ = __name__
    return TSQLDialect


TSQLDialect = _class_for(_load("dialect_core", "dialect-core", None))


def dialect(variant=None, *, quoting=False, repo_root=None):
    """Return the TSQLDialect for `variant` (sqlserver when None)."""
    chosen = "sqlserver" if variant is None else variant
    if chosen not in VARIANTS:
        raise ValueError("unknown tsql variant %r; expected one of %s"
                         % (variant, ", ".join(VARIANTS)))
    core = _load("dialect_core", "dialect-core", repo_root)
    return _class_for(core)(chosen, quoting=quoting)
