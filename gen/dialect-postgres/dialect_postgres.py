"""PostgreSQL dialect for dmt."""

import importlib.util
import itertools
import os
import re
import sys


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _load(module_name, slug, repo_root):
    base = os.path.join(repo_root or "", "gen", slug)
    if not (repo_root and os.path.isdir(base)):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
        locations = [os.path.dirname(path)]
    existing = sys.modules.get(module_name)
    if existing is not None and os.path.realpath(
        getattr(existing, "__file__", None) or ""
    ) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_core(repo_root):
    return _load("dialect_core", "dialect-core", repo_root)


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key)


# ---------------------------------------------------------------------------
# Type text helpers
# ---------------------------------------------------------------------------

_SYNONYMS = {
    "TIMESTAMP WITHOUT TIME ZONE": "TIMESTAMP",
    "TIMESTAMP WITH TIME ZONE": "TIMESTAMPTZ",
    "TIME WITHOUT TIME ZONE": "TIME",
    "CHARACTER VARYING": "VARCHAR",
    "CHARACTER": "CHAR",
    "NUMERIC": "DECIMAL",
    "INT4": "INTEGER",
    "INT8": "BIGINT",
    "INT2": "SMALLINT",
    "INT": "INTEGER",
    "FLOAT8": "DOUBLE PRECISION",
    "FLOAT4": "REAL",
    "BOOL": "BOOLEAN",
}

_SYNONYM_RE = re.compile(
    r"\b(TIMESTAMP WITHOUT TIME ZONE|TIMESTAMP WITH TIME ZONE|"
    r"TIME WITHOUT TIME ZONE|CHARACTER VARYING|CHARACTER|NUMERIC|"
    r"INT4|INT8|INT2|INT|FLOAT8|FLOAT4|BOOL)\b"
)

_LOGICAL_EXACT = {
    "VARCHAR": "string",
    "TEXT": "string",
    "DOUBLE PRECISION": "float64",
    "REAL": "float32",
    "TIMESTAMPTZ": "timestamp_tz",
    "BYTEA": "binary",
    "JSONB": "json",
    "JSON": "json",
}

_LOGICAL_PATTERNS = [
    (re.compile(r"VARCHAR\((\d+)\)"), "string({0})"),
    (re.compile(r"CHAR\((\d+)\)"), "char({0})"),
    (re.compile(r"DECIMAL\((\d+),(\d+)\)"), "decimal({0},{1})"),
]

_BINARY_RE = re.compile(r"binary(\(\s*\d+\s*\))?")


# ---------------------------------------------------------------------------
# Default helpers
# ---------------------------------------------------------------------------

_IDENT = r'(?:[A-Za-z_][A-Za-z0-9_$]*|"(?:[^"]|"")+")'
_TYPE = (
    _IDENT
    + r"(?:\." + _IDENT + r")*"
    + r"(?:\s+[A-Za-z_][A-Za-z0-9_]*|\s*\([^()]*\))*"
    + r"(?:\s*\[\d*\])*"
)
_CAST_RE = re.compile(r"::\s*(" + _TYPE + r")\s*$")
_CAST_ARGS_RE = re.compile(r"\s*\([^()]*\)|\s*\[\d*\]")
_NUMERIC_TYPES = {
    "smallint", "integer", "bigint", "numeric", "real", "double precision",
}
_QUOTED_NUMBER_RE = re.compile(r"'-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?'")
_DEFAULT_KEYWORDS = {
    "now()": "current_timestamp",
    "CURRENT_TIMESTAMP": "current_timestamp",
    "CURRENT_DATE": "current_date",
}


def _encloses(text):
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth = 0
    quoted = False
    last = len(text) - 1
    for i, ch in enumerate(text):
        if ch == "'":
            quoted = not quoted
        elif not quoted and ch == "(":
            depth += 1
        elif not quoted and ch == ")":
            depth -= 1
            if depth == 0 and i < last:
                return False
    return True


def _cast_base(type_text):
    return " ".join(_CAST_ARGS_RE.sub("", type_text).lower().split())


# ---------------------------------------------------------------------------
# Introspection SQL
# ---------------------------------------------------------------------------

_TABLE_KINDS = "c.relkind IN ('r', 'p')"


def _sql(*parts):
    return " ".join(parts)


def _queries(schema_list):
    in_schemas = "lower(n.nspname) IN (" + schema_list + ")"
    rel_from = (
        "FROM pg_catalog.pg_class c "
        "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace"
    )
    con_from = (
        "FROM pg_catalog.pg_constraint con "
        "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid "
        "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace"
    )
    expr = "pg_catalog.pg_get_expr(d.adbin, d.adrelid)"
    serial = _sql(
        "a.atttypid IN (20, 21, 23)",
        "AND EXISTS (SELECT 1 FROM pg_catalog.pg_depend dep_own",
        "JOIN pg_catalog.pg_class s ON s.oid = dep_own.objid",
        "JOIN pg_catalog.pg_depend dep_use ON dep_use.refobjid = dep_own.objid",
        "WHERE dep_own.classid = 1259 AND dep_own.refclassid = 1259",
        "AND dep_own.refobjid = c.oid AND dep_own.refobjsubid = a.attnum",
        "AND dep_own.deptype = 'a' AND s.relkind = 'S'",
        "AND dep_use.classid = 2604 AND dep_use.objid = d.oid",
        "AND dep_use.refclassid = 1259)",
        "AND " + expr + " ~ '^nextval[(]''([^'']|'''')*''::regclass[)]$'",
    )
    action = (
        "CASE {0} WHEN 'a' THEN 'NO ACTION' WHEN 'r' THEN 'RESTRICT' "
        "WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' "
        "WHEN 'd' THEN 'SET DEFAULT' END"
    )
    return {
        "tables": _sql(
            'SELECT n.nspname AS "table_schema", c.relname AS "table_name",',
            "pg_catalog.obj_description(c.oid, 'pg_class') AS \"comment\"",
            rel_from,
            "WHERE", _TABLE_KINDS, "AND", in_schemas,
            "ORDER BY n.nspname, c.relname",
        ),
        "columns": _sql(
            'SELECT n.nspname AS "table_schema", c.relname AS "table_name",',
            'a.attname AS "column_name", a.attnum AS "ordinal_position",',
            'pg_catalog.format_type(a.atttypid, a.atttypmod) AS "data_type",',
            "CASE WHEN a.attnotnull THEN 'NO' ELSE 'YES' END AS \"is_nullable\",",
            "CASE WHEN a.attgenerated <> '' THEN NULL ELSE", expr,
            'END AS "column_default",',
            'pg_catalog.col_description(c.oid, a.attnum) AS "comment",',
            "CASE WHEN a.attidentity <> '' THEN 'YES' WHEN", serial,
            "THEN 'YES' ELSE 'NO' END AS \"is_identity\",",
            "(SELECT array_agg(e.enumlabel::text ORDER BY e.enumsortorder)",
            "FROM pg_catalog.pg_enum e WHERE e.enumtypid = a.atttypid)",
            'AS "enum_labels",',
            "CASE WHEN a.attgenerated <> '' THEN", expr,
            'END AS "generated"',
            rel_from,
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid",
            "AND a.attnum > 0 AND NOT a.attisdropped",
            "LEFT JOIN pg_catalog.pg_attrdef d",
            "ON d.adrelid = c.oid AND d.adnum = a.attnum",
            "WHERE", _TABLE_KINDS, "AND", in_schemas,
            "ORDER BY n.nspname, c.relname, a.attnum",
        ),
        "key_constraints": _sql(
            'SELECT n.nspname AS "table_schema", c.relname AS "table_name",',
            'con.conname AS "constraint_name",',
            "CASE con.contype WHEN 'p' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END",
            'AS "constraint_type",',
            'a.attname AS "column_name", k.i AS "ordinal_position"',
            con_from,
            "CROSS JOIN generate_series(1, cardinality(con.conkey)) AS k(i)",
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = con.conrelid",
            "AND a.attnum = con.conkey[k.i]",
            "WHERE con.contype IN ('p', 'u') AND", _TABLE_KINDS, "AND", in_schemas,
            "ORDER BY n.nspname, c.relname, con.conname, k.i",
        ),
        "foreign_keys": _sql(
            'SELECT n.nspname AS "table_schema", c.relname AS "table_name",',
            'con.conname AS "constraint_name", a.attname AS "column_name",',
            'k.i AS "ordinal_position", rn.nspname AS "ref_schema",',
            'rc.relname AS "ref_table", ra.attname AS "ref_column",',
            action.format("con.confdeltype"), 'AS "on_delete",',
            action.format("con.confupdtype"), 'AS "on_update",',
            'con.convalidated AS "is_validated"',
            con_from,
            "JOIN pg_catalog.pg_class rc ON rc.oid = con.confrelid",
            "JOIN pg_catalog.pg_namespace rn ON rn.oid = rc.relnamespace",
            "CROSS JOIN generate_series(1, cardinality(con.conkey)) AS k(i)",
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = con.conrelid",
            "AND a.attnum = con.conkey[k.i]",
            "JOIN pg_catalog.pg_attribute ra ON ra.attrelid = con.confrelid",
            "AND ra.attnum = con.confkey[k.i]",
            "WHERE con.contype = 'f' AND", _TABLE_KINDS, "AND", in_schemas,
            "ORDER BY n.nspname, c.relname, con.conname, k.i",
        ),
        "checks": _sql(
            'SELECT n.nspname AS "table_schema", c.relname AS "table_name",',
            'con.conname AS "constraint_name",',
            'pg_catalog.pg_get_expr(con.conbin, con.conrelid) AS "check_clause",',
            'con.convalidated AS "is_validated",',
            "(SELECT array_agg(ca.attname::text",
            "ORDER BY array_position(con.conkey, ca.attnum))",
            "FROM pg_catalog.pg_attribute ca WHERE ca.attrelid = con.conrelid",
            'AND ca.attnum = ANY (con.conkey)) AS "columns"',
            con_from,
            "WHERE con.contype = 'c' AND", _TABLE_KINDS, "AND", in_schemas,
            "ORDER BY n.nspname, c.relname, con.conname",
        ),
        "indexes": _sql(
            'SELECT n.nspname AS "table_schema", c.relname AS "table_name",',
            'ic.relname AS "index_name", x.indisunique AS "is_unique",',
            'a.attname AS "column_name", k.i AS "ordinal_position",',
            'am.amname AS "method",',
            "CASE WHEN oc.opcdefault AND (a.atttypid IS NULL",
            "OR oc.opcintype = a.atttypid",
            "OR oc.opcintype IN (2277, 3500, 3831, 4537)",
            "OR EXISTS (SELECT 1 FROM pg_catalog.pg_cast cs",
            "WHERE cs.castsource = a.atttypid AND cs.casttarget = oc.opcintype",
            "AND cs.castmethod = 'b')) THEN NULL",
            "WHEN pg_catalog.pg_opclass_is_visible(oc.oid) THEN oc.opcname",
            "ELSE ocn.nspname || '.' || oc.opcname END AS \"opclass\",",
            "CASE WHEN EXISTS (SELECT 1 FROM pg_catalog.pg_constraint xc",
            "WHERE xc.conindid = x.indexrelid AND xc.contype = 'x')",
            "THEN 'an exclusion constraint can''t be modelled yet'",
            "WHEN x.indexprs IS NOT NULL OR x.indpred IS NOT NULL",
            "THEN 'an expression or partial index can''t be modelled yet'",
            'END AS "unmodelled"',
            "FROM pg_catalog.pg_index x",
            "JOIN pg_catalog.pg_class c ON c.oid = x.indrelid",
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace",
            "JOIN pg_catalog.pg_class ic ON ic.oid = x.indexrelid",
            "JOIN pg_catalog.pg_am am ON am.oid = ic.relam",
            "CROSS JOIN generate_series(1, x.indnkeyatts) AS k(i)",
            "LEFT JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid",
            "AND a.attnum = x.indkey[k.i - 1]",
            "JOIN pg_catalog.pg_opclass oc ON oc.oid = x.indclass[k.i - 1]",
            "JOIN pg_catalog.pg_namespace ocn ON ocn.oid = oc.opcnamespace",
            "WHERE", _TABLE_KINDS, "AND", in_schemas,
            "AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint pc",
            "WHERE pc.conindid = x.indexrelid AND pc.contype IN ('p', 'u'))",
            "ORDER BY n.nspname, c.relname, ic.relname, k.i",
        ),
        "extensions": _sql(
            'SELECT e.extname AS "name", n.nspname AS "schema"',
            "FROM pg_catalog.pg_extension e",
            "JOIN pg_catalog.pg_namespace n ON n.oid = e.extnamespace",
            "ORDER BY n.nspname, e.extname",
        ),
        "opclasses": _sql(
            'SELECT oc.opcname AS "name", n.nspname AS "schema",',
            'am.amname AS "method",',
            'pg_catalog.pg_opclass_is_visible(oc.oid) AS "is_visible"',
            "FROM pg_catalog.pg_opclass oc",
            "JOIN pg_catalog.pg_namespace n ON n.oid = oc.opcnamespace",
            "JOIN pg_catalog.pg_am am ON am.oid = oc.opcmethod",
            "ORDER BY n.nspname, oc.opcname, am.amname",
        ),
        "schemas": _sql(
            'SELECT n.nspname AS "schema_name"',
            "FROM pg_catalog.pg_namespace n",
            "ORDER BY n.nspname",
        ),
        "views": _sql(
            'SELECT n.nspname AS "table_schema", c.relname AS "table_name",',
            "CASE c.relkind WHEN 'v' THEN 'view'",
            "WHEN 'm' THEN 'materialized view'",
            "ELSE 'foreign table' END AS \"kind\"",
            rel_from,
            "WHERE c.relkind IN ('v', 'm', 'f') AND", in_schemas,
            "ORDER BY n.nspname, c.relname",
        ),
    }


# ---------------------------------------------------------------------------
# Dialect class
# ---------------------------------------------------------------------------

_CLASSES = {}


def _pg_options(n):
    return (_get(n, "physical") or {}).get("postgres") or {}


def _make_class(core):
    class PostgresDialect(core.BaseDialect):
        _core = core

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "postgres"
            self.variant = None
            self.capabilities = core.Capabilities(dialect="postgres", not_valid=True)

        # -- identifiers ------------------------------------------------
        def fold_identifier(self, name):
            return name.lower()

        # -- types ------------------------------------------------------
        def render_type(self, type_text):
            t = type_text.strip()
            if t.startswith("array<") and t.endswith(">"):
                return self.render_type(t[len("array<"):-1]) + "[]"
            if t.split("<", 1)[0].split("(", 1)[0] in ("struct", "geography"):
                raise core.UnsupportedOperation(
                    "postgres does not support type " + t
                )
            if _BINARY_RE.fullmatch(t):
                return "BYTEA"
            if t == "json":
                return "JSONB"
            if t == "timestamp_tz":
                return "TIMESTAMPTZ"
            return super().render_type(t)

        def normalize_physical(self, text):
            normalized = super().normalize_physical(text)
            return _SYNONYM_RE.sub(lambda m: _SYNONYMS[m.group(1)], normalized)

        def logical_type(self, physical):
            p = self.normalize_physical(physical)
            if p.endswith("[]"):
                return "array<" + self.logical_type(p[:-2]) + ">"
            if p in _LOGICAL_EXACT:
                return _LOGICAL_EXACT[p]
            for pattern, template in _LOGICAL_PATTERNS:
                m = pattern.fullmatch(p)
                if m:
                    return template.format(*m.groups())
            return super().logical_type(p)

        # -- defaults ---------------------------------------------------
        def normalize_default(self, raw):
            if raw is None:
                return None
            text = raw.strip()
            numeric = False
            while True:
                inner = text
                if _encloses(inner):
                    inner = inner[1:-1].strip()
                m = _CAST_RE.search(inner)
                if m:
                    numeric = numeric or _cast_base(m.group(1)) in _NUMERIC_TYPES
                    inner = inner[:m.start()].strip()
                if inner == text:
                    break
                text = inner
            if numeric and _QUOTED_NUMBER_RE.fullmatch(text):
                text = text[1:-1]
            return _DEFAULT_KEYWORDS.get(text, text)

        # -- physical options -------------------------------------------
        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                if key not in ("unlogged", "fillfactor", "tablespace"):
                    messages.append("unknown physical option " + str(key))
                elif key == "unlogged" and not isinstance(value, bool):
                    messages.append("unlogged must be a boolean")
                elif key == "fillfactor" and (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or not 10 <= value <= 100
                ):
                    messages.append("fillfactor must be an integer between 10 and 100")
                elif key == "tablespace" and not (isinstance(value, str) and value):
                    messages.append("tablespace must be a name")
            return messages

        def table_options(self, node):
            options = _pg_options(node)
            out = ""
            if "fillfactor" in options:
                out += " WITH (fillfactor=" + str(options["fillfactor"]) + ")"
            if "tablespace" in options:
                out += " TABLESPACE " + self.quote_identifier(options["tablespace"])
            return out

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            statements = list(
                super().create_table(
                    n, modes, foreign_keys=foreign_keys, indexes=indexes
                )
            )
            if _pg_options(n).get("unlogged"):
                statements[0] = (
                    "CREATE UNLOGGED TABLE "
                    + statements[0][len("CREATE TABLE "):]
                )
            return statements

        # -- statements -------------------------------------------------
        def alter_column_type(self, n, c, *, old=None):
            column = self.quote_identifier(_get(c, "name"))
            physical = self.render_type(_get(c, "type"))
            return [
                "ALTER TABLE " + self.relation(n) + " ALTER COLUMN " + column
                + " TYPE " + physical + " USING " + column + "::" + physical
            ]

        def validate_constraint(self, n, kind, name):
            return ["SET LOCAL statement_timeout = 0"] + list(
                super().validate_constraint(n, kind, name)
            )

        def _qualified(self, text):
            schema, dot, name = text.rpartition(".")
            parts = ([schema] if dot else []) + [name]
            return ".".join(self.quote_identifier(p) for p in parts)

        def create_index(self, n, i):
            pg = _get(i, "postgres")
            if pg is None:
                return super().create_index(n, i)
            keys = []
            for column, opclass in itertools.zip_longest(
                _get(i, "columns"), _get(pg, "opclass") or []
            ):
                key = self.quote_identifier(column)
                if opclass is not None:
                    key += " " + self._qualified(opclass)
                keys.append(key)
            unique = "UNIQUE " if _get(i, "unique") else ""
            return [
                "CREATE " + unique + "INDEX " + self.quote_identifier(_get(i, "name"))
                + " ON " + self.relation(n)
                + " USING " + self.quote_identifier(_get(pg, "method"))
                + " (" + ", ".join(keys) + ")"
            ]

        def create_extension(self, name, schema=None):
            sql = "CREATE EXTENSION IF NOT EXISTS " + self.quote_identifier(name)
            if schema is not None:
                sql += " SCHEMA " + self.quote_identifier(schema)
            return [sql]

        # -- introspection ----------------------------------------------
        def introspection_queries(self, schemas, database=None):
            schema_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
            return _queries(schema_list)

    return PostgresDialect


def _class_for(core):
    key = id(core)
    if key not in _CLASSES:
        _CLASSES[key] = (core, _make_class(core))
    return _CLASSES[key][1]


def __getattr__(attr):
    if attr == "PostgresDialect":
        return _class_for(_load_core(None))
    raise AttributeError(attr)


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("the postgres dialect has no variant " + repr(variant))
    return _class_for(_load_core(repo_root))(quoting=quoting)
