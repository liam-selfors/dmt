"""PostgreSQL dialect for dmt: DDL rendering, type mapping and pg_catalog introspection."""

import importlib.util
import os
import re
import sys

_CORE_SLUG = "dialect-core"
_CORE_MODULE = "dialect_core"

_CLASS_CACHE = {}


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _module_file(base):
    flat = os.path.join(base, _CORE_MODULE + ".py")
    if os.path.isfile(flat):
        return flat, False
    return os.path.join(base, _CORE_MODULE, "__init__.py"), True


def _load_core(repo_root):
    rel = os.path.join("gen", _CORE_SLUG)
    if repo_root is not None and os.path.isdir(os.path.join(repo_root, rel)):
        base = os.path.join(repo_root, rel)
    else:
        base = os.path.join(_tool_root(), rel)
    path, is_pkg = _module_file(base)
    real = os.path.realpath(path)
    existing = sys.modules.get(_CORE_MODULE)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == real:
            return existing
    spec = importlib.util.spec_from_file_location(
        _CORE_MODULE,
        path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[_CORE_MODULE] = module
    spec.loader.exec_module(module)
    return module


_SYNONYMS = [
    (re.compile(r"\bCHARACTER VARYING\b"), "VARCHAR"),
    (re.compile(r"\bTIMESTAMP WITHOUT TIME ZONE\b"), "TIMESTAMP"),
    (re.compile(r"\bTIMESTAMP WITH TIME ZONE\b"), "TIMESTAMPTZ"),
    (re.compile(r"\bTIME WITHOUT TIME ZONE\b"), "TIME"),
    (re.compile(r"\bCHARACTER\b"), "CHAR"),
    (re.compile(r"\bNUMERIC\b"), "DECIMAL"),
    (re.compile(r"\bINT4\b"), "INTEGER"),
    (re.compile(r"\bINT\b"), "INTEGER"),
    (re.compile(r"\bINT8\b"), "BIGINT"),
    (re.compile(r"\bINT2\b"), "SMALLINT"),
    (re.compile(r"\bFLOAT8\b"), "DOUBLE PRECISION"),
    (re.compile(r"\bFLOAT4\b"), "REAL"),
    (re.compile(r"\bBOOL\b"), "BOOLEAN"),
]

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

_KNOWN_OPTIONS = ("unlogged", "fillfactor", "tablespace")

_TYPE_RE = re.compile(r'[A-Za-z_"][A-Za-z0-9_ ."]*(?:\([0-9, ]*\))?[A-Za-z ]*(?:\[\d*\])*')
_NUMERIC_TYPE_RE = re.compile(
    r"(?:smallint|integer|bigint|numeric|decimal|real|double precision)(?:\(\s*\d+\s*(?:,\s*\d+\s*)?\))?",
    re.IGNORECASE,
)
_QUOTED_NUMBER_RE = re.compile(r"'(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)'")

_ACTION_SQL = (
    "CASE {col} WHEN 'a' THEN 'NO ACTION' WHEN 'r' THEN 'RESTRICT' "
    "WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' WHEN 'd' THEN 'SET DEFAULT' END"
)


def _strip_outer_parens(text):
    """The text inside parentheses that enclose the whole text, or None."""
    if not (text.startswith("(") and text.endswith(")")):
        return None
    depth = 0
    quote = None
    i = 0
    last = len(text) - 1
    while i <= last:
        ch = text[i]
        if quote:
            if ch == quote:
                if i < last and text[i + 1] == quote:
                    i += 2
                    continue
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i != last:
                return None
        i += 1
    return text[1:-1].strip()


def _split_trailing_cast(text):
    """(expression, type) for a trailing top-level ::<type> cast, or None."""
    depth = 0
    quote = None
    pos = -1
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if quote:
            if ch == quote:
                if i + 1 < n and text[i + 1] == quote:
                    i += 2
                    continue
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == ":" and depth == 0 and text[i + 1:i + 2] == ":":
            pos = i
            i += 2
            continue
        i += 1
    if pos < 0:
        return None
    type_text = text[pos + 2:].strip()
    if not _TYPE_RE.fullmatch(type_text):
        return None
    return text[:pos].strip(), type_text


def _make_class(core):
    BaseDialect = core.BaseDialect
    Capabilities = core.Capabilities
    UnsupportedOperation = core.UnsupportedOperation

    class PostgresDialect(BaseDialect):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "postgres"
            self.variant = None
            self.capabilities = Capabilities(dialect="postgres", not_valid=True)

        def fold_identifier(self, name):
            return name.lower()

        def render_type(self, type_text):
            t = type_text.strip()
            low = t.lower()
            if low.startswith("array<") and low.endswith(">"):
                return self.render_type(t[6:-1]) + "[]"
            base = re.match(r"[a-z_][a-z0-9_]*", low).group(0)
            if base == "binary":
                return "BYTEA"
            if base == "json":
                return "JSONB"
            if base == "timestamp_tz":
                return "TIMESTAMPTZ"
            if base in ("struct", "geography"):
                raise UnsupportedOperation("postgres does not support type " + t)
            return super().render_type(t)

        def normalize_physical(self, text):
            out = super().normalize_physical(text)
            for pattern, replacement in _SYNONYMS:
                out = pattern.sub(replacement, out)
            return out

        def logical_type(self, physical):
            p = self.normalize_physical(physical)
            if p.endswith("[]"):
                return "array<" + self.logical_type(p[:-2]) + ">"
            m = re.fullmatch(r"VARCHAR\((\d+)\)", p)
            if m:
                return "string(" + m.group(1) + ")"
            m = re.fullmatch(r"CHAR\((\d+)\)", p)
            if m:
                return "char(" + m.group(1) + ")"
            m = re.fullmatch(r"DECIMAL\((\d+),(\d+)\)", p)
            if m:
                return "decimal(" + m.group(1) + "," + m.group(2) + ")"
            if p in _SIMPLE_LOGICAL:
                return _SIMPLE_LOGICAL[p]
            return super().logical_type(p)

        def alter_column_type(self, n, c, *, old=None):
            rel = self.relation(n)
            col = self.quote_identifier(_get(c, "name"))
            typ = self.render_type(_get(c, "type"))
            return [
                "ALTER TABLE " + rel + " ALTER COLUMN " + col + " TYPE " + typ
                + " USING " + col + "::" + typ
            ]

        def validate_constraint(self, n, kind, name):
            return ["SET LOCAL statement_timeout = 0"] + list(
                super().validate_constraint(n, kind, name)
            )

        def _pg_options(self, node):
            physical = _get(node, "physical") or {}
            return physical.get("postgres") or {}

        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                if key not in _KNOWN_OPTIONS:
                    messages.append("unknown physical option " + str(key))
                elif key == "unlogged":
                    if not isinstance(value, bool):
                        messages.append("unlogged must be a boolean")
                elif key == "fillfactor":
                    if not (isinstance(value, int) and not isinstance(value, bool)
                            and 10 <= value <= 100):
                        messages.append("fillfactor must be an integer between 10 and 100")
                elif not (isinstance(value, str) and value):
                    messages.append("tablespace must be a name")
            return messages

        def table_options(self, node):
            opts = self._pg_options(node)
            out = ""
            if "fillfactor" in opts:
                out += " WITH (fillfactor=" + str(opts["fillfactor"]) + ")"
            if "tablespace" in opts:
                out += " TABLESPACE " + self.quote_identifier(opts["tablespace"])
            return out

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            stmts = list(super().create_table(
                n, modes, foreign_keys=foreign_keys, indexes=indexes))
            if self._pg_options(n).get("unlogged"):
                stmts[0] = "CREATE UNLOGGED TABLE " + stmts[0][len("CREATE TABLE "):]
            return stmts

        def normalize_default(self, raw):
            if raw is None:
                return None
            text = raw.strip()
            while True:
                previous = text
                inner = _strip_outer_parens(text)
                if inner is not None:
                    text = inner
                cast = _split_trailing_cast(text)
                if cast is not None:
                    expr, type_text = cast
                    if _NUMERIC_TYPE_RE.fullmatch(type_text):
                        m = _QUOTED_NUMBER_RE.fullmatch(expr)
                        if m:
                            expr = m.group(1)
                    text = expr
                if text == previous:
                    break
            low = text.lower()
            if low in ("now()", "current_timestamp"):
                text = "current_timestamp"
            elif low == "current_date":
                text = "current_date"
            return super().normalize_default(text)

        def introspection_queries(self, schemas, database=None):
            schema_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
            rel_from = (
                "FROM pg_catalog.pg_class c "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace"
            )
            rel_where = (
                "c.relkind IN ('r', 'p') AND lower(n.nspname) IN (" + schema_list + ")"
            )
            con_from = (
                "FROM pg_catalog.pg_constraint con "
                "JOIN pg_catalog.pg_class c ON c.oid = con.conrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace"
            )
            tables = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "obj_description(c.oid, 'pg_class') AS comment "
                + rel_from + " WHERE " + rel_where
                + " ORDER BY n.nspname, c.relname"
            )
            columns = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "a.attname AS column_name, a.attnum AS ordinal_position, "
                "format_type(a.atttypid, a.atttypmod) AS data_type, "
                "CASE WHEN a.attnotnull THEN 'NO' ELSE 'YES' END AS is_nullable, "
                "pg_get_expr(d.adbin, d.adrelid) AS column_default, "
                "col_description(c.oid, a.attnum) AS comment, "
                "CASE WHEN a.attidentity IN ('a', 'd') THEN 'YES' ELSE 'NO' END AS is_identity "
                "FROM pg_catalog.pg_attribute a "
                "JOIN pg_catalog.pg_class c ON c.oid = a.attrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
                "WHERE " + rel_where + " AND a.attnum > 0 AND NOT a.attisdropped"
                " ORDER BY n.nspname, c.relname, a.attnum"
            )
            key_constraints = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "con.conname AS constraint_name, "
                "CASE con.contype WHEN 'p' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END AS constraint_type, "
                "a.attname AS column_name, k.ord AS ordinal_position "
                + con_from
                + " CROSS JOIN generate_series(1, array_length(con.conkey, 1)) AS k(ord) "
                "JOIN pg_catalog.pg_attribute a ON a.attrelid = con.conrelid "
                "AND a.attnum = con.conkey[k.ord] "
                "WHERE con.contype IN ('p', 'u') AND " + rel_where
                + " ORDER BY n.nspname, c.relname, con.conname, k.ord"
            )
            foreign_keys = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "con.conname AS constraint_name, a.attname AS column_name, "
                "k.ord AS ordinal_position, rn.nspname AS ref_schema, "
                "rc.relname AS ref_table, ra.attname AS ref_column, "
                + _ACTION_SQL.format(col="con.confdeltype") + " AS on_delete, "
                + _ACTION_SQL.format(col="con.confupdtype") + " AS on_update, "
                "con.convalidated AS is_validated "
                + con_from
                + " JOIN pg_catalog.pg_class rc ON rc.oid = con.confrelid "
                "JOIN pg_catalog.pg_namespace rn ON rn.oid = rc.relnamespace "
                "CROSS JOIN generate_series(1, array_length(con.conkey, 1)) AS k(ord) "
                "JOIN pg_catalog.pg_attribute a ON a.attrelid = con.conrelid "
                "AND a.attnum = con.conkey[k.ord] "
                "JOIN pg_catalog.pg_attribute ra ON ra.attrelid = con.confrelid "
                "AND ra.attnum = con.confkey[k.ord] "
                "WHERE con.contype = 'f' AND " + rel_where
                + " ORDER BY n.nspname, c.relname, con.conname, k.ord"
            )
            checks = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "con.conname AS constraint_name, "
                "pg_get_expr(con.conbin, con.conrelid) AS check_clause, "
                "con.convalidated AS is_validated "
                + con_from
                + " WHERE con.contype = 'c' AND " + rel_where
                + " ORDER BY n.nspname, c.relname, con.conname"
            )
            indexes = (
                "SELECT n.nspname AS table_schema, c.relname AS table_name, "
                "ic.relname AS index_name, i.indisunique AS is_unique, "
                "a.attname AS column_name, k.ord AS ordinal_position "
                "FROM pg_catalog.pg_index i "
                "JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid "
                "JOIN pg_catalog.pg_class c ON c.oid = i.indrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                "CROSS JOIN generate_series(1, i.indnkeyatts) AS k(ord) "
                "JOIN pg_catalog.pg_attribute a ON a.attrelid = i.indrelid "
                "AND a.attnum = i.indkey[k.ord - 1] "
                "WHERE " + rel_where
                + " AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint con "
                "WHERE con.conindid = i.indexrelid AND con.contype IN ('p', 'u'))"
                " ORDER BY n.nspname, c.relname, ic.relname, k.ord"
            )
            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
            }

    return PostgresDialect


def _dialect_class(core):
    key = id(core)
    cached = _CLASS_CACHE.get(key)
    if cached is None or cached[0] is not core:
        cached = (core, _make_class(core))
        _CLASS_CACHE[key] = cached
    return cached[1]


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("postgres has no variant " + repr(variant))
    cls = _dialect_class(_load_core(repo_root))
    return cls(quoting=quoting)


def __getattr__(name):
    if name == "PostgresDialect":
        return _dialect_class(_load_core(None))
    raise AttributeError(name)
