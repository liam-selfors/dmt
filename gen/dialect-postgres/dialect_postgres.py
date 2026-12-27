"""PostgreSQL dialect for dmt."""

import importlib.util
import os
import re
import sys

_CORE_SLUG = "dialect-core"
_CORE_MODULE = "dialect_core"


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
    return os.path.dirname(d)


def _dep_dir(repo_root, slug):
    if repo_root is not None:
        path = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(path):
            return path
    return os.path.join(_tool_root(), "gen", slug)


def _load(repo_root, slug, modname):
    base = _dep_dir(repo_root, slug)
    path = os.path.join(base, modname + ".py")
    search = None
    if not os.path.isfile(path):
        search = [os.path.join(base, modname)]
        path = os.path.join(base, modname, "__init__.py")
    existing = sys.modules.get(modname)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _load_core(repo_root):
    return _load(repo_root, _CORE_SLUG, _CORE_MODULE)


_TYPE_OVERRIDES = {
    "binary": "BYTEA",
    "json": "JSONB",
    "timestamp_tz": "TIMESTAMPTZ",
}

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

_CAST = re.compile(r"::\s*([A-Za-z_][A-Za-z0-9_ ]*)(\([^()]*\))?(\[\])*\s*$")
_NUMERIC_TYPES = {"smallint", "integer", "bigint", "numeric", "real", "double precision"}
_QUOTED_NUMBER = re.compile(r"'-?\d+(\.\d+)?'")
_DEFAULT_KEYWORDS = {
    "now()": "current_timestamp",
    "current_timestamp": "current_timestamp",
    "current_date": "current_date",
}

_PHYSICAL_KEYS = ("unlogged", "fillfactor", "tablespace")


def _enclosed(text):
    if not text.startswith("("):
        return False
    depth = 0
    quoted = False
    for i, ch in enumerate(text):
        if ch == "'":
            quoted = not quoted
        elif not quoted:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return i == len(text) - 1
    return False


def _pg_options(node):
    physical = _get(node, "physical") or {}
    return _get(physical, "postgres") or {}


def _build(core):
    class PostgresDialect(core.BaseDialect):
        name = "postgres"
        variant = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "postgres"
            self.variant = None
            self.capabilities = core.Capabilities(dialect="postgres", not_valid=True)

        # -- identifiers -------------------------------------------------
        def fold_identifier(self, name):
            return name.lower()

        # -- types -------------------------------------------------------
        def render_type(self, type_text):
            t = type_text.strip()
            if t.startswith("array<") and t.endswith(">"):
                return self.render_type(t[6:-1]) + "[]"
            head = t.split("(", 1)[0].strip()
            if head in _TYPE_OVERRIDES:
                return _TYPE_OVERRIDES[head]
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
            for pattern, template in _LOGICAL:
                m = pattern.fullmatch(p)
                if m:
                    return m.expand(template)
            return super().logical_type(p)

        # -- defaults ----------------------------------------------------
        def normalize_default(self, raw):
            if raw is None:
                return None
            text = raw.strip()
            numeric = False
            while True:
                before = text
                if _enclosed(text):
                    text = text[1:-1].strip()
                m = _CAST.search(text)
                if m:
                    numeric = m.group(1).strip().lower() in _NUMERIC_TYPES
                    text = text[:m.start()].strip()
                if text == before:
                    break
            if numeric and _QUOTED_NUMBER.fullmatch(text):
                text = text[1:-1]
            return _DEFAULT_KEYWORDS.get(text.lower(), text)

        # -- physical options --------------------------------------------
        def validate_physical(self, options):
            messages = []
            for key in options:
                if key not in _PHYSICAL_KEYS:
                    messages.append(f"unknown physical option {key}")
            if "unlogged" in options and not isinstance(options["unlogged"], bool):
                messages.append("unlogged must be a boolean")
            if "fillfactor" in options:
                v = options["fillfactor"]
                if isinstance(v, bool) or not isinstance(v, int) or not 10 <= v <= 100:
                    messages.append("fillfactor must be an integer between 10 and 100")
            if "tablespace" in options:
                v = options["tablespace"]
                if not isinstance(v, str) or not v:
                    messages.append("tablespace must be a name")
            return messages

        def table_options(self, node):
            opts = _pg_options(node)
            out = ""
            if "fillfactor" in opts:
                out += f" WITH (fillfactor={opts['fillfactor']})"
            if "tablespace" in opts:
                out += f" TABLESPACE {self.quote_identifier(opts['tablespace'])}"
            return out

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            stmts = list(super().create_table(
                n, modes, foreign_keys=foreign_keys, indexes=indexes))
            if _pg_options(n).get("unlogged"):
                stmts[0] = "CREATE UNLOGGED TABLE " + stmts[0][len("CREATE TABLE "):]
            return stmts

        # -- statements --------------------------------------------------
        def alter_column_type(self, n, c, *, old=None):
            col = self.quote_identifier(_get(c, "name"))
            typ = self.render_type(_get(c, "type"))
            return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN {col} TYPE {typ} "
                    f"USING {col}::{typ}"]

        def validate_constraint(self, n, kind, name):
            return ["SET LOCAL statement_timeout = 0"] + list(
                super().validate_constraint(n, kind, name))

        def _render_opclass(self, opclass):
            schema, sep, name = opclass.rpartition(".")
            if sep:
                return self.quote_identifier(schema) + "." + self.quote_identifier(name)
            return self.quote_identifier(name)

        def create_index(self, n, i):
            pg = _get(i, "postgres")
            if pg is None:
                return super().create_index(n, i)
            columns = list(_get(i, "columns") or [])
            opclasses = list(_get(pg, "opclass") or [])
            opclasses += [None] * (len(columns) - len(opclasses))
            parts = []
            for col, opclass in zip(columns, opclasses):
                part = self.quote_identifier(col)
                if opclass is not None:
                    part += " " + self._render_opclass(opclass)
                parts.append(part)
            unique = "UNIQUE " if _get(i, "unique") else ""
            return [f"CREATE {unique}INDEX {self.quote_identifier(_get(i, 'name'))} "
                    f"ON {self.relation(n)} USING {self.quote_identifier(_get(pg, 'method'))} "
                    f"({', '.join(parts)})"]

        def create_extension(self, name, schema=None):
            stmt = f"CREATE EXTENSION IF NOT EXISTS {self.quote_identifier(name)}"
            if schema is not None:
                stmt += f" SCHEMA {self.quote_identifier(schema)}"
            return [stmt]

        # -- introspection -----------------------------------------------
        def introspection_queries(self, schemas, database=None):
            lits = ", ".join(self.string_literal(s.lower()) for s in schemas)
            in_schemas = f"lower(n.nspname) IN ({lits})"
            tables_filter = f"c.relkind IN ('r', 'p') AND {in_schemas}"
            return {
                "tables": (
                    "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                    "obj_description(c.oid, 'pg_class') AS \"comment\" "
                    "FROM pg_catalog.pg_class c "
                    "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                    f"WHERE {tables_filter} "
                    "ORDER BY table_schema, table_name"
                ),
                "columns": (
                    "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                    "a.attname AS column_name, a.attnum AS ordinal_position, "
                    "format_type(a.atttypid, a.atttypmod) AS data_type, "
                    "CASE WHEN a.attnotnull THEN 'NO' ELSE 'YES' END AS is_nullable, "
                    "pg_get_expr(d.adbin, d.adrelid) AS column_default, "
                    "col_description(c.oid, a.attnum) AS \"comment\", "
                    "CASE WHEN a.attidentity <> '' THEN 'YES' ELSE 'NO' END AS is_identity "
                    "FROM pg_catalog.pg_attribute a "
                    "JOIN pg_catalog.pg_class c ON c.oid = a.attrelid "
                    "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                    "LEFT JOIN pg_catalog.pg_attrdef d "
                    "ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
                    f"WHERE {tables_filter} AND a.attnum > 0 AND NOT a.attisdropped "
                    "ORDER BY table_schema, table_name, ordinal_position"
                ),
                "key_constraints": (
                    "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                    "con.conname AS constraint_name, "
                    "CASE con.contype WHEN 'p' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END "
                    "AS constraint_type, "
                    "a.attname AS column_name, "
                    "array_position(con.conkey, a.attnum) AS ordinal_position "
                    "FROM pg_catalog.pg_constraint con "
                    "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid "
                    "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                    "JOIN pg_catalog.pg_attribute a "
                    "ON a.attrelid = con.conrelid AND a.attnum = ANY (con.conkey) "
                    f"WHERE con.contype IN ('p', 'u') AND {tables_filter} "
                    "ORDER BY table_schema, table_name, constraint_name, ordinal_position"
                ),
                "foreign_keys": (
                    "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                    "con.conname AS constraint_name, a.attname AS column_name, "
                    "array_position(con.conkey, a.attnum) AS ordinal_position, "
                    "rn.nspname AS ref_schema, rc.relname AS ref_table, "
                    "ra.attname AS ref_column, "
                    "CASE con.confdeltype WHEN 'a' THEN 'NO ACTION' WHEN 'r' THEN 'RESTRICT' "
                    "WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' "
                    "WHEN 'd' THEN 'SET DEFAULT' END AS on_delete, "
                    "CASE con.confupdtype WHEN 'a' THEN 'NO ACTION' WHEN 'r' THEN 'RESTRICT' "
                    "WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' "
                    "WHEN 'd' THEN 'SET DEFAULT' END AS on_update, "
                    "con.convalidated AS is_validated "
                    "FROM pg_catalog.pg_constraint con "
                    "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid "
                    "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                    "JOIN pg_catalog.pg_class rc ON rc.oid = con.confrelid "
                    "JOIN pg_catalog.pg_namespace rn ON rn.oid = rc.relnamespace "
                    "JOIN pg_catalog.pg_attribute a "
                    "ON a.attrelid = con.conrelid AND a.attnum = ANY (con.conkey) "
                    "JOIN pg_catalog.pg_attribute ra ON ra.attrelid = con.confrelid "
                    "AND ra.attnum = con.confkey[array_position(con.conkey, a.attnum)] "
                    f"WHERE con.contype = 'f' AND {tables_filter} "
                    "ORDER BY table_schema, table_name, constraint_name, ordinal_position"
                ),
                "checks": (
                    "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                    "con.conname AS constraint_name, "
                    "pg_get_expr(con.conbin, con.conrelid) AS check_clause, "
                    "con.convalidated AS is_validated "
                    "FROM pg_catalog.pg_constraint con "
                    "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid "
                    "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                    f"WHERE con.contype = 'c' AND {tables_filter} "
                    "ORDER BY table_schema, table_name, constraint_name"
                ),
                "indexes": (
                    "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                    "ic.relname AS index_name, i.indisunique AS is_unique, "
                    "a.attname AS column_name, s.k + 1 AS ordinal_position, "
                    "am.amname AS method, "
                    "CASE WHEN opc.opcdefault THEN NULL "
                    "WHEN pg_opclass_is_visible(opc.oid) THEN opc.opcname "
                    "ELSE ocn.nspname || '.' || opc.opcname END AS opclass "
                    "FROM pg_catalog.pg_index i "
                    "JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid "
                    "JOIN pg_catalog.pg_class c ON c.oid = i.indrelid "
                    "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                    "JOIN pg_catalog.pg_am am ON am.oid = ic.relam "
                    "CROSS JOIN generate_series(0, i.indnkeyatts - 1) AS s(k) "
                    "JOIN pg_catalog.pg_attribute a "
                    "ON a.attrelid = i.indrelid AND a.attnum = i.indkey[s.k] "
                    "JOIN pg_catalog.pg_opclass opc ON opc.oid = i.indclass[s.k] "
                    "JOIN pg_catalog.pg_namespace ocn ON ocn.oid = opc.opcnamespace "
                    f"WHERE {tables_filter} "
                    "AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint pc "
                    "WHERE pc.conindid = i.indexrelid AND pc.contype IN ('p', 'u')) "
                    "ORDER BY table_schema, table_name, index_name, ordinal_position"
                ),
                "extensions": (
                    "SELECT e.extname AS \"name\", en.nspname AS \"schema\" "
                    "FROM pg_catalog.pg_extension e "
                    "JOIN pg_catalog.pg_namespace en ON en.oid = e.extnamespace "
                    "ORDER BY \"schema\", \"name\""
                ),
                "opclasses": (
                    "SELECT opc.opcname AS \"name\", ns.nspname AS \"schema\", "
                    "am.amname AS method, pg_opclass_is_visible(opc.oid) AS is_visible "
                    "FROM pg_catalog.pg_opclass opc "
                    "JOIN pg_catalog.pg_namespace ns ON ns.oid = opc.opcnamespace "
                    "JOIN pg_catalog.pg_am am ON am.oid = opc.opcmethod "
                    "ORDER BY \"schema\", \"name\", method"
                ),
                "schemas": (
                    "SELECT nspname AS schema_name FROM pg_catalog.pg_namespace "
                    "ORDER BY schema_name"
                ),
            }

    PostgresDialect.__qualname__ = "PostgresDialect"
    return PostgresDialect


_CLASSES = {}


def _class_for(core):
    cls = _CLASSES.get(core)
    if cls is None:
        cls = _build(core)
        _CLASSES[core] = cls
    return cls


PostgresDialect = _class_for(_load_core(None))


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError(f"postgres has no variant {variant!r}")
    cls = _class_for(_load_core(repo_root))
    return cls(quoting=quoting)
