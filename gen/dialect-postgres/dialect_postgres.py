"""PostgreSQL dialect for dmt.

Renders dmt models as PostgreSQL DDL, maps logical types to PostgreSQL types
and back, and reads a schema's tables, columns, keys, foreign keys, checks,
indexes and comments from pg_catalog.
"""

import importlib.util
import os
import re
import sys


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen":
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent
    return os.path.dirname(path)


def _load(repo_root, slug, modname):
    candidate = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if candidate and os.path.isdir(candidate):
        base = candidate
    else:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(modname, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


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

_TYPE_OVERRIDES = {"binary": "BYTEA", "json": "JSONB", "timestamp_tz": "TIMESTAMPTZ"}

_UNSUPPORTED = ("struct", "geography")

_OPTION_KEYS = ("unlogged", "fillfactor", "tablespace")

_CAST = re.compile(
    r"(.*\S)\s*::\s*([A-Za-z_][A-Za-z0-9_ ]*(?:\([0-9, ]*\))?(?:\[\])*)",
    re.S,
)

_NUMERIC_TYPES = ("integer", "bigint", "smallint", "numeric", "real", "double precision")

_QUOTED_NUMBER = re.compile(r"'(-?[0-9.]+)'")

_DEFAULT_KEYWORDS = {
    "now()": "current_timestamp",
    "current_timestamp": "current_timestamp",
    "current_date": "current_date",
}

_FK_ACTION = (
    "CASE {col} WHEN 'a' THEN 'NO ACTION' WHEN 'r' THEN 'RESTRICT' "
    "WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' "
    "WHEN 'd' THEN 'SET DEFAULT' END"
)


def _wrapped(text):
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth = 0
    for ch in text[:-1]:
        depth += (ch == "(") - (ch == ")")
        if depth == 0:
            return False
    return True


_CLASSES = {}


def _class_for(core):
    cls = _CLASSES.get(core)
    if cls is None:
        cls = _make_class(core)
        _CLASSES[core] = cls
    return cls


def _make_class(core):
    class PostgresDialect(core.BaseDialect):
        """PostgreSQL dialect: every constraint natively enforced."""

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "postgres"
            self.variant = None
            self.capabilities = core.Capabilities(dialect="postgres")

        # -- types -----------------------------------------------------

        def render_type(self, type_text):
            text = type_text.strip()
            low = text.lower()
            if low.startswith("array<") and low.endswith(">"):
                return self.render_type(text[6:-1]) + "[]"
            head = low.split("(")[0].split("<")[0].strip()
            if head in _UNSUPPORTED:
                raise core.UnsupportedOperation(
                    "postgres does not support type %s" % type_text
                )
            if head in _TYPE_OVERRIDES:
                return _TYPE_OVERRIDES[head]
            return super().render_type(type_text)

        def normalize_physical(self, text):
            result = super().normalize_physical(text)
            for pattern, replacement in _SYNONYMS:
                result = pattern.sub(replacement, result)
            return result

        def logical_type(self, physical):
            text = self.normalize_physical(physical)
            if text.endswith("[]"):
                return "array<" + self.logical_type(text[:-2]) + ">"
            for pattern, template in _LOGICAL:
                m = pattern.fullmatch(text)
                if m:
                    return m.expand(template)
            return super().logical_type(text)

        # -- DDL ---------------------------------------------------------

        def alter_column_type(self, n, c, *, old=None):
            col = self.quote_identifier(c.name)
            typ = self.render_type(c.type)
            return [
                "ALTER TABLE %s ALTER COLUMN %s TYPE %s USING %s::%s"
                % (self.relation(n), col, typ, col, typ)
            ]

        def _pg_options(self, n):
            return n.physical.get("postgres", {})

        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                if key not in _OPTION_KEYS:
                    messages.append("unknown physical option %s" % key)
                elif key == "unlogged" and not isinstance(value, bool):
                    messages.append("unlogged must be a boolean")
                elif key == "fillfactor" and not (
                    isinstance(value, int)
                    and not isinstance(value, bool)
                    and 10 <= value <= 100
                ):
                    messages.append("fillfactor must be an integer between 10 and 100")
                elif key == "tablespace" and not (isinstance(value, str) and value):
                    messages.append("tablespace must be a name")
            return messages

        def table_options(self, n):
            opts = self._pg_options(n)
            text = ""
            if "fillfactor" in opts:
                text += " WITH (fillfactor=%d)" % opts["fillfactor"]
            if "tablespace" in opts:
                text += " TABLESPACE " + self.quote_identifier(opts["tablespace"])
            return text

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            statements = list(
                super().create_table(
                    n, modes, foreign_keys=foreign_keys, indexes=indexes
                )
            )
            if self._pg_options(n).get("unlogged") is True:
                statements[0] = (
                    "CREATE UNLOGGED TABLE" + statements[0][len("CREATE TABLE"):]
                )
            return statements

        # -- introspection -----------------------------------------------

        def introspection_queries(self, schemas, database=None):
            schema_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
            scope = (
                "c.relkind IN ('r', 'p') AND lower(n.nspname) IN (%s)" % schema_list
            )
            tables = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "obj_description(c.oid, 'pg_class') AS comment "
                "FROM pg_catalog.pg_class c "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "WHERE " + scope + " "
                "ORDER BY n.nspname, c.relname"
            )
            columns = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "a.attname AS column_name, a.attnum AS ordinal_position, "
                "format_type(a.atttypid, a.atttypmod) AS data_type, "
                "CASE WHEN a.attnotnull THEN 'NO' ELSE 'YES' END AS is_nullable, "
                "pg_get_expr(d.adbin, d.adrelid) AS column_default, "
                "col_description(c.oid, a.attnum) AS comment, "
                "CASE WHEN a.attidentity IN ('a', 'd') THEN 'YES' ELSE 'NO' END "
                "AS is_identity "
                "FROM pg_catalog.pg_attribute a "
                "JOIN pg_catalog.pg_class c ON c.oid = a.attrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "LEFT JOIN pg_catalog.pg_attrdef d "
                "ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
                "WHERE " + scope + " AND a.attnum > 0 AND NOT a.attisdropped "
                "ORDER BY n.nspname, c.relname, a.attnum"
            )
            key_constraints = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "con.conname AS constraint_name, "
                "CASE WHEN con.contype = 'p' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END "
                "AS constraint_type, "
                "a.attname AS column_name, "
                "array_position(con.conkey, a.attnum) AS ordinal_position "
                "FROM pg_catalog.pg_constraint con "
                "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_catalog.pg_attribute a "
                "ON a.attrelid = con.conrelid AND a.attnum = ANY(con.conkey) "
                "WHERE " + scope + " AND con.contype IN ('p', 'u') "
                "ORDER BY n.nspname, c.relname, con.conname, ordinal_position"
            )
            foreign_keys = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "con.conname AS constraint_name, a.attname AS column_name, "
                "array_position(con.conkey, a.attnum) AS ordinal_position, "
                "rn.nspname AS ref_schema, rc.relname AS ref_table, "
                "ra.attname AS ref_column, "
                + _FK_ACTION.format(col="con.confdeltype") + " AS on_delete, "
                + _FK_ACTION.format(col="con.confupdtype") + " AS on_update "
                "FROM pg_catalog.pg_constraint con "
                "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_catalog.pg_class rc ON rc.oid = con.confrelid "
                "JOIN pg_catalog.pg_namespace rn ON rn.oid = rc.relnamespace "
                "JOIN pg_catalog.pg_attribute a "
                "ON a.attrelid = con.conrelid AND a.attnum = ANY(con.conkey) "
                "JOIN pg_catalog.pg_attribute ra "
                "ON ra.attrelid = con.confrelid "
                "AND ra.attnum = con.confkey[array_position(con.conkey, a.attnum)] "
                "WHERE " + scope + " AND con.contype = 'f' "
                "ORDER BY n.nspname, c.relname, con.conname, ordinal_position"
            )
            checks = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "con.conname AS constraint_name, "
                "pg_get_expr(con.conbin, con.conrelid) AS check_clause "
                "FROM pg_catalog.pg_constraint con "
                "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "WHERE " + scope + " AND con.contype = 'c' "
                "ORDER BY n.nspname, c.relname, con.conname"
            )
            indexes = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "ic.relname AS index_name, i.indisunique AS is_unique, "
                "a.attname AS column_name, "
                "array_position(i.indkey::int2[], a.attnum) AS ordinal_position "
                "FROM pg_catalog.pg_index i "
                "JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid "
                "JOIN pg_catalog.pg_class c ON c.oid = i.indrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_catalog.pg_attribute a "
                "ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
                "WHERE " + scope + " AND NOT EXISTS ("
                "SELECT 1 FROM pg_catalog.pg_constraint k "
                "WHERE k.conindid = i.indexrelid AND k.contype IN ('p', 'u')) "
                "ORDER BY n.nspname, c.relname, ic.relname, ordinal_position"
            )
            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
            }

        def normalize_default(self, raw):
            if raw is None:
                return None
            text = raw.strip()
            numeric = False
            while True:
                m = _CAST.fullmatch(text)
                if m:
                    numeric = (
                        m.group(2).split("(")[0].strip().lower() in _NUMERIC_TYPES
                    )
                    text = m.group(1).strip()
                elif _wrapped(text):
                    text = text[1:-1].strip()
                else:
                    break
            quoted = _QUOTED_NUMBER.fullmatch(text)
            if numeric and quoted:
                text = quoted.group(1)
            mapped = _DEFAULT_KEYWORDS.get(text.lower())
            if mapped is not None:
                return mapped
            return super().normalize_default(text)

    return PostgresDialect


def dialect(variant=None, *, quoting=False, repo_root=None):
    """Return the PostgreSQL dialect; it has no variants."""
    if variant is not None:
        raise ValueError("postgres dialect has no variant %r" % (variant,))
    core = _load(repo_root, "dialect-core", "dialect_core")
    return _class_for(core)(quoting=quoting)


PostgresDialect = _class_for(_load(None, "dialect-core", "dialect_core"))
