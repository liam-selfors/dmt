"""PostgreSQL dialect for dmt: natively enforced DDL, type mapping and
pg_catalog introspection."""

import importlib.util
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


def _load(slug, modname, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if not (base and os.path.isdir(base)):
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_dir = os.path.join(base, modname)
    pkg_init = os.path.join(pkg_dir, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, modname + ".py")
    real = os.path.realpath(path)
    existing = sys.modules.get(modname)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == real:
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=[pkg_dir] if is_pkg else None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


# ---------------------------------------------------------------------------
# Type mapping tables
# ---------------------------------------------------------------------------

_ARRAY = re.compile(r"array<(.*)>", re.S)
_BINARY = re.compile(r"binary(\(\s*\d+\s*\))?")
_PG_TYPES = {"json": "JSONB", "timestamp_tz": "TIMESTAMPTZ"}

_SYNONYMS = [
    (re.compile(r"\bCHARACTER VARYING\b"), "VARCHAR"),
    (re.compile(r"\bCHARACTER\b"), "CHAR"),
    (re.compile(r"\bNUMERIC\b"), "DECIMAL"),
    (re.compile(r"\bINT4\b|\bINT\b"), "INTEGER"),
    (re.compile(r"\bINT8\b"), "BIGINT"),
    (re.compile(r"\bINT2\b"), "SMALLINT"),
    (re.compile(r"\bFLOAT8\b"), "DOUBLE PRECISION"),
    (re.compile(r"\bFLOAT4\b"), "REAL"),
    (re.compile(r"\bBOOL\b"), "BOOLEAN"),
    (re.compile(r"\bTIMESTAMP WITHOUT TIME ZONE\b"), "TIMESTAMP"),
    (re.compile(r"\bTIMESTAMP WITH TIME ZONE\b"), "TIMESTAMPTZ"),
    (re.compile(r"\bTIME WITHOUT TIME ZONE\b"), "TIME"),
]

_LOGICAL = [
    (re.compile(r"VARCHAR\((\d+)\)"), "string({0})"),
    (re.compile(r"VARCHAR|TEXT"), "string"),
    (re.compile(r"CHAR\((\d+)\)"), "char({0})"),
    (re.compile(r"DECIMAL\((\d+),(\d+)\)"), "decimal({0},{1})"),
    (re.compile(r"DOUBLE PRECISION"), "float64"),
    (re.compile(r"REAL"), "float32"),
    (re.compile(r"TIMESTAMPTZ"), "timestamp_tz"),
    (re.compile(r"BYTEA"), "binary"),
    (re.compile(r"JSONB|JSON"), "json"),
]

# ---------------------------------------------------------------------------
# Physical options
# ---------------------------------------------------------------------------

_PHYSICAL = {
    "unlogged": (lambda v: isinstance(v, bool), "unlogged must be a boolean"),
    "fillfactor": (
        lambda v: isinstance(v, int) and not isinstance(v, bool) and 10 <= v <= 100,
        "fillfactor must be an integer between 10 and 100",
    ),
    "tablespace": (lambda v: isinstance(v, str) and v != "", "tablespace must be a name"),
}

# ---------------------------------------------------------------------------
# Default normalization
# ---------------------------------------------------------------------------

_CAST = re.compile(
    r"^(.*\S)\s*::\s*([A-Za-z_][A-Za-z0-9_ ]*(?:\([^()]*\))?(?:\[\])*)\s*$", re.S)
_NUMERIC_CAST = re.compile(
    r"(smallint|integer|bigint|numeric|decimal|real|double precision)\b", re.I)
_QUOTED_NUMBER = re.compile(r"'(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)'")
_DEFAULT_KEYWORDS = {
    "now()": "current_timestamp",
    "current_timestamp": "current_timestamp",
    "current_date": "current_date",
}


def _enclosed(text):
    """True when the outermost parentheses enclose the whole text."""
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth = 0
    quoted = False
    for i, ch in enumerate(text):
        if ch == "'":
            quoted = not quoted
        elif not quoted and ch == "(":
            depth += 1
        elif not quoted and ch == ")":
            depth -= 1
            if depth == 0:
                return i == len(text) - 1
    return False


# ---------------------------------------------------------------------------
# Introspection SQL
# ---------------------------------------------------------------------------

_REL = "c.relkind IN ('r', 'p')"


def _fk_action(col):
    return (f"CASE con.{col} WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' "
            f"WHEN 'd' THEN 'SET DEFAULT' WHEN 'r' THEN 'RESTRICT' ELSE 'NO ACTION' END")


# ---------------------------------------------------------------------------
# Dialect
# ---------------------------------------------------------------------------

class _PostgresMixin:
    _core = None

    def __init__(self, *, quoting=False):
        super().__init__(quoting=quoting)
        self.name = "postgres"
        self.variant = None
        self.capabilities = self._core.Capabilities(dialect="postgres", not_valid=True)

    # -- types -------------------------------------------------------------

    def render_type(self, type_text):
        t = type_text.strip()
        m = _ARRAY.fullmatch(t)
        if m:
            return self.render_type(m.group(1).strip()) + "[]"
        if _BINARY.fullmatch(t):
            return "BYTEA"
        return _PG_TYPES.get(t) or super().render_type(t)

    def normalize_physical(self, text):
        s = super().normalize_physical(text)
        for pattern, repl in _SYNONYMS:
            s = pattern.sub(repl, s)
        return s

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        if p.endswith("[]"):
            return f"array<{self.logical_type(p[:-2])}>"
        for pattern, logical in _LOGICAL:
            m = pattern.fullmatch(p)
            if m:
                return logical.format(*m.groups())
        return super().logical_type(p)

    # -- defaults ----------------------------------------------------------

    def normalize_default(self, raw):
        if raw is None:
            return None
        text = str(raw).strip()
        numeric = False
        while True:
            m = _CAST.match(text)
            if m:
                text = m.group(1).strip()
                numeric = numeric or bool(_NUMERIC_CAST.match(m.group(2).strip()))
                continue
            if _enclosed(text):
                text = text[1:-1].strip()
                continue
            break
        q = _QUOTED_NUMBER.fullmatch(text)
        if numeric and q:
            text = q.group(1)
        text = super().normalize_default(text)
        return _DEFAULT_KEYWORDS.get(text.lower(), text)

    # -- physical options --------------------------------------------------

    def _pg_options(self, n):
        return _get(n, "physical").get("postgres", {})

    def validate_physical(self, options):
        messages = []
        for key, value in options.items():
            rule = _PHYSICAL.get(key)
            if rule is None:
                messages.append(f"unknown physical option {key}")
            elif not rule[0](value):
                messages.append(rule[1])
        return messages

    def table_options(self, node):
        opts = self._pg_options(node)
        out = ""
        if "fillfactor" in opts:
            out += f" WITH (fillfactor={opts['fillfactor']})"
        if "tablespace" in opts:
            out += f" TABLESPACE {self.quote_identifier(opts['tablespace'])}"
        return out

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        stmts = list(super().create_table(n, modes, foreign_keys=foreign_keys, indexes=indexes))
        if self._pg_options(n).get("unlogged"):
            stmts[0] = "CREATE UNLOGGED TABLE " + stmts[0][len("CREATE TABLE "):]
        return stmts

    # -- renderers ---------------------------------------------------------

    def alter_column_type(self, n, c, *, old=None):
        col = self.quote_identifier(_get(c, "name"))
        typ = self.render_type(_get(c, "type"))
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN {col} TYPE {typ} USING {col}::{typ}"]

    def validate_constraint(self, n, kind, name):
        return ["SET LOCAL statement_timeout = 0"] + list(super().validate_constraint(n, kind, name))

    # -- introspection -----------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        in_list = "(" + ", ".join(self.string_literal(s.lower()) for s in schemas) + ")"
        where_schema = f"lower(n.nspname) IN {in_list}"
        rel_join = ("JOIN pg_catalog.pg_class c ON c.oid = con.conrelid "
                    "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace")
        tables = (
            "SELECT n.nspname AS table_schema, c.relname AS table_name, "
            "obj_description(c.oid, 'pg_class') AS comment "
            "FROM pg_catalog.pg_class c "
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
            f"WHERE {_REL} AND {where_schema} "
            "ORDER BY table_schema, table_name"
        )
        columns = (
            "SELECT n.nspname AS table_schema, c.relname AS table_name, "
            "a.attname AS column_name, a.attnum AS ordinal_position, "
            "format_type(a.atttypid, a.atttypmod) AS data_type, "
            "NOT a.attnotnull AS is_nullable, "
            "pg_get_expr(d.adbin, d.adrelid) AS column_default, "
            "col_description(c.oid, a.attnum) AS comment, "
            "a.attidentity IN ('a', 'd') AS is_identity "
            "FROM pg_catalog.pg_attribute a "
            "JOIN pg_catalog.pg_class c ON c.oid = a.attrelid "
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
            "LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
            f"WHERE {_REL} AND a.attnum > 0 AND NOT a.attisdropped AND {where_schema} "
            "ORDER BY table_schema, table_name, ordinal_position"
        )
        key_constraints = (
            "SELECT n.nspname AS table_schema, c.relname AS table_name, "
            "con.conname AS constraint_name, "
            "CASE con.contype WHEN 'p' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END AS constraint_type, "
            "a.attname AS column_name, "
            "array_position(con.conkey, a.attnum) AS ordinal_position "
            "FROM pg_catalog.pg_constraint con "
            f"{rel_join} "
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = ANY (con.conkey) "
            f"WHERE con.contype IN ('p', 'u') AND {_REL} AND {where_schema} "
            "ORDER BY table_schema, table_name, constraint_name, ordinal_position"
        )
        foreign_keys = (
            "SELECT n.nspname AS table_schema, c.relname AS table_name, "
            "con.conname AS constraint_name, a.attname AS column_name, "
            "array_position(con.conkey, a.attnum) AS ordinal_position, "
            "rn.nspname AS ref_schema, rc.relname AS ref_table, ra.attname AS ref_column, "
            f"{_fk_action('confdeltype')} AS on_delete, "
            f"{_fk_action('confupdtype')} AS on_update, "
            "con.convalidated AS is_validated "
            "FROM pg_catalog.pg_constraint con "
            f"{rel_join} "
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = ANY (con.conkey) "
            "JOIN pg_catalog.pg_class rc ON rc.oid = con.confrelid "
            "JOIN pg_catalog.pg_namespace rn ON rn.oid = rc.relnamespace "
            "JOIN pg_catalog.pg_attribute ra ON ra.attrelid = con.confrelid "
            "AND ra.attnum = con.confkey[array_position(con.conkey, a.attnum)] "
            f"WHERE con.contype = 'f' AND {_REL} AND {where_schema} "
            "ORDER BY table_schema, table_name, constraint_name, ordinal_position"
        )
        checks = (
            "SELECT n.nspname AS table_schema, c.relname AS table_name, "
            "con.conname AS constraint_name, "
            "pg_get_expr(con.conbin, con.conrelid) AS check_clause, "
            "con.convalidated AS is_validated "
            "FROM pg_catalog.pg_constraint con "
            f"{rel_join} "
            f"WHERE con.contype = 'c' AND {_REL} AND {where_schema} "
            "ORDER BY table_schema, table_name, constraint_name"
        )
        indexes = (
            "SELECT n.nspname AS table_schema, c.relname AS table_name, "
            "ic.relname AS index_name, i.indisunique AS is_unique, "
            "a.attname AS column_name, "
            "array_position(CAST(i.indkey AS SMALLINT[]), a.attnum) AS ordinal_position "
            "FROM pg_catalog.pg_index i "
            "JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid "
            "JOIN pg_catalog.pg_class c ON c.oid = i.indrelid "
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = i.indrelid "
            "AND a.attnum = ANY (CAST(i.indkey AS SMALLINT[])) "
            f"WHERE {_REL} AND {where_schema} "
            "AND array_position(CAST(i.indkey AS SMALLINT[]), a.attnum) <= i.indnkeyatts "
            "AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint con "
            "WHERE con.conindid = i.indexrelid AND con.contype IN ('p', 'u')) "
            "ORDER BY table_schema, table_name, index_name, ordinal_position"
        )
        return {
            "tables": tables,
            "columns": columns,
            "key_constraints": key_constraints,
            "foreign_keys": foreign_keys,
            "checks": checks,
            "indexes": indexes,
        }


_CLASSES = {}


def _postgres_class(core):
    base = core.BaseDialect
    cls = _CLASSES.get(base)
    if cls is None:
        cls = type("PostgresDialect", (_PostgresMixin, base),
                   {"_core": core, "__module__": __name__, "__qualname__": "PostgresDialect"})
        _CLASSES[base] = cls
    return cls


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError(f"the postgres dialect has no variant {variant!r}")
    core = _load("dialect-core", "dialect_core", repo_root)
    return _postgres_class(core)(quoting=quoting)


def __getattr__(name):
    if name == "PostgresDialect":
        return _postgres_class(_load("dialect-core", "dialect_core", None))
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
