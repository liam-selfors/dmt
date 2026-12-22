"""DuckDB dialect: DDL rendering, type mapping and catalog introspection."""

import copy
import importlib.util
import os
import re
import sys

_SIMPLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PHYS_TOKEN = re.compile(r'"(?:[^"]|"")*"|[A-Za-z_][A-Za-z0-9_]*|\d+|\s+|.', re.S)
_FIELD = re.compile(r'^("(?:[^"]|"")*"|\S+)\s+(.*)$', re.S)
_CAST = re.compile(r"cast\s*\(", re.I)
_AS = re.compile(r"\s+as\s+", re.I)
_VARCHAR_LEN = re.compile(r"\bVARCHAR\(\d+\)")
_CHAR = re.compile(r"char\(\d+\)")
_BINARY = re.compile(r"binary(\(\d+\))?")

_PHYS_ALIASES = {
    "TIMESTAMPTZ": "TIMESTAMP WITH TIME ZONE",
    "FLOAT4": "FLOAT",
    "REAL": "FLOAT",
    "FLOAT8": "DOUBLE",
    "INT": "INTEGER",
    "INT4": "INTEGER",
    "INT8": "BIGINT",
    "INT2": "SMALLINT",
    "BOOL": "BOOLEAN",
    "BYTEA": "BLOB",
    "NUMERIC": "DECIMAL",
}

_RENDER = {
    "float32": "FLOAT",
    "float64": "DOUBLE",
    "timestamp_tz": "TIMESTAMPTZ",
}

_LOGICAL = {
    "VARCHAR": "string",
    "BLOB": "binary",
    "DOUBLE": "float64",
    "FLOAT": "float32",
    "TIMESTAMP WITH TIME ZONE": "timestamp_tz",
    "HUGEINT": "decimal(38,0)",
    "UBIGINT": "decimal(20,0)",
    "UINTEGER": "bigint",
    "USMALLINT": "integer",
    "UTINYINT": "smallint",
    "TINYINT": "smallint",
}

_DEFAULT_KEYWORDS = {
    "current_timestamp": "current_timestamp",
    "now()": "current_timestamp",
    "current_date": "current_date",
    "true": "true",
    "false": "false",
}


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _dep_dir(repo_root, slug):
    d = os.path.join(repo_root or "", "gen", slug)
    if not (repo_root and os.path.isdir(d)):
        d = os.path.join(_tool_root(), "gen", slug)
    return d


def _load(repo_root, slug, name):
    d = _dep_dir(repo_root, slug)
    path = os.path.join(d, name + ".py")
    package = not os.path.isfile(path)
    if package:
        path = os.path.join(d, name, "__init__.py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path,
        submodule_search_locations=[os.path.dirname(path)] if package else None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------
# Text helpers
# --------------------------------------------------------------------------

def _scan(text, opens="(", closes=")"):
    """Yield (index, char, depth) for characters outside quoted text."""
    quote = None
    depth = 0
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
            continue
        if ch in closes:
            depth -= 1
        yield i, ch, depth
        if ch in opens:
            depth += 1


def _wrapped(text):
    closes = [i for i, ch, d in _scan(text) if ch == ")" and d == 0]
    return text.startswith("(") and closes[:1] == [len(text) - 1]


def _split_top(text, opens="(", closes=")"):
    cuts = [i for i, ch, d in _scan(text, opens, closes) if ch == "," and d == 0]
    bounds = [-1] + cuts + [len(text)]
    return [text[a + 1:b].strip() for a, b in zip(bounds, bounds[1:])]


def _unquote(token):
    if token.startswith('"'):
        return token[1:-1].replace('""', '"')
    return token


def _unwrap_default(text):
    text = text.strip()
    if _wrapped(text):
        return text[1:-1].strip()
    m = _CAST.match(text)
    if m and _wrapped(text[m.end() - 1:]):
        inner = text[m.end():-1]
        depths = {i: d for i, ch, d in _scan(inner)}
        ases = [a.start() for a in _AS.finditer(inner) if depths.get(a.start()) == 0]
        return inner[:(ases or [len(inner)])[-1]].strip()
    cuts = [i for i, ch, d in _scan(text)
            if ch == ":" and d == 0 and text[i + 1:i + 2] == ":"]
    if cuts:
        return text[:cuts[0]].strip()
    return text


# --------------------------------------------------------------------------
# Dialect class
# --------------------------------------------------------------------------

def _make_class(core):

    class DuckDBDialect(core.BaseDialect):

        name = "duckdb"
        variant = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "duckdb"
            self.variant = None
            self.capabilities = core.Capabilities(
                dialect="duckdb",
                modes={"primary_key": ["native"], "unique": ["native"],
                       "foreign_key": ["native"], "check": ["native"]},
                defaults={"primary_key": "native", "unique": "native",
                          "foreign_key": "test", "check": "native"},
                alter_add={"primary_key": True, "unique": True,
                           "foreign_key": False, "check": False},
                fk_actions=False,
                grants=False,
                constraint_names=False,
                drop_constraint=False,
                index_blocks_alter=True,
                max_identifier_length=255,
            )

        # ---- types -------------------------------------------------------

        def render_type(self, type_text):
            t = type_text.strip()
            low = t.lower()
            if _CHAR.fullmatch(low):
                return "VARCHAR" + t[4:]
            if _BINARY.fullmatch(low):
                return "BLOB"
            if low in _RENDER:
                return _RENDER[low]
            if low.startswith("array<"):
                return self.render_type(t[6:-1]) + "[]"
            if low.startswith("struct<"):
                fields = []
                for field in _split_top(t[7:-1], "(<", ")>"):
                    fname, _, ftype = field.partition(":")
                    fields.append(self.quote_identifier(fname.strip()) + " "
                                  + self.render_type(ftype))
                return "STRUCT(" + ", ".join(fields) + ")"
            return super().render_type(type_text)

        def normalize_physical(self, text):
            items = []
            stack = []
            field = False
            space = False
            for tok in _PHYS_TOKEN.findall(text):
                if tok.isspace():
                    space = True
                    continue
                if field and (tok.startswith('"') or _SIMPLE.match(tok)):
                    fname = _unquote(tok)
                    shown = fname if _SIMPLE.match(fname) else '"' + fname.replace('"', '""') + '"'
                    items.append(("field", shown, space))
                    field = False
                elif tok == "(":
                    struct = bool(items) and items[-1][:2] == ("word", "STRUCT")
                    stack.append(struct)
                    field = struct
                    items.append(("punct", tok, space))
                elif tok == ")":
                    stack[-1:] = []
                    field = False
                    items.append(("punct", tok, space))
                elif tok == ",":
                    field = stack[-1:] == [True]
                    items.append(("punct", tok, space))
                else:
                    up = tok.upper()
                    items.append(("word", _PHYS_ALIASES.get(up, up), space))
                space = False
            out = ""
            prev = "punct"
            for kind, piece, spaced in items:
                out += " " * (spaced and kind != "punct" and prev != "punct") + piece
                prev = kind
            return _VARCHAR_LEN.sub("VARCHAR", out)

        def logical_type(self, physical):
            t = self.normalize_physical(physical)
            if t.endswith("[]"):
                return "array<" + self.logical_type(t[:-2]) + ">"
            if t.startswith("STRUCT(") and t.endswith(")"):
                fields = []
                for field in _split_top(t[7:-1]):
                    m = _FIELD.match(field)
                    fields.append(_unquote(m.group(1)) + ":" + self.logical_type(m.group(2)))
                return "struct<" + ",".join(fields) + ">"
            if t in _LOGICAL:
                return _LOGICAL[t]
            return super().logical_type(t)

        # ---- defaults ----------------------------------------------------

        def normalize_default(self, raw):
            if raw is None:
                return None
            text = raw.strip()
            prev = None
            while text != prev:
                prev = text
                text = _unwrap_default(text)
            return _DEFAULT_KEYWORDS.get(text.lower(), text)

        # ---- identity via sequences --------------------------------------

        def _sequence(self, n, column_name):
            return (self.quote_identifier(n.schema) + "."
                    + self.quote_identifier(n.name + "_" + column_name + "_seq"))

        def _sequence_column(self, n, c):
            col = copy.copy(c)
            col.identity = False
            col.default = "nextval(" + self.string_literal(self._sequence(n, c.name)) + ")"
            return col

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            node = copy.copy(n)
            node.columns = [self._sequence_column(n, c) if c.identity else c
                            for c in n.columns]
            sequences = ["CREATE SEQUENCE IF NOT EXISTS " + self._sequence(n, c.name)
                         for c in n.columns if c.identity]
            return sequences + super().create_table(
                node, modes, foreign_keys=foreign_keys, indexes=indexes)

        def drop_table(self, n):
            return super().drop_table(n) + [
                "DROP SEQUENCE IF EXISTS " + self._sequence(n, c.name)
                for c in n.columns if c.identity]

        def add_column(self, n, c):
            if not c.identity:
                return super().add_column(n, c)
            if not c.nullable:
                raise core.UnsupportedOperation(
                    "add_column of a required identity column is not supported on duckdb")
            return (["CREATE SEQUENCE IF NOT EXISTS " + self._sequence(n, c.name)]
                    + super().add_column(n, self._sequence_column(n, c)))

        # ---- introspection -----------------------------------------------

        def introspection_queries(self, schemas, database=None):
            wanted = ("list_contains(["
                      + ", ".join(self.string_literal(s.lower()) for s in schemas)
                      + "]::VARCHAR[], lower(schema_name))")
            where = "database_name = current_database() AND " + wanted
            return {
                "tables": (
                    "SELECT schema_name AS table_schema, table_name, comment "
                    "FROM duckdb_tables() WHERE " + where + " AND NOT temporary "
                    "ORDER BY schema_name, table_name"),
                "columns": (
                    "SELECT schema_name AS table_schema, table_name, column_name, "
                    "column_index AS ordinal_position, data_type, is_nullable, "
                    "column_default, comment, FALSE AS is_identity "
                    "FROM duckdb_columns() WHERE " + where + " "
                    "AND table_oid IN (SELECT table_oid FROM duckdb_tables()) "
                    "ORDER BY schema_name, table_name, column_index"),
                "key_constraints": (
                    "SELECT schema_name AS table_schema, table_name, constraint_name, "
                    "constraint_type, constraint_column_names[k] AS column_name, "
                    "k AS ordinal_position, constraint_index AS constraint_id "
                    "FROM (SELECT *, UNNEST(range(1, len(constraint_column_names) + 1)) AS k "
                    "FROM duckdb_constraints() WHERE constraint_type IN ('PRIMARY KEY', 'UNIQUE') "
                    "AND " + where + ") c "
                    "ORDER BY table_schema, table_name, constraint_id, k"),
                "foreign_keys": (
                    "SELECT schema_name AS table_schema, table_name, constraint_name, "
                    "constraint_column_names[k] AS column_name, k AS ordinal_position, "
                    "schema_name AS ref_schema, referenced_table AS ref_table, "
                    "referenced_column_names[k] AS ref_column, "
                    "NULL::VARCHAR AS on_delete, NULL::VARCHAR AS on_update, "
                    "constraint_index AS constraint_id "
                    "FROM (SELECT *, UNNEST(range(1, len(constraint_column_names) + 1)) AS k "
                    "FROM duckdb_constraints() WHERE constraint_type = 'FOREIGN KEY' "
                    "AND " + where + ") c "
                    "ORDER BY table_schema, table_name, constraint_id, k"),
                "checks": (
                    "SELECT schema_name AS table_schema, table_name, constraint_name, "
                    "CASE WHEN expression LIKE '(%)' "
                    "THEN substr(expression, 2, length(expression) - 2) "
                    "ELSE expression END AS check_clause "
                    "FROM duckdb_constraints() WHERE constraint_type = 'CHECK' "
                    "AND " + where + " "
                    "ORDER BY schema_name, table_name, constraint_index"),
                "indexes": (
                    "SELECT schema_name AS table_schema, table_name, index_name, is_unique, "
                    "CASE WHEN starts_with(trim(cols[k]), '\"') "
                    "THEN replace(substr(trim(cols[k]), 2, length(trim(cols[k])) - 2), '\"\"', '\"') "
                    "ELSE trim(cols[k]) END AS column_name, k AS ordinal_position "
                    "FROM (SELECT *, UNNEST(range(1, len(cols) + 1)) AS k "
                    "FROM (SELECT schema_name, table_name, index_name, is_unique, "
                    "string_split(regexp_extract(sql, '\\(([^()]*)\\)[^()]*$', 1), ',') AS cols "
                    "FROM duckdb_indexes() WHERE " + where + ") i) x "
                    "ORDER BY table_schema, table_name, index_name, k"),
            }

        def build_catalog(self, rows):
            rows = dict(rows)
            rows["columns"] = [
                dict(r, column_default=None, is_identity=True)
                if (r.get("column_default") or "").startswith("nextval(") else r
                for r in rows.get("columns", [])]
            return super().build_catalog(rows)

    DuckDBDialect.__qualname__ = "DuckDBDialect"
    DuckDBDialect.__module__ = __name__
    return DuckDBDialect


_CLASSES = {}


def _dialect_class(repo_root=None):
    core = _load(repo_root, "dialect-core", "dialect_core")
    if core not in _CLASSES:
        _CLASSES[core] = _make_class(core)
    return _CLASSES[core]


def __getattr__(name):
    if name == "DuckDBDialect":
        return _dialect_class()
    raise AttributeError(name)


def dialect(variant=None, *, quoting=False, repo_root=None):
    """Return the DuckDB dialect."""
    if variant is not None:
        raise ValueError("duckdb has no variant %r" % (variant,))
    return _dialect_class(repo_root)(quoting=quoting)
