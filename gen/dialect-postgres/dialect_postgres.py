"""PostgreSQL dialect for dmt: DDL, type mapping and pg_catalog introspection."""

import importlib.util
import os
import re
import sys


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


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


def _dep_dir(repo_root, slug):
    if repo_root:
        p = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(p):
            return p
    return os.path.join(_tool_root(), "gen", slug)


def _load_module(dep_dir, modname):
    path = os.path.join(dep_dir, modname + ".py")
    if not os.path.isfile(path):
        path = os.path.join(dep_dir, modname, "__init__.py")
    real = os.path.realpath(path)
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    is_pkg = path.endswith("__init__.py")
    spec = importlib.util.spec_from_file_location(
        modname,
        path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None,
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_core(repo_root):
    return _load_module(_dep_dir(repo_root, "dialect-core"), "dialect_core")


# ---------------------------------------------------------------------------
# Type and default normalization helpers
# ---------------------------------------------------------------------------

_SYNONYMS = [
    (re.compile(r"\bTIMESTAMP WITHOUT TIME ZONE\b"), "TIMESTAMP"),
    (re.compile(r"\bTIMESTAMP WITH TIME ZONE\b"), "TIMESTAMPTZ"),
    (re.compile(r"\bTIME WITHOUT TIME ZONE\b"), "TIME"),
    (re.compile(r"\bCHARACTER VARYING\b"), "VARCHAR"),
    (re.compile(r"\bCHARACTER\b"), "CHAR"),
    (re.compile(r"\bNUMERIC\b"), "DECIMAL"),
    (re.compile(r"\bINT4\b|\bINT\b"), "INTEGER"),
    (re.compile(r"\bINT8\b"), "BIGINT"),
    (re.compile(r"\bINT2\b"), "SMALLINT"),
    (re.compile(r"\bFLOAT8\b"), "DOUBLE PRECISION"),
    (re.compile(r"\bFLOAT4\b"), "REAL"),
    (re.compile(r"\bBOOL\b"), "BOOLEAN"),
]

_CAST = re.compile(r"::\s*([A-Za-z_][A-Za-z0-9_ .\"]*?)\s*(?:\([0-9, ]*\))?(?:\[\])*$")

_NUMERIC_TYPES = {"integer", "bigint", "smallint", "numeric", "double precision", "real"}

_QUOTED_NUMBER = re.compile(r"'(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)'")


def _strip_parens(text):
    if not (text.startswith("(") and text.endswith(")")):
        return text
    depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i < len(text) - 1:
                return text
    return text[1:-1].strip()


# ---------------------------------------------------------------------------
# Dialect
# ---------------------------------------------------------------------------

_REL_FILTER = "c.relkind IN ('r', 'p')"


class _PostgresMixin:
    _core = None

    def __init__(self, *, quoting=False):
        super().__init__(quoting=quoting)
        self.name = "postgres"
        self.variant = None
        self.capabilities = self._core.Capabilities(dialect="postgres")

    # -- types -------------------------------------------------------------

    def render_type(self, type_text):
        t = type_text.strip()
        low = t.lower()
        if low == "binary" or re.fullmatch(r"binary\(\d+\)", low):
            return "BYTEA"
        if low == "json":
            return "JSONB"
        if low == "timestamp_tz":
            return "TIMESTAMPTZ"
        if low.startswith("array<") and low.endswith(">"):
            return self.render_type(t[6:-1]) + "[]"
        return super().render_type(t)

    def normalize_physical(self, text):
        out = super().normalize_physical(text)
        for pattern, repl in _SYNONYMS:
            out = pattern.sub(repl, out)
        return out

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        if p.endswith("[]"):
            return "array<" + self.logical_type(p[:-2]) + ">"
        m = re.fullmatch(r"VARCHAR\((\d+)\)", p)
        if m:
            return "string(%s)" % m.group(1)
        if p in ("VARCHAR", "TEXT"):
            return "string"
        m = re.fullmatch(r"CHAR\((\d+)\)", p)
        if m:
            return "char(%s)" % m.group(1)
        m = re.fullmatch(r"DECIMAL\((\d+),(\d+)\)", p)
        if m:
            return "decimal(%s,%s)" % (m.group(1), m.group(2))
        simple = {
            "DOUBLE PRECISION": "float64",
            "REAL": "float32",
            "TIMESTAMPTZ": "timestamp_tz",
            "BYTEA": "binary",
            "JSONB": "json",
            "JSON": "json",
        }
        if p in simple:
            return simple[p]
        return super().logical_type(p)

    # -- defaults ----------------------------------------------------------

    def normalize_default(self, raw):
        if raw is None:
            return None
        text = str(raw).strip()
        cast_type = None
        while True:
            inner = _strip_parens(text)
            m = _CAST.search(inner)
            if m:
                cast_type = m.group(1).strip().lower()
                inner = inner[:m.start()].strip()
            if inner == text:
                break
            text = inner
        if cast_type in _NUMERIC_TYPES:
            m = _QUOTED_NUMBER.fullmatch(text)
            if m:
                text = m.group(1)
        low = text.lower()
        if low in ("now()", "current_timestamp"):
            return "current_timestamp"
        if low == "current_date":
            return "current_date"
        return text

    # -- DDL ---------------------------------------------------------------

    def alter_column_type(self, n, c, *, old=None):
        col = self.quote_identifier(_get(c, "name"))
        typ = self.render_type(_get(c, "type"))
        return [
            "ALTER TABLE %s ALTER COLUMN %s TYPE %s USING %s::%s"
            % (self.relation(n), col, typ, col, typ)
        ]

    def _pg_options(self, n):
        physical = _get(n, "physical") or {}
        return _get(physical, "postgres") or {}

    def validate_physical(self, options):
        messages = []
        for key, value in options.items():
            if key == "unlogged":
                if not isinstance(value, bool):
                    messages.append("unlogged must be a boolean")
            elif key == "fillfactor":
                if isinstance(value, bool) or not isinstance(value, int) or not 10 <= value <= 100:
                    messages.append("fillfactor must be an integer between 10 and 100")
            elif key == "tablespace":
                if not isinstance(value, str) or value == "":
                    messages.append("tablespace must be a name")
            else:
                messages.append("unknown physical option %s" % key)
        return messages

    def table_options(self, node):
        opts = self._pg_options(node)
        out = ""
        if "fillfactor" in opts:
            out += " WITH (fillfactor=%s)" % opts["fillfactor"]
        if "tablespace" in opts:
            out += " TABLESPACE " + self.quote_identifier(opts["tablespace"])
        return out

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        stmts = list(super().create_table(n, modes, foreign_keys=foreign_keys, indexes=indexes))
        if self._pg_options(n).get("unlogged"):
            stmts[0] = "CREATE UNLOGGED TABLE " + stmts[0][len("CREATE TABLE "):]
        return stmts

    # -- introspection -----------------------------------------------------

    def _schema_filter(self, col, schemas):
        lits = ", ".join(self.string_literal(s.lower()) for s in schemas)
        return "lower(%s) IN (%s)" % (col, lits)

    def introspection_queries(self, schemas, database=None):
        sf = self._schema_filter("n.nspname", schemas)
        tables = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "obj_description(c.oid, 'pg_class') AS \"comment\"",
            "FROM pg_catalog.pg_class c",
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace",
            "WHERE %s AND %s" % (_REL_FILTER, sf),
            "ORDER BY 1, 2",
        ])
        columns = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "a.attname AS column_name, a.attnum AS ordinal_position,",
            "format_type(a.atttypid, a.atttypmod) AS data_type,",
            "CASE WHEN a.attnotnull THEN 'NO' ELSE 'YES' END AS is_nullable,",
            "pg_get_expr(d.adbin, d.adrelid) AS column_default,",
            "col_description(c.oid, a.attnum) AS \"comment\",",
            "CASE WHEN a.attidentity IN ('a', 'd') THEN 'YES' ELSE 'NO' END AS is_identity",
            "FROM pg_catalog.pg_attribute a",
            "JOIN pg_catalog.pg_class c ON c.oid = a.attrelid",
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace",
            "LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum",
            "WHERE %s AND a.attnum > 0 AND NOT a.attisdropped AND %s" % (_REL_FILTER, sf),
            "ORDER BY 1, 2, 4",
        ])
        key_constraints = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "con.conname AS constraint_name,",
            "CASE con.contype WHEN 'p' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END AS constraint_type,",
            "a.attname AS column_name,",
            "array_position(con.conkey, a.attnum) AS ordinal_position",
            "FROM pg_catalog.pg_constraint con",
            "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid",
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace",
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = ANY(con.conkey)",
            "WHERE con.contype IN ('p', 'u') AND %s AND %s" % (_REL_FILTER, sf),
            "ORDER BY 1, 2, 3, 6",
        ])
        foreign_keys = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "con.conname AS constraint_name, a.attname AS column_name,",
            "array_position(con.conkey, a.attnum) AS ordinal_position,",
            "rn.nspname AS ref_schema, rc.relname AS ref_table, ra.attname AS ref_column,",
            "CASE con.confdeltype WHEN 'a' THEN 'NO ACTION' WHEN 'r' THEN 'RESTRICT'",
            "WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' WHEN 'd' THEN 'SET DEFAULT' END AS on_delete,",
            "CASE con.confupdtype WHEN 'a' THEN 'NO ACTION' WHEN 'r' THEN 'RESTRICT'",
            "WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' WHEN 'd' THEN 'SET DEFAULT' END AS on_update",
            "FROM pg_catalog.pg_constraint con",
            "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid",
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace",
            "JOIN pg_catalog.pg_class rc ON rc.oid = con.confrelid",
            "JOIN pg_catalog.pg_namespace rn ON rn.oid = rc.relnamespace",
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = ANY(con.conkey)",
            "JOIN pg_catalog.pg_attribute ra ON ra.attrelid = con.confrelid",
            "AND ra.attnum = con.confkey[array_position(con.conkey, a.attnum)]",
            "WHERE con.contype = 'f' AND %s AND %s" % (_REL_FILTER, sf),
            "ORDER BY 1, 2, 3, 5",
        ])
        checks = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "con.conname AS constraint_name,",
            "pg_get_expr(con.conbin, con.conrelid) AS check_clause",
            "FROM pg_catalog.pg_constraint con",
            "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid",
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace",
            "WHERE con.contype = 'c' AND %s AND %s" % (_REL_FILTER, sf),
            "ORDER BY 1, 2, 3",
        ])
        indexes = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "ic.relname AS index_name, i.indisunique AS is_unique,",
            "a.attname AS column_name,",
            "array_position(i.indkey::SMALLINT[], a.attnum) AS ordinal_position",
            "FROM pg_catalog.pg_index i",
            "JOIN pg_catalog.pg_class c ON c.oid = i.indrelid",
            "JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid",
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace",
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = i.indrelid",
            "AND a.attnum = ANY(i.indkey::SMALLINT[])",
            "WHERE %s AND %s" % (_REL_FILTER, sf),
            "AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint k",
            "WHERE k.conindid = i.indexrelid AND k.contype IN ('p', 'u'))",
            "ORDER BY 1, 2, 3, 6",
        ])
        return {
            "tables": tables,
            "columns": columns,
            "key_constraints": key_constraints,
            "foreign_keys": foreign_keys,
            "checks": checks,
            "indexes": indexes,
        }


_CLASSES = {}


def _make_class(core):
    base = core.BaseDialect
    cls = _CLASSES.get(base)
    if cls is None:
        cls = type("PostgresDialect", (_PostgresMixin, base), {"__module__": __name__, "_core": core})
        _CLASSES[base] = cls
    return cls


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("postgres has no variant %r" % (variant,))
    cls = _make_class(_load_core(repo_root))
    return cls(quoting=quoting)


def __getattr__(name):
    if name == "PostgresDialect":
        return _make_class(_load_core(None))
    raise AttributeError(name)
