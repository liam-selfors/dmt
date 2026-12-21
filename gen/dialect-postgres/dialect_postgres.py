"""PostgreSQL dialect for dmt.

Renders dmt models as PostgreSQL DDL with every constraint natively
enforced, maps logical types to PostgreSQL types and back, and reads a
schema's tables, columns, keys, foreign keys, checks, indexes and comments
from pg_catalog.
"""

import importlib.util
import os
import re
import sys

__all__ = ["dialect", "PostgresDialect"]


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(repo_root, slug, modname):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    existing = sys.modules.get(modname)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(modname, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _load_core(repo_root):
    return _load(repo_root, "dialect-core", "dialect_core")


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# --------------------------------------------------------------------------
# Type normalization tables
# --------------------------------------------------------------------------

_PHYSICAL_SYNONYMS = [
    (r"\bTIMESTAMP(\(\d+\))? WITHOUT TIME ZONE\b", r"TIMESTAMP\1"),
    (r"\bTIMESTAMP(\(\d+\))? WITH TIME ZONE\b", r"TIMESTAMPTZ\1"),
    (r"\bTIME(\(\d+\))? WITHOUT TIME ZONE\b", r"TIME\1"),
    (r"\bCHARACTER VARYING\b", "VARCHAR"),
    (r"\bCHARACTER\b", "CHAR"),
    (r"\bNUMERIC\b", "DECIMAL"),
    (r"\bINT4\b", "INTEGER"),
    (r"\bINT\b", "INTEGER"),
    (r"\bINT8\b", "BIGINT"),
    (r"\bINT2\b", "SMALLINT"),
    (r"\bFLOAT8\b", "DOUBLE PRECISION"),
    (r"\bFLOAT4\b", "REAL"),
    (r"\bBOOL\b", "BOOLEAN"),
]

_LOGICAL_TYPES = [
    (r"VARCHAR\((\d+)\)", r"string(\1)"),
    (r"VARCHAR|TEXT", "string"),
    (r"CHAR\((\d+)\)", r"char(\1)"),
    (r"DECIMAL\((\d+),(\d+)\)", r"decimal(\1,\2)"),
    (r"DOUBLE PRECISION", "float64"),
    (r"REAL", "float32"),
    (r"TIMESTAMPTZ", "timestamp_tz"),
    (r"BYTEA", "binary"),
    (r"JSONB|JSON", "json"),
]

_CAST_RE = re.compile(
    r"(.*)::([A-Za-z_][A-Za-z0-9_ ]*(?:\([0-9, ]*\))?(?:\[\])*)", re.DOTALL
)
_NUMERIC_CAST_RE = re.compile(
    r"(integer|bigint|smallint|numeric|double precision|real)\b.*", re.IGNORECASE
)
_QUOTED_NUMBER_RE = re.compile(r"'(-?\d+(?:\.\d+)?)'")


def _wrapped(text):
    """True when the outer parentheses of text enclose all of it."""
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i != len(text) - 1:
                return False
    return True


def _fk_action(column):
    return (
        "CASE " + column + " WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' "
        "WHEN 'd' THEN 'SET DEFAULT' WHEN 'r' THEN 'RESTRICT' "
        "ELSE 'NO ACTION' END"
    )


# --------------------------------------------------------------------------
# Dialect
# --------------------------------------------------------------------------

class _PostgresMixin:
    _core = None

    def __init__(self, *, quoting=False):
        super().__init__(quoting=quoting)
        self.name = "postgres"
        self.variant = None
        self.capabilities = self._core.Capabilities(dialect="postgres", not_valid=True)

    # -- types -------------------------------------------------------------

    def render_type(self, type_text):
        text = type_text.strip()
        if text.startswith("array<") and text.endswith(">"):
            return self.render_type(text[len("array<"):-1]) + "[]"
        if text == "binary" or text.startswith("binary("):
            return "BYTEA"
        if text == "json":
            return "JSONB"
        if text == "timestamp_tz":
            return "TIMESTAMPTZ"
        return super().render_type(text)

    def normalize_physical(self, text):
        out = super().normalize_physical(text)
        for pattern, repl in _PHYSICAL_SYNONYMS:
            out = re.sub(pattern, repl, out)
        return out

    def logical_type(self, physical):
        text = self.normalize_physical(physical)
        if text.endswith("[]"):
            return "array<" + self.logical_type(text[:-2]) + ">"
        for pattern, repl in _LOGICAL_TYPES:
            m = re.fullmatch(pattern, text)
            if m:
                return m.expand(repl)
        return super().logical_type(text)

    # -- defaults ----------------------------------------------------------

    def normalize_default(self, raw):
        if raw is None:
            return None
        text = str(raw).strip()
        cast = None
        while True:
            m = _CAST_RE.fullmatch(text)
            if m:
                text = m.group(1).strip()
                cast = m.group(2).strip()
                continue
            if _wrapped(text):
                text = text[1:-1].strip()
                continue
            break
        if cast is not None and _NUMERIC_CAST_RE.fullmatch(cast):
            m = _QUOTED_NUMBER_RE.fullmatch(text)
            if m:
                text = m.group(1)
        upper = text.upper()
        if upper in ("NOW()", "CURRENT_TIMESTAMP"):
            return "current_timestamp"
        if upper == "CURRENT_DATE":
            return "current_date"
        return text

    # -- physical options --------------------------------------------------

    def _pg_options(self, node):
        physical = _get(node, "physical") or {}
        return physical.get("postgres") or {}

    def validate_physical(self, options):
        messages = []
        for key, value in options.items():
            if key == "unlogged":
                if not isinstance(value, bool):
                    messages.append("unlogged must be a boolean")
            elif key == "fillfactor":
                if (isinstance(value, bool) or not isinstance(value, int)
                        or not 10 <= value <= 100):
                    messages.append("fillfactor must be an integer between 10 and 100")
            elif key == "tablespace":
                if not isinstance(value, str) or not value:
                    messages.append("tablespace must be a name")
            else:
                messages.append("unknown physical option %s" % key)
        return messages

    def table_options(self, node):
        options = self._pg_options(node)
        out = ""
        if "fillfactor" in options:
            out += " WITH (fillfactor=%d)" % options["fillfactor"]
        if "tablespace" in options:
            out += " TABLESPACE " + self.quote_identifier(options["tablespace"])
        return out

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        statements = list(super().create_table(
            n, modes, foreign_keys=foreign_keys, indexes=indexes))
        if self._pg_options(n).get("unlogged"):
            statements[0] = statements[0].replace(
                "CREATE TABLE ", "CREATE UNLOGGED TABLE ", 1)
        return statements

    # -- statements --------------------------------------------------------

    def alter_column_type(self, n, c, *, old=None):
        column = self.quote_identifier(_get(c, "name"))
        type_text = self.render_type(_get(c, "type"))
        return [
            "ALTER TABLE %s ALTER COLUMN %s TYPE %s USING %s::%s"
            % (self.relation(n), column, type_text, column, type_text)
        ]

    def validate_constraint(self, n, kind, name):
        return ["SET LOCAL statement_timeout = 0"] + list(
            super().validate_constraint(n, kind, name))

    # -- introspection -----------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        schema_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
        rel_from = (
            "JOIN pg_catalog.pg_class c ON c.oid = {rel} "
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace"
        )
        rel_where = (
            "c.relkind IN ('r', 'p') AND lower(n.nspname) IN (%s)" % schema_list
        )

        tables = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "obj_description(c.oid, 'pg_class') AS comment",
            "FROM pg_catalog.pg_class c",
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace",
            "WHERE", rel_where,
        ])

        columns = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "a.attname AS column_name, a.attnum AS ordinal_position,",
            "format_type(a.atttypid, a.atttypmod) AS data_type,",
            "CASE WHEN a.attnotnull THEN 'NO' ELSE 'YES' END AS is_nullable,",
            "pg_get_expr(d.adbin, d.adrelid) AS column_default,",
            "col_description(c.oid, a.attnum) AS comment,",
            "CASE WHEN a.attidentity IN ('a', 'd') THEN 'YES' ELSE 'NO' END AS is_identity",
            "FROM pg_catalog.pg_attribute a",
            rel_from.format(rel="a.attrelid"),
            "LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum",
            "WHERE a.attnum > 0 AND NOT a.attisdropped AND", rel_where,
        ])

        key_constraints = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "con.conname AS constraint_name,",
            "CASE WHEN con.contype = 'p' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END AS constraint_type,",
            "a.attname AS column_name,",
            "array_position(con.conkey, a.attnum) AS ordinal_position",
            "FROM pg_catalog.pg_constraint con",
            rel_from.format(rel="con.conrelid"),
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = con.conrelid",
            "AND a.attnum = ANY (con.conkey)",
            "WHERE con.contype IN ('p', 'u') AND", rel_where,
        ])

        fk_foreign_keys = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "con.conname AS constraint_name, a.attname AS column_name,",
            "array_position(con.conkey, a.attnum) AS ordinal_position,",
            "rn.nspname AS ref_schema, rc.relname AS ref_table,",
            "ra.attname AS ref_column,",
            _fk_action("con.confdeltype"), "AS on_delete,",
            _fk_action("con.confupdtype"), "AS on_update,",
            "con.convalidated AS is_validated",
            "FROM pg_catalog.pg_constraint con",
            rel_from.format(rel="con.conrelid"),
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = con.conrelid",
            "AND a.attnum = ANY (con.conkey)",
            "JOIN pg_catalog.pg_class rc ON rc.oid = con.confrelid",
            "JOIN pg_catalog.pg_namespace rn ON rn.oid = rc.relnamespace",
            "JOIN pg_catalog.pg_attribute ra ON ra.attrelid = con.confrelid",
            "AND ra.attnum = con.confkey[array_position(con.conkey, a.attnum)]",
            "WHERE con.contype = 'f' AND", rel_where,
        ])

        checks = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "con.conname AS constraint_name,",
            "pg_get_expr(con.conbin, con.conrelid) AS check_clause,",
            "con.convalidated AS is_validated",
            "FROM pg_catalog.pg_constraint con",
            rel_from.format(rel="con.conrelid"),
            "WHERE con.contype = 'c' AND", rel_where,
        ])

        indexes = " ".join([
            "SELECT n.nspname AS table_schema, c.relname AS table_name,",
            "ic.relname AS index_name, i.indisunique AS is_unique,",
            "a.attname AS column_name,",
            "array_position(CAST(i.indkey AS SMALLINT[]), a.attnum) AS ordinal_position",
            "FROM pg_catalog.pg_index i",
            rel_from.format(rel="i.indrelid"),
            "JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid",
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = i.indrelid",
            "AND a.attnum = ANY (i.indkey)",
            "WHERE", rel_where,
            "AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint k",
            "WHERE k.conindid = i.indexrelid AND k.contype IN ('p', 'u'))",
        ])

        return {
            "tables": tables,
            "columns": columns,
            "key_constraints": key_constraints,
            "foreign_keys": fk_foreign_keys,
            "checks": checks,
            "indexes": indexes,
        }


_CLASSES = {}


def _dialect_class(core):
    cls = _CLASSES.get(id(core))
    if cls is None or cls._core is not core:
        cls = type("PostgresDialect", (_PostgresMixin, core.BaseDialect), {"_core": core})
        cls.__module__ = __name__
        _CLASSES[id(core)] = cls
    return cls


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("postgres dialect has no variant %r" % (variant,))
    core = _load_core(repo_root)
    return _dialect_class(core)(quoting=quoting)


def __getattr__(name):
    if name == "PostgresDialect":
        return _dialect_class(_load_core(None))
    raise AttributeError(name)
