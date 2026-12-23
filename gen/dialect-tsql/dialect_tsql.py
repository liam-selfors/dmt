"""T-SQL dialect: sqlserver, synapse and fabric variants of the tsql dialect."""

import importlib.util
import re
import sys
from pathlib import Path

VARIANTS = ("sqlserver", "synapse", "fabric")

_CORE_SLUG = "dialect-core"
_CORE_MODULE = "dialect_core"

_CLASSES = {}


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    here = Path(__file__).resolve().parent
    for d in [here, *here.parents]:
        if d.name == "gen":
            return d.parent
    return here.parent


def _load_core(repo_root):
    base = None
    if repo_root is not None:
        cand = Path(repo_root) / "gen" / _CORE_SLUG
        if cand.is_dir():
            base = cand
    if base is None:
        base = _tool_root() / "gen" / _CORE_SLUG
    pkg = base / _CORE_MODULE / "__init__.py"
    path = pkg if pkg.is_file() else base / (_CORE_MODULE + ".py")
    existing = sys.modules.get(_CORE_MODULE)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    if path == pkg:
        spec = importlib.util.spec_from_file_location(
            _CORE_MODULE, str(path), submodule_search_locations=[str(pkg.parent)]
        )
    else:
        spec = importlib.util.spec_from_file_location(_CORE_MODULE, str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_CORE_MODULE] = mod
    spec.loader.exec_module(mod)
    return mod


def _capabilities(core, variant):
    kinds = ("primary_key", "unique", "foreign_key", "check")
    if variant == "sqlserver":
        kw = dict(
            modes={k: ["native"] for k in kinds},
            defaults={k: "native" for k in kinds},
            inline={k: True for k in kinds},
            alter_add={k: True for k in kinds},
            fk_actions=True, transactional_ddl=True,
            indexes=True, identity=True, comments=True,
            alter_type=True, rename_column=True,
        )
    elif variant == "synapse":
        kw = dict(
            modes={"primary_key": ["informational"], "unique": ["informational"],
                   "foreign_key": [], "check": []},
            defaults={"primary_key": "informational", "unique": "informational",
                      "foreign_key": "test", "check": "test"},
            inline={"primary_key": True, "unique": True, "foreign_key": False, "check": False},
            alter_add={"primary_key": True, "unique": True, "foreign_key": False, "check": False},
            fk_actions=False, transactional_ddl=False,
            indexes=True, identity=True, comments=False,
            alter_type=True, rename_column=True,
        )
    else:
        kw = dict(
            modes={"primary_key": ["informational"], "unique": ["informational"],
                   "foreign_key": ["informational"], "check": []},
            defaults={"primary_key": "informational", "unique": "informational",
                      "foreign_key": "informational", "check": "test"},
            inline={k: False for k in kinds},
            alter_add={"primary_key": True, "unique": True, "foreign_key": True, "check": False},
            fk_actions=False, transactional_ddl=False,
            indexes=False, identity=False, comments=False,
            alter_type=False, rename_column=False,
        )
    return core.Capabilities(dialect="tsql", max_identifier_length=128, **kw)


_SIMPLE_TYPES = {
    "sqlserver": {
        "string": "NVARCHAR(MAX)", "integer": "INT", "float64": "FLOAT", "boolean": "BIT",
        "timestamp": "DATETIME2", "timestamp_tz": "DATETIMEOFFSET",
        "binary": "VARBINARY(MAX)", "json": "NVARCHAR(MAX)", "uuid": "UNIQUEIDENTIFIER",
        "geography": "GEOGRAPHY",
    },
    "synapse": {
        "string": "NVARCHAR(4000)", "integer": "INT", "float64": "FLOAT", "boolean": "BIT",
        "timestamp": "DATETIME2", "timestamp_tz": "DATETIMEOFFSET",
        "binary": "VARBINARY(8000)", "json": "NVARCHAR(4000)", "uuid": "UNIQUEIDENTIFIER",
        "geography": None,
    },
    "fabric": {
        "string": "VARCHAR(8000)", "integer": "INT", "float64": "FLOAT", "boolean": "BIT",
        "time": "TIME(6)", "timestamp": "DATETIME2(6)", "timestamp_tz": None,
        "binary": "VARBINARY(8000)", "json": "VARCHAR(8000)", "uuid": "UNIQUEIDENTIFIER",
        "geography": None,
    },
}

_ALIASES = [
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
]

_DEFAULT_MAP = {"TRUE": "1", "FALSE": "0", "CURRENT_DATE": "CAST(GETDATE() AS DATE)"}


def _is_index_option(v):
    if v in ("clustered_columnstore", "heap"):
        return True
    return isinstance(v, list) and len(v) > 0 and all(isinstance(x, str) for x in v)


_PHYSICAL = {
    "sqlserver": {
        "data_compression": (lambda v: v in ("none", "row", "page"), "one of none, row, page"),
    },
    "synapse": {
        "distribution": (lambda v: v in ("round_robin", "hash", "replicate"),
                         "one of round_robin, hash, replicate"),
        "distribution_column": (lambda v: isinstance(v, str), "a column name"),
        "index": (_is_index_option, "clustered_columnstore, heap or a list of columns"),
    },
    "fabric": {},
}


def _split_type(text):
    t = text.strip()
    m = re.match(r"[A-Za-z_0-9]+", t)
    name = m.group(0) if m else t
    rest = t[len(name):].strip()
    args = []
    if rest.startswith("(") and rest.endswith(")"):
        args = [a.strip() for a in rest[1:-1].split(",")]
    return name, args


def _encloses(s):
    if len(s) < 2 or s[0] != "(" or s[-1] != ")":
        return False
    depth = 0
    in_quote = False
    last = len(s) - 1
    for i, ch in enumerate(s):
        if in_quote:
            if ch == "'":
                in_quote = False
        elif ch == "'":
            in_quote = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i < last:
                return False
    return True


def _bracket(role):
    return "[" + role.replace("]", "]]") + "]"


def _build_class(core):
    Base = core.BaseDialect

    class TSQLDialect(Base):
        def __init__(self, variant=None, *, quoting=False):
            if variant is None:
                variant = "sqlserver"
            if variant not in VARIANTS:
                raise ValueError(
                    "unknown tsql variant %r: expected one of sqlserver, synapse, fabric" % (variant,)
                )
            super().__init__(quoting=quoting)
            self.name = "tsql"
            self.variant = variant
            self.capabilities = _capabilities(core, variant)
            self.quote_open = "["
            self.quote_close = "]"
            self._ctx_node = None

        # ---- types -------------------------------------------------------
        def render_type(self, type_text):
            name, args = _split_type(type_text)
            v = self.variant
            if name == "string" and args:
                n = int(args[0])
                if v == "fabric":
                    if n > 8000:
                        raise core.UnsupportedOperation(
                            "%s is not supported by tsql (%s)" % (type_text, v))
                    return "VARCHAR(%d)" % n
                if n > 4000:
                    if v == "synapse":
                        raise core.UnsupportedOperation(
                            "%s is not supported by tsql (%s)" % (type_text, v))
                    return "NVARCHAR(MAX)"
                return "NVARCHAR(%d)" % n
            if name == "char" and args:
                return ("CHAR" if v == "fabric" else "NCHAR") + "(%s)" % args[0]
            table = _SIMPLE_TYPES[v]
            if not args and name in table:
                physical = table[name]
                if physical is None:
                    raise core.UnsupportedOperation(
                        "%s is not supported by tsql (%s)" % (type_text, v))
                return physical
            return super().render_type(type_text)

        def logical_type(self, physical):
            norm = self.normalize_physical(physical)
            for pattern, repl in _ALIASES:
                m = re.fullmatch(pattern, norm)
                if m:
                    return m.expand(repl)
            return super().logical_type(physical)

        # ---- defaults ----------------------------------------------------
        def render_default(self, text):
            rendered = super().render_default(text)
            return _DEFAULT_MAP.get(rendered, rendered)

        def normalize_default(self, raw):
            if raw is None:
                return None
            s = raw.strip()
            while _encloses(s):
                s = s[1:-1].strip()
            if re.fullmatch(r"N'.*'", s, re.S):
                s = s[1:]
            if s.lower() == "getdate()":
                s = "current_timestamp"
            return super().normalize_default(s)

        def _default_text(self, c):
            d = _get(c, "default")
            if _get(c, "default_sql", False):
                return d
            return self.render_default(d)

        def _df_name(self, node, c):
            return self.quote_identifier("df_%s_%s" % (_get(node, "name"), _get(c, "name")))

        # ---- columns -----------------------------------------------------
        def identity_clause(self, column):
            return "IDENTITY(1,1)"

        def column_definition(self, c, node=None):
            if node is None:
                node = self._ctx_node
            parts = [self.quote_identifier(_get(c, "name")), self.render_type(_get(c, "type"))]
            if _get(c, "identity", False):
                parts.append(self.identity_clause(c))
            if _get(c, "default") is not None:
                d = self._default_text(c)
                if node is not None:
                    parts.append("CONSTRAINT %s DEFAULT %s" % (self._df_name(node, c), d))
                else:
                    parts.append("DEFAULT %s" % d)
            parts.append("NULL" if _get(c, "nullable", True) else "NOT NULL")
            return " ".join(parts)

        def constraint_body(self, kind, k, mode="native"):
            if mode == "informational" and kind in ("primary_key", "unique"):
                cols = ", ".join(self.quote_identifier(x) for x in _get(k, "columns") or [])
                word = "PRIMARY KEY" if kind == "primary_key" else "UNIQUE"
                return "%s NONCLUSTERED (%s)" % (word, cols)
            return super().constraint_body(kind, k, mode)

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            prev = self._ctx_node
            self._ctx_node = n
            try:
                return super().create_table(n, modes, foreign_keys=foreign_keys, indexes=indexes)
            finally:
                self._ctx_node = prev

        def create_schema(self, schema, database=None):
            stmt = self.string_literal("CREATE SCHEMA " + self.quote_identifier(schema))
            return ["IF SCHEMA_ID(%s) IS NULL EXEC(%s)" % (self.string_literal(schema), stmt)]

        def add_column(self, n, c):
            return ["ALTER TABLE %s ADD %s" % (self.relation(n), self.column_definition(c, n))]

        def _alter_column(self, n, c):
            return ["ALTER TABLE %s ALTER COLUMN %s %s %s" % (
                self.relation(n),
                self.quote_identifier(_get(c, "name")),
                self.render_type(_get(c, "type")),
                "NULL" if _get(c, "nullable", True) else "NOT NULL",
            )]

        def alter_column_type(self, n, c, *, old=None):
            return self._alter_column(n, c)

        def alter_column_nullable(self, n, c):
            return self._alter_column(n, c)

        def alter_column_default(self, n, c, *, old=None):
            rel = self.relation(n)
            df = self._df_name(n, c)
            stmts = []
            if old is None or _get(old, "default") is not None:
                stmts.append("ALTER TABLE %s DROP CONSTRAINT %s" % (rel, df))
            if _get(c, "default") is not None:
                stmts.append("ALTER TABLE %s ADD CONSTRAINT %s DEFAULT %s FOR %s" % (
                    rel, df, self._default_text(c), self.quote_identifier(_get(c, "name"))))
            return stmts

        def rename_column(self, n, old, new):
            target = "%s.%s.%s" % (_get(n, "schema"), _get(n, "name"), old)
            return ["EXEC sp_rename %s, %s, 'COLUMN'" % (
                self.string_literal(target), self.string_literal(new))]

        def rename_table(self, n, new_name):
            if self.variant == "synapse":
                return ["RENAME OBJECT %s TO %s" % (
                    self.relation(n), self.quote_identifier(new_name))]
            target = "%s.%s" % (_get(n, "schema"), _get(n, "name"))
            return ["EXEC sp_rename %s, %s" % (
                self.string_literal(target), self.string_literal(new_name))]

        def drop_index(self, n, name):
            return ["DROP INDEX %s ON %s" % (self.quote_identifier(name), self.relation(n))]

        # ---- comments ----------------------------------------------------
        def _ext_property(self, n, desc, column=None):
            lit = self.string_literal
            rel = lit(self.relation(n))
            if column is None:
                minor = "0"
            else:
                minor = "COLUMNPROPERTY(OBJECT_ID(%s), %s, 'ColumnId')" % (rel, lit(column))
            args = (
                "@name = N'MS_Description', @value = N%s, @level0type = N'SCHEMA', "
                "@level0name = N%s, @level1type = N'TABLE', @level1name = N%s"
                % (lit(desc), lit(_get(n, "schema")), lit(_get(n, "name")))
            )
            if column is not None:
                args += ", @level2type = N'COLUMN', @level2name = N%s" % lit(column)
            return [
                "IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = OBJECT_ID(%s) "
                "AND minor_id = %s AND name = N'MS_Description') "
                "BEGIN EXEC sp_updateextendedproperty %s END "
                "ELSE BEGIN EXEC sp_addextendedproperty %s END" % (rel, minor, args, args)
            ]

        def comment_table(self, n):
            desc = _get(n, "description")
            if not desc:
                return []
            return self._ext_property(n, desc)

        def comment_column(self, n, c):
            desc = _get(c, "description")
            if not desc:
                return []
            return self._ext_property(n, desc, _get(c, "name"))

        # ---- queries -----------------------------------------------------
        def limit_query(self, sql, n):
            return "SELECT TOP %s * FROM (%s) dmt_s" % (n, sql)

        def _grant(self, verb, prep, n, g):
            priv = _get(g, "privilege")
            p = "SELECT, INSERT, UPDATE, DELETE" if priv == "all" else priv.upper()
            rel = self.relation(n)
            return ["%s %s ON %s %s %s" % (verb, p, rel, prep, _bracket(r))
                    for r in _get(g, "to") or []]

        def grant(self, n, g):
            return self._grant("GRANT", "TO", n, g)

        def revoke(self, n, g):
            return self._grant("REVOKE", "FROM", n, g)

        # ---- physical options --------------------------------------------
        def _physical(self, n):
            phys = _get(n, "physical") or {}
            return phys.get(self.variant) or {}

        def table_options(self, n):
            opts = self._physical(n)
            if self.variant == "sqlserver":
                dc = opts.get("data_compression")
                if dc is None:
                    return ""
                return " WITH (DATA_COMPRESSION = %s)" % dc.upper()
            if self.variant == "synapse":
                dist = opts.get("distribution", "round_robin")
                if dist == "hash":
                    d = "HASH(%s)" % self.quote_identifier(opts["distribution_column"])
                else:
                    d = dist.upper()
                idx = opts.get("index", "clustered_columnstore")
                if isinstance(idx, list):
                    i = "CLUSTERED INDEX (%s)" % ", ".join(self.quote_identifier(x) for x in idx)
                elif idx == "heap":
                    i = "HEAP"
                else:
                    i = "CLUSTERED COLUMNSTORE INDEX"
                return " WITH (DISTRIBUTION = %s, %s)" % (d, i)
            return ""

        def validate_physical(self, options):
            allowed = _PHYSICAL[self.variant]
            msgs = []
            for k, v in options.items():
                if k not in allowed:
                    msgs.append("unknown physical option %s" % k)
                elif not allowed[k][0](v):
                    msgs.append("%s must be %s" % (k, allowed[k][1]))
            if ("distribution" in allowed and options.get("distribution") == "hash"
                    and "distribution_column" not in options):
                msgs.append("distribution_column is required for hash distribution")
            return msgs

        # ---- introspection -----------------------------------------------
        def introspection_queries(self, schemas, database=None):
            filt = "LOWER(s.name) IN (%s)" % ", ".join(
                self.string_literal(x.lower()) for x in schemas)
            tbl = ("JOIN sys.tables t ON t.object_id = %s "
                   "JOIN sys.schemas s ON s.schema_id = t.schema_id")
            data_type = (
                "CASE WHEN ty.name IN ('nvarchar', 'nchar') THEN UPPER(ty.name) + '(' + "
                "CASE WHEN c.max_length = -1 THEN 'MAX' ELSE CAST(c.max_length / 2 AS VARCHAR(10)) END + ')' "
                "WHEN ty.name IN ('varchar', 'char', 'varbinary', 'binary') THEN UPPER(ty.name) + '(' + "
                "CASE WHEN c.max_length = -1 THEN 'MAX' ELSE CAST(c.max_length AS VARCHAR(10)) END + ')' "
                "WHEN ty.name IN ('decimal', 'numeric') THEN UPPER(ty.name) + '(' + "
                "CAST(c.precision AS VARCHAR(10)) + ',' + CAST(c.scale AS VARCHAR(10)) + ')' "
                "ELSE UPPER(ty.name) END"
            )
            return {
                "tables": (
                    "SELECT s.name AS table_schema, t.name AS table_name, "
                    "CAST(ep.value AS NVARCHAR(MAX)) AS [comment] "
                    "FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id "
                    "LEFT JOIN sys.extended_properties ep ON ep.class = 1 AND ep.major_id = t.object_id "
                    "AND ep.minor_id = 0 AND ep.name = N'MS_Description' "
                    "WHERE " + filt
                ),
                "columns": (
                    "SELECT s.name AS table_schema, t.name AS table_name, c.name AS column_name, "
                    "c.column_id AS ordinal_position, " + data_type + " AS data_type, "
                    "CASE WHEN c.is_nullable = 1 THEN 'YES' ELSE 'NO' END AS is_nullable, "
                    "dc.definition AS column_default, "
                    "CAST(ep.value AS NVARCHAR(MAX)) AS [comment], "
                    "CASE WHEN c.is_identity = 1 THEN 'YES' ELSE 'NO' END AS is_identity "
                    "FROM sys.columns c " + tbl % "c.object_id" + " "
                    "JOIN sys.types ty ON ty.user_type_id = c.user_type_id "
                    "LEFT JOIN sys.default_constraints dc ON dc.parent_object_id = c.object_id "
                    "AND dc.parent_column_id = c.column_id "
                    "LEFT JOIN sys.extended_properties ep ON ep.class = 1 AND ep.major_id = c.object_id "
                    "AND ep.minor_id = c.column_id AND ep.name = N'MS_Description' "
                    "WHERE " + filt
                ),
                "key_constraints": (
                    "SELECT s.name AS table_schema, t.name AS table_name, kc.name AS constraint_name, "
                    "CASE WHEN kc.type = 'PK' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END AS constraint_type, "
                    "c.name AS column_name, ic.key_ordinal AS ordinal_position "
                    "FROM sys.key_constraints kc " + tbl % "kc.parent_object_id" + " "
                    "JOIN sys.index_columns ic ON ic.object_id = kc.parent_object_id "
                    "AND ic.index_id = kc.unique_index_id "
                    "JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id "
                    "WHERE " + filt
                ),
                "foreign_keys": (
                    "SELECT s.name AS table_schema, t.name AS table_name, fk.name AS constraint_name, "
                    "pc.name AS column_name, fkc.constraint_column_id AS ordinal_position, "
                    "rs.name AS ref_schema, rt.name AS ref_table, rc.name AS ref_column, "
                    "fk.delete_referential_action_desc AS on_delete, "
                    "fk.update_referential_action_desc AS on_update "
                    "FROM sys.foreign_keys fk " + tbl % "fk.parent_object_id" + " "
                    "JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id = fk.object_id "
                    "JOIN sys.columns pc ON pc.object_id = fkc.parent_object_id "
                    "AND pc.column_id = fkc.parent_column_id "
                    "JOIN sys.tables rt ON rt.object_id = fkc.referenced_object_id "
                    "JOIN sys.schemas rs ON rs.schema_id = rt.schema_id "
                    "JOIN sys.columns rc ON rc.object_id = fkc.referenced_object_id "
                    "AND rc.column_id = fkc.referenced_column_id "
                    "WHERE " + filt
                ),
                "checks": (
                    "SELECT s.name AS table_schema, t.name AS table_name, cc.name AS constraint_name, "
                    "cc.definition AS check_clause "
                    "FROM sys.check_constraints cc " + tbl % "cc.parent_object_id" + " "
                    "WHERE " + filt
                ),
                "indexes": (
                    "SELECT s.name AS table_schema, t.name AS table_name, i.name AS index_name, "
                    "i.is_unique AS is_unique, c.name AS column_name, ic.key_ordinal AS ordinal_position "
                    "FROM sys.indexes i " + tbl % "i.object_id" + " "
                    "JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id "
                    "JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id "
                    "WHERE i.is_primary_key = 0 AND i.is_unique_constraint = 0 AND i.type <> 0 "
                    "AND ic.is_included_column = 0 AND " + filt
                ),
            }

    TSQLDialect.__module__ = __name__
    TSQLDialect.__qualname__ = "TSQLDialect"
    return TSQLDialect


def _tsql_class(core):
    cls = _CLASSES.get(core)
    if cls is None:
        cls = _build_class(core)
        _CLASSES[core] = cls
    return cls


def dialect(variant=None, *, quoting=False, repo_root=None):
    cls = _tsql_class(_load_core(repo_root))
    return cls(variant, quoting=quoting)


def __getattr__(name):
    if name == "TSQLDialect":
        return _tsql_class(_load_core(None))
    raise AttributeError("module %r has no attribute %r" % (__name__, name))
