"""PostgreSQL dialect for dmt (comp-dialect-postgres).

Renders dmt models as PostgreSQL DDL, maps logical types to PostgreSQL types
and back, and reads a schema's actual state from pg_catalog.
"""

import importlib.util
import os
import re
import sys

__all__ = ["dialect", "PostgresDialect"]

_CORE_MODULE = "dialect_core"
_CORE_SLUG = "dialect-core"


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            raise ImportError("no directory named gen above " + __file__)
        d = parent
    return os.path.dirname(d)


def _load_core(repo_root):
    base = None
    if repo_root is not None:
        base = os.path.join(repo_root, "gen", _CORE_SLUG)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", _CORE_SLUG)
    path = os.path.join(base, _CORE_MODULE + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, _CORE_MODULE, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(_CORE_MODULE)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None) or ""
        if os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        _CORE_MODULE, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_CORE_MODULE] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# Type text helpers
# ---------------------------------------------------------------------------

_SYNONYMS = [
    ("TIMESTAMP WITHOUT TIME ZONE", "TIMESTAMP"),
    ("TIMESTAMP WITH TIME ZONE", "TIMESTAMPTZ"),
    ("TIME WITHOUT TIME ZONE", "TIME"),
    ("CHARACTER VARYING", "VARCHAR"),
    ("CHARACTER", "CHAR"),
    ("NUMERIC", "DECIMAL"),
    ("INT4", "INTEGER"),
    ("INT8", "BIGINT"),
    ("INT2", "SMALLINT"),
    ("INT", "INTEGER"),
    ("FLOAT8", "DOUBLE PRECISION"),
    ("FLOAT4", "REAL"),
    ("BOOL", "BOOLEAN"),
]
_SYNONYM_MAP = dict(_SYNONYMS)
_SYNONYM_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k, _ in _SYNONYMS) + r")\b")

_LOGICAL = [
    (re.compile(r"VARCHAR\((\d+)\)"), r"string(\1)"),
    (re.compile(r"VARCHAR|TEXT"), "string"),
    (re.compile(r"CHAR\((\d+)\)"), r"char(\1)"),
    (re.compile(r"DECIMAL\((\d+),(\d+)\)"), r"decimal(\1,\2)"),
    (re.compile(r"DOUBLE PRECISION"), "float64"),
    (re.compile(r"REAL"), "float32"),
    (re.compile(r"TIMESTAMPTZ"), "timestamp_tz"),
    (re.compile(r"BYTEA"), "binary"),
    (re.compile(r"JSONB|JSON"), "json"),
]

_BINARY_RE = re.compile(r"binary(\(\s*\d+\s*\))?")


# ---------------------------------------------------------------------------
# Default normalization helpers
# ---------------------------------------------------------------------------

_CAST_RE = re.compile(r"::\s*([A-Za-z0-9_ ]+(?:\([^()]*\))?)\s*$")
_NUMERIC_TYPE_RE = re.compile(
    r"(smallint|integer|bigint|numeric|decimal|real|double precision)\s*(\(.*\))?",
    re.IGNORECASE)
_QUOTED_NUMBER_RE = re.compile(r"'([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)'")
_NOW_RE = re.compile(r"now\(\)|current_timestamp", re.IGNORECASE)


def _encloses(text):
    """True when the first "(" of text is matched by its last character."""
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth = 0
    in_string = False
    for pos, ch in enumerate(text):
        if in_string:
            if ch == "'":
                in_string = False
            continue
        if ch == "'":
            in_string = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return pos == len(text) - 1
    return False


# ---------------------------------------------------------------------------
# Physical options
# ---------------------------------------------------------------------------

_PHYSICAL_KEYS = ("unlogged", "fillfactor", "tablespace")


def _postgres_options(node):
    physical = _get(node, "physical") or {}
    return physical.get("postgres") or {}


# ---------------------------------------------------------------------------
# The dialect class (built over the loaded dialect-core BaseDialect)
# ---------------------------------------------------------------------------

_CLASSES = {}


def _postgres_class(core):
    base_cls = core.BaseDialect
    cls = _CLASSES.get(base_cls)
    if cls is not None:
        return cls

    class PostgresDialect(base_cls):
        """PostgreSQL dialect: every constraint natively enforced."""

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "postgres"
            self.variant = None
            self.capabilities = core.Capabilities(dialect="postgres", not_valid=True)

        # -- identifiers ---------------------------------------------------

        def fold_identifier(self, name):
            return name.lower()

        # -- types ---------------------------------------------------------

        def render_type(self, type_text):
            t = type_text.strip()
            if t.startswith("array<") and t.endswith(">"):
                return self.render_type(t[len("array<"):-1]) + "[]"
            if _BINARY_RE.fullmatch(t):
                return "BYTEA"
            if t == "json":
                return "JSONB"
            if t == "timestamp_tz":
                return "TIMESTAMPTZ"
            return super().render_type(t)

        def normalize_physical(self, text):
            normalized = super().normalize_physical(text)
            return _SYNONYM_RE.sub(lambda m: _SYNONYM_MAP[m.group(1)], normalized)

        def logical_type(self, physical):
            p = self.normalize_physical(physical)
            if p.endswith("[]"):
                return "array<" + self.logical_type(p[:-2]) + ">"
            for pattern, template in _LOGICAL:
                m = pattern.fullmatch(p)
                if m:
                    return m.expand(template)
            return super().logical_type(physical)

        # -- defaults ------------------------------------------------------

        def normalize_default(self, raw):
            if raw is None:
                return None
            text = raw.strip()
            numeric_cast = False
            while True:
                if _encloses(text):
                    text = text[1:-1].strip()
                    continue
                m = _CAST_RE.search(text)
                if m is None:
                    break
                if _NUMERIC_TYPE_RE.fullmatch(m.group(1).strip()):
                    numeric_cast = True
                text = text[:m.start()].strip()
            quoted = _QUOTED_NUMBER_RE.fullmatch(text)
            if numeric_cast and quoted:
                text = quoted.group(1)
            if _NOW_RE.fullmatch(text):
                return "current_timestamp"
            if text.upper() == "CURRENT_DATE":
                return "current_date"
            return super().normalize_default(text)

        # -- physical options ----------------------------------------------

        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                if key not in _PHYSICAL_KEYS:
                    messages.append("unknown physical option " + str(key))
                elif key == "unlogged" and not isinstance(value, bool):
                    messages.append("unlogged must be a boolean")
                elif key == "fillfactor" and (
                        isinstance(value, bool) or not isinstance(value, int)
                        or not 10 <= value <= 100):
                    messages.append("fillfactor must be an integer between 10 and 100")
                elif key == "tablespace" and not (isinstance(value, str) and value):
                    messages.append("tablespace must be a name")
            return messages

        def table_options(self, node):
            options = _postgres_options(node)
            text = ""
            if "fillfactor" in options:
                text += " WITH (fillfactor=" + str(options["fillfactor"]) + ")"
            if "tablespace" in options:
                text += " TABLESPACE " + self.quote_identifier(options["tablespace"])
            return text

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            statements = list(super().create_table(
                n, modes, foreign_keys=foreign_keys, indexes=indexes))
            if _postgres_options(n).get("unlogged"):
                statements[0] = ("CREATE UNLOGGED TABLE "
                                 + statements[0][len("CREATE TABLE "):])
            return statements

        # -- statements ----------------------------------------------------

        def alter_column_type(self, n, c, *, old=None):
            rel = self.relation(n)
            col = self.quote_identifier(_get(c, "name"))
            type_sql = self.render_type(_get(c, "type"))
            return ["ALTER TABLE " + rel + " ALTER COLUMN " + col + " TYPE "
                    + type_sql + " USING " + col + "::" + type_sql]

        def validate_constraint(self, n, kind, name):
            return (["SET LOCAL statement_timeout = 0"]
                    + list(super().validate_constraint(n, kind, name)))

        def create_index(self, n, i):
            pg = _get(i, "postgres")
            if not pg:
                return super().create_index(n, i)
            items = []
            for col, opclass in zip(_get(i, "columns"), pg["opclass"]):
                item = self.quote_identifier(col)
                if opclass is not None:
                    item += " " + opclass
                items.append(item)
            unique = "UNIQUE " if _get(i, "unique") else ""
            return ["CREATE " + unique + "INDEX " + self.quote_identifier(_get(i, "name"))
                    + " ON " + self.relation(n) + " USING " + pg["method"]
                    + " (" + ", ".join(items) + ")"]

        def create_extension(self, name, schema=None):
            sql = "CREATE EXTENSION IF NOT EXISTS " + self.quote_identifier(name)
            if schema is not None:
                sql += " SCHEMA " + self.quote_identifier(schema)
            return [sql]

        # -- introspection -------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            literals = ", ".join(self.string_literal(s.lower()) for s in schemas)
            in_schemas = "lower(n.nspname) IN (" + literals + ")"
            tables = "c.relkind IN ('r', 'p')"
            rel_join = ("JOIN pg_catalog.pg_class c ON c.oid = {0} "
                        "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace")
            action = ("CASE k.{0} WHEN 'a' THEN 'NO ACTION' WHEN 'r' THEN 'RESTRICT' "
                      "WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' "
                      "WHEN 'd' THEN 'SET DEFAULT' END")

            q_tables = " ".join([
                "SELECT n.nspname AS table_schema, c.relname AS table_name,",
                "obj_description(c.oid, 'pg_class') AS \"comment\"",
                "FROM pg_catalog.pg_class c",
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace",
                "WHERE " + tables + " AND " + in_schemas,
                "ORDER BY n.nspname, c.relname",
            ])

            q_columns = " ".join([
                "SELECT n.nspname AS table_schema, c.relname AS table_name,",
                "a.attname AS column_name, a.attnum AS ordinal_position,",
                "format_type(a.atttypid, a.atttypmod) AS data_type,",
                "CASE WHEN a.attnotnull THEN 'NO' ELSE 'YES' END AS is_nullable,",
                "pg_get_expr(d.adbin, d.adrelid) AS column_default,",
                "col_description(c.oid, a.attnum) AS \"comment\",",
                "CASE WHEN a.attidentity IN ('a', 'd') THEN 'YES' ELSE 'NO' END AS is_identity",
                "FROM pg_catalog.pg_attribute a",
                rel_join.format("a.attrelid"),
                "LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum",
                "WHERE a.attnum > 0 AND NOT a.attisdropped AND " + tables + " AND " + in_schemas,
                "ORDER BY n.nspname, c.relname, a.attnum",
            ])

            q_keys = " ".join([
                "SELECT n.nspname AS table_schema, c.relname AS table_name,",
                "k.conname AS constraint_name,",
                "CASE k.contype WHEN 'p' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END AS constraint_type,",
                "a.attname AS column_name,",
                "array_position(k.conkey, a.attnum) AS ordinal_position",
                "FROM pg_catalog.pg_constraint k",
                rel_join.format("k.conrelid"),
                "JOIN pg_catalog.pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = ANY(k.conkey)",
                "WHERE k.contype IN ('p', 'u') AND " + tables + " AND " + in_schemas,
                "ORDER BY n.nspname, c.relname, k.conname, array_position(k.conkey, a.attnum)",
            ])

            q_fks = " ".join([
                "SELECT n.nspname AS table_schema, c.relname AS table_name,",
                "k.conname AS constraint_name, a.attname AS column_name,",
                "array_position(k.conkey, a.attnum) AS ordinal_position,",
                "rn.nspname AS ref_schema, rc.relname AS ref_table, ra.attname AS ref_column,",
                action.format("confdeltype") + " AS on_delete,",
                action.format("confupdtype") + " AS on_update,",
                "k.convalidated AS is_validated",
                "FROM pg_catalog.pg_constraint k",
                rel_join.format("k.conrelid"),
                "JOIN pg_catalog.pg_class rc ON rc.oid = k.confrelid",
                "JOIN pg_catalog.pg_namespace rn ON rn.oid = rc.relnamespace",
                "JOIN pg_catalog.pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = ANY(k.conkey)",
                "JOIN pg_catalog.pg_attribute ra ON ra.attrelid = k.confrelid",
                "AND ra.attnum = k.confkey[array_position(k.conkey, a.attnum)]",
                "WHERE k.contype = 'f' AND " + tables + " AND " + in_schemas,
                "ORDER BY n.nspname, c.relname, k.conname, array_position(k.conkey, a.attnum)",
            ])

            q_checks = " ".join([
                "SELECT n.nspname AS table_schema, c.relname AS table_name,",
                "k.conname AS constraint_name,",
                "pg_get_expr(k.conbin, k.conrelid) AS check_clause,",
                "k.convalidated AS is_validated",
                "FROM pg_catalog.pg_constraint k",
                rel_join.format("k.conrelid"),
                "WHERE k.contype = 'c' AND " + tables + " AND " + in_schemas,
                "ORDER BY n.nspname, c.relname, k.conname",
            ])

            q_indexes = " ".join([
                "SELECT n.nspname AS table_schema, c.relname AS table_name,",
                "ic.relname AS index_name, i.indisunique AS is_unique,",
                "a.attname AS column_name, s.k + 1 AS ordinal_position,",
                "am.amname AS \"method\",",
                "CASE WHEN oc.opcdefault THEN NULL",
                "WHEN pg_opclass_is_visible(oc.oid) THEN oc.opcname",
                "ELSE ocn.nspname || '.' || oc.opcname END AS opclass",
                "FROM pg_catalog.pg_index i",
                rel_join.format("i.indrelid"),
                "JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid",
                "JOIN pg_catalog.pg_am am ON am.oid = ic.relam",
                "CROSS JOIN generate_series(0, i.indnkeyatts - 1) AS s(k)",
                "JOIN pg_catalog.pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = i.indkey[s.k]",
                "JOIN pg_catalog.pg_opclass oc ON oc.oid = i.indclass[s.k]",
                "JOIN pg_catalog.pg_namespace ocn ON ocn.oid = oc.opcnamespace",
                "WHERE " + tables + " AND " + in_schemas,
                "AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint pk",
                "WHERE pk.conindid = i.indexrelid AND pk.conrelid = i.indrelid",
                "AND pk.contype IN ('p', 'u'))",
                "ORDER BY n.nspname, c.relname, ic.relname, s.k",
            ])

            q_extensions = " ".join([
                "SELECT e.extname AS \"name\", n.nspname AS \"schema\"",
                "FROM pg_catalog.pg_extension e",
                "JOIN pg_catalog.pg_namespace n ON n.oid = e.extnamespace",
                "ORDER BY n.nspname, e.extname",
            ])

            q_opclasses = " ".join([
                "SELECT oc.opcname AS \"name\", n.nspname AS \"schema\",",
                "am.amname AS \"method\", pg_opclass_is_visible(oc.oid) AS is_visible",
                "FROM pg_catalog.pg_opclass oc",
                "JOIN pg_catalog.pg_namespace n ON n.oid = oc.opcnamespace",
                "JOIN pg_catalog.pg_am am ON am.oid = oc.opcmethod",
                "ORDER BY n.nspname, oc.opcname, am.amname",
            ])

            return {
                "tables": q_tables,
                "columns": q_columns,
                "key_constraints": q_keys,
                "foreign_keys": q_fks,
                "checks": q_checks,
                "indexes": q_indexes,
                "extensions": q_extensions,
                "opclasses": q_opclasses,
            }

    _CLASSES[base_cls] = PostgresDialect
    return PostgresDialect


def dialect(variant=None, *, quoting=False, repo_root=None):
    """Return the PostgreSQL dialect (R-PG-001)."""
    global PostgresDialect
    if variant is not None:
        raise ValueError("the postgres dialect has no variant " + repr(variant))
    cls = _postgres_class(_load_core(repo_root))
    PostgresDialect = cls
    return cls(quoting=quoting)


def __getattr__(name):
    if name == "PostgresDialect":
        return _postgres_class(_load_core(None))
    raise AttributeError(name)
