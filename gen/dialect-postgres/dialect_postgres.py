"""PostgreSQL dialect for dmt."""

import importlib.util
import os
import re
import sys


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(d)


def _load_dep(repo_root, slug, modname):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


_SYNONYMS = {
    "CHARACTER VARYING": "VARCHAR",
    "CHARACTER": "CHAR",
    "NUMERIC": "DECIMAL",
    "INT4": "INTEGER",
    "INT": "INTEGER",
    "INT8": "BIGINT",
    "INT2": "SMALLINT",
    "FLOAT8": "DOUBLE PRECISION",
    "FLOAT4": "REAL",
    "BOOL": "BOOLEAN",
    "TIMESTAMP WITHOUT TIME ZONE": "TIMESTAMP",
    "TIMESTAMP WITH TIME ZONE": "TIMESTAMPTZ",
    "TIME WITHOUT TIME ZONE": "TIME",
}

_SYNONYM_RE = re.compile(
    r"\b(TIMESTAMP WITHOUT TIME ZONE|TIMESTAMP WITH TIME ZONE|"
    r"TIME WITHOUT TIME ZONE|CHARACTER VARYING|CHARACTER|NUMERIC|"
    r"INT4|INT8|INT2|INT|FLOAT8|FLOAT4|BOOL)\b")

_BINARY_N = re.compile(r"binary\(\s*\d+\s*\)")

_SIMPLE_LOGICAL = {
    "VARCHAR": "string",
    "TEXT": "string",
    "DOUBLE PRECISION": "float64",
    "REAL": "float32",
    "TIMESTAMPTZ": "timestamp_tz",
    "BYTEA": "binary",
    "JSONB": "json",
    "JSON": "json",
}

_VARCHAR_N = re.compile(r"VARCHAR\((\d+)\)")
_CHAR_N = re.compile(r"CHAR\((\d+)\)")
_DECIMAL_PS = re.compile(r"DECIMAL\((\d+),(\d+)\)")

_CAST = re.compile(
    r"::\s*([A-Za-z_][A-Za-z0-9_ ]*)(\([^()]*\))?((?:\[\])*)\s*$")

_NUMERIC_TYPES = {
    "smallint", "integer", "bigint", "numeric", "real", "double precision",
}

_NUMBER_LITERAL = re.compile(
    r"'([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)'")


def _enclosed(text):
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth = 0
    in_str = False
    last = len(text) - 1
    for i, ch in enumerate(text):
        if ch == "'":
            in_str = not in_str
        elif not in_str:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i < last:
                    return False
    return True


_FK_ACTION = (
    "CASE {col} WHEN 'a' THEN 'NO ACTION' WHEN 'r' THEN 'RESTRICT' "
    "WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' "
    "WHEN 'd' THEN 'SET DEFAULT' END"
)


def _build(core):
    class PostgresDialect(core.BaseDialect):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "postgres"
            self.variant = None
            self.capabilities = core.Capabilities(
                dialect="postgres", not_valid=True)

        # Types ---------------------------------------------------------

        def render_type(self, type_text):
            t = type_text.strip()
            low = t.lower()
            if low.startswith("array<") and low.endswith(">"):
                return self.render_type(t[6:-1].strip()) + "[]"
            if low == "binary" or _BINARY_N.fullmatch(low):
                return "BYTEA"
            if low == "json":
                return "JSONB"
            if low == "timestamp_tz":
                return "TIMESTAMPTZ"
            return super().render_type(t)

        def normalize_physical(self, text):
            norm = super().normalize_physical(text)
            return _SYNONYM_RE.sub(lambda m: _SYNONYMS[m.group(1)], norm)

        def logical_type(self, physical):
            p = self.normalize_physical(physical)
            if p.endswith("[]"):
                return "array<" + self.logical_type(p[:-2]) + ">"
            if p in _SIMPLE_LOGICAL:
                return _SIMPLE_LOGICAL[p]
            m = _VARCHAR_N.fullmatch(p)
            if m:
                return "string(%s)" % m.group(1)
            m = _CHAR_N.fullmatch(p)
            if m:
                return "char(%s)" % m.group(1)
            m = _DECIMAL_PS.fullmatch(p)
            if m:
                return "decimal(%s,%s)" % (m.group(1), m.group(2))
            return super().logical_type(p)

        # Identifiers ---------------------------------------------------

        def fold_identifier(self, name):
            return name.lower()

        # Defaults ------------------------------------------------------

        def normalize_default(self, raw):
            if raw is None:
                return None
            text = raw.strip()
            numeric_cast = False
            while True:
                if _enclosed(text):
                    text = text[1:-1].strip()
                    continue
                m = _CAST.search(text)
                if m is None:
                    break
                numeric_cast = (
                    " ".join(m.group(1).split()).lower() in _NUMERIC_TYPES)
                text = text[:m.start()].strip()
            if numeric_cast:
                m = _NUMBER_LITERAL.fullmatch(text)
                if m:
                    text = m.group(1)
            low = text.lower()
            if low in ("now()", "current_timestamp"):
                return "current_timestamp"
            if low == "current_date":
                return "current_date"
            return text

        # Physical options ----------------------------------------------

        def _pg_options(self, node):
            return _get(_get(node, "physical"), "postgres") or {}

        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                if key == "unlogged":
                    if not isinstance(value, bool):
                        messages.append("unlogged must be a boolean")
                elif key == "fillfactor":
                    if (isinstance(value, bool) or not isinstance(value, int)
                            or not 10 <= value <= 100):
                        messages.append(
                            "fillfactor must be an integer between 10 and 100")
                elif key == "tablespace":
                    if not isinstance(value, str) or not value:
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
            statements = list(super().create_table(
                n, modes, foreign_keys=foreign_keys, indexes=indexes))
            if self._pg_options(n).get("unlogged"):
                statements[0] = (
                    "CREATE UNLOGGED TABLE"
                    + statements[0][len("CREATE TABLE"):])
            return statements

        # Statements ----------------------------------------------------

        def alter_column_type(self, n, c, *, old=None):
            col = self.quote_identifier(_get(c, "name"))
            typ = self.render_type(_get(c, "type"))
            return ["ALTER TABLE %s ALTER COLUMN %s TYPE %s USING %s::%s"
                    % (self.relation(n), col, typ, col, typ)]

        def validate_constraint(self, n, kind, name):
            return (["SET LOCAL statement_timeout = 0"]
                    + list(super().validate_constraint(n, kind, name)))

        def _opclass(self, opclass):
            schema, sep, name = opclass.rpartition(".")
            if sep:
                return (self.quote_identifier(schema) + "."
                        + self.quote_identifier(name))
            return self.quote_identifier(name)

        def create_index(self, n, i):
            pg = _get(i, "postgres")
            if pg is None:
                return super().create_index(n, i)
            opclasses = _get(pg, "opclass")
            parts = []
            for j, col in enumerate(_get(i, "columns")):
                item = self.quote_identifier(col)
                opclass = opclasses[j]
                if opclass is not None:
                    item += " " + self._opclass(opclass)
                parts.append(item)
            unique = "UNIQUE " if _get(i, "unique") else ""
            return ["CREATE %sINDEX %s ON %s USING %s (%s)" % (
                unique,
                self.quote_identifier(_get(i, "name")),
                self.relation(n),
                self.quote_identifier(_get(pg, "method")),
                ", ".join(parts),
            )]

        def create_extension(self, name, schema=None):
            sql = "CREATE EXTENSION IF NOT EXISTS " + self.quote_identifier(name)
            if schema is not None:
                sql += " SCHEMA " + self.quote_identifier(schema)
            return [sql]

        # Introspection -------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
            in_schema = "lower(n.nspname) IN (%s)" % in_list
            tables = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "obj_description(c.oid, 'pg_class') AS \"comment\" "
                "FROM pg_catalog.pg_class c "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "WHERE c.relkind IN ('r', 'p') AND " + in_schema + " "
                "ORDER BY n.nspname, c.relname"
            )
            columns = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "a.attname AS column_name, a.attnum AS ordinal_position, "
                "format_type(a.atttypid, a.atttypmod) AS data_type, "
                "CASE WHEN a.attnotnull THEN 'NO' ELSE 'YES' END AS is_nullable, "
                "pg_get_expr(d.adbin, d.adrelid) AS column_default, "
                "col_description(c.oid, a.attnum) AS \"comment\", "
                "CASE WHEN a.attidentity <> '' THEN 'YES' ELSE 'NO' END "
                "AS is_identity "
                "FROM pg_catalog.pg_attribute a "
                "JOIN pg_catalog.pg_class c ON c.oid = a.attrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "LEFT JOIN pg_catalog.pg_attrdef d "
                "ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
                "WHERE c.relkind IN ('r', 'p') AND a.attnum > 0 "
                "AND NOT a.attisdropped AND " + in_schema + " "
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
                "ON a.attrelid = con.conrelid AND a.attnum = ANY (con.conkey) "
                "WHERE con.contype IN ('p', 'u') AND c.relkind IN ('r', 'p') "
                "AND " + in_schema + " "
                "ORDER BY n.nspname, c.relname, con.conname, "
                "array_position(con.conkey, a.attnum)"
            )
            foreign_keys = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "con.conname AS constraint_name, a.attname AS column_name, "
                "array_position(con.conkey, a.attnum) AS ordinal_position, "
                "rn.nspname AS ref_schema, rc.relname AS ref_table, "
                "ra.attname AS ref_column, "
                + _FK_ACTION.format(col="con.confdeltype") + " AS on_delete, "
                + _FK_ACTION.format(col="con.confupdtype") + " AS on_update, "
                "con.convalidated AS is_validated "
                "FROM pg_catalog.pg_constraint con "
                "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_catalog.pg_class rc ON rc.oid = con.confrelid "
                "JOIN pg_catalog.pg_namespace rn ON rn.oid = rc.relnamespace "
                "JOIN pg_catalog.pg_attribute a "
                "ON a.attrelid = con.conrelid AND a.attnum = ANY (con.conkey) "
                "JOIN pg_catalog.pg_attribute ra "
                "ON ra.attrelid = con.confrelid "
                "AND ra.attnum = con.confkey[array_position(con.conkey, a.attnum)] "
                "WHERE con.contype = 'f' AND c.relkind IN ('r', 'p') "
                "AND " + in_schema + " "
                "ORDER BY n.nspname, c.relname, con.conname, "
                "array_position(con.conkey, a.attnum)"
            )
            checks = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "con.conname AS constraint_name, "
                "pg_get_expr(con.conbin, con.conrelid) AS check_clause, "
                "con.convalidated AS is_validated "
                "FROM pg_catalog.pg_constraint con "
                "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "WHERE con.contype = 'c' AND c.relkind IN ('r', 'p') "
                "AND " + in_schema + " "
                "ORDER BY n.nspname, c.relname, con.conname"
            )
            indexes = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "ic.relname AS index_name, i.indisunique AS is_unique, "
                "a.attname AS column_name, s.pos + 1 AS ordinal_position, "
                "am.amname AS method, "
                "CASE WHEN oc.opcdefault THEN NULL "
                "WHEN pg_opclass_is_visible(oc.oid) THEN oc.opcname "
                "ELSE ocn.nspname || '.' || oc.opcname END AS opclass "
                "FROM pg_catalog.pg_index i "
                "JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid "
                "JOIN pg_catalog.pg_class c ON c.oid = i.indrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_catalog.pg_am am ON am.oid = ic.relam "
                "CROSS JOIN generate_series(0, i.indnkeyatts - 1) AS s(pos) "
                "JOIN pg_catalog.pg_attribute a "
                "ON a.attrelid = i.indrelid AND a.attnum = i.indkey[s.pos] "
                "JOIN pg_catalog.pg_opclass oc ON oc.oid = i.indclass[s.pos] "
                "JOIN pg_catalog.pg_namespace ocn ON ocn.oid = oc.opcnamespace "
                "WHERE c.relkind IN ('r', 'p') AND " + in_schema + " "
                "AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint k "
                "WHERE k.conindid = i.indexrelid AND k.contype IN ('p', 'u')) "
                "ORDER BY n.nspname, c.relname, ic.relname, s.pos"
            )
            extensions = (
                "SELECT e.extname AS name, n.nspname AS \"schema\" "
                "FROM pg_catalog.pg_extension e "
                "JOIN pg_catalog.pg_namespace n ON n.oid = e.extnamespace "
                "ORDER BY n.nspname, e.extname"
            )
            opclasses = (
                "SELECT oc.opcname AS name, n.nspname AS \"schema\", "
                "am.amname AS method, "
                "pg_opclass_is_visible(oc.oid) AS is_visible "
                "FROM pg_catalog.pg_opclass oc "
                "JOIN pg_catalog.pg_namespace n ON n.oid = oc.opcnamespace "
                "JOIN pg_catalog.pg_am am ON am.oid = oc.opcmethod "
                "ORDER BY n.nspname, oc.opcname, am.amname"
            )
            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
                "extensions": extensions,
                "opclasses": opclasses,
            }

    return PostgresDialect


_CLASSES = {}


def _class_for(core):
    key = id(core.BaseDialect)
    entry = _CLASSES.get(key)
    if entry is None or entry[0] is not core.BaseDialect:
        entry = (core.BaseDialect, _build(core))
        _CLASSES[key] = entry
    return entry[1]


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("postgres has no variant %r" % (variant,))
    core = _load_dep(repo_root, "dialect-core", "dialect_core")
    return _class_for(core)(quoting=quoting)


def __getattr__(name):
    if name == "PostgresDialect":
        return _class_for(_load_dep(None, "dialect-core", "dialect_core"))
    raise AttributeError(name)
