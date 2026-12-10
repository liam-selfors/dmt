"""DuckDB dialect for dmt (comp-dialect-duckdb)."""

import importlib.util
import os
import re
import sys


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _dep_file(repo_root, slug, module_name):
    directory = os.path.join(str(repo_root), "gen", slug) if repo_root is not None else None
    if directory is None or not os.path.isdir(directory):
        directory = os.path.join(_tool_root() or "", "gen", slug)
    flat = os.path.join(directory, module_name + ".py")
    if os.path.isfile(flat):
        return flat
    return os.path.join(directory, module_name, "__init__.py")


def _load_module(repo_root, slug, module_name):
    path = _dep_file(repo_root, slug, module_name)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_core(repo_root):
    return _load_module(repo_root, "dialect-core", "dialect_core")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _split_top(text):
    """Split on commas that are not nested inside (), <> or double quotes."""
    parts = []
    cur = []
    depth = 0
    quoted = False
    for ch in text:
        if ch == '"':
            quoted = not quoted
        elif not quoted and ch in "(<":
            depth += 1
        elif not quoted and ch in ")>":
            depth -= 1
        elif ch == "," and depth == 0 and not quoted:
            parts.append("".join(cur).strip())
            cur = []
            continue
        cur.append(ch)
    parts.append("".join(cur).strip())
    return parts


def _closes_at_end(text, open_index):
    """True when the parenthesis at open_index is closed by the last character."""
    depth = 0
    quoted_d = False
    quoted_s = False
    for i in range(open_index, len(text)):
        ch = text[i]
        if ch == '"' and not quoted_s:
            quoted_d = not quoted_d
        elif ch == "'" and not quoted_d:
            quoted_s = not quoted_s
        elif not quoted_d and not quoted_s:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return i == len(text) - 1
    return False


def _split_field(text):
    """Split a DuckDB struct field `name TYPE` (name possibly double-quoted)."""
    if text.startswith('"'):
        i = 1
        name = []
        while i < len(text):
            ch = text[i]
            if ch == '"':
                if i + 1 < len(text) and text[i + 1] == '"':
                    name.append('"')
                    i += 2
                    continue
                break
            name.append(ch)
            i += 1
        return "".join(name), text[i + 1:].strip()
    name, _, rest = text.partition(" ")
    return name, rest.strip()


_PHYSICAL_SYNONYMS = {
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

_SYNONYM_RE = re.compile(
    r'(?<![\w"])(' + "|".join(sorted(_PHYSICAL_SYNONYMS, key=len, reverse=True)) + r')(?![\w"])'
)
_VARCHAR_LEN_RE = re.compile(r'(?<![\w"])VARCHAR\(\d+\)')

_LOGICAL_SCALARS = {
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

_RENDER_SCALARS = {
    "float32": "FLOAT",
    "float64": "DOUBLE",
    "binary": "BLOB",
    "timestamp_tz": "TIMESTAMPTZ",
}

_CHAR_RE = re.compile(r"char\((\d+)\)", re.I)
_BINARY_N_RE = re.compile(r"binary\(\d+\)", re.I)

_CAST_FN_RE = re.compile(
    r"^CAST\((.*) AS [A-Za-z_][A-Za-z0-9_ ]*(\([0-9, ]*\))?(\[\])*\)$", re.I | re.S
)
_CAST_OP_RE = re.compile(r"^(.*)::[A-Za-z_][A-Za-z0-9_ ]*(\([0-9, ]*\))?(\[\])*$", re.S)

_DEFAULT_KEYWORDS = {
    "current_timestamp": "current_timestamp",
    "now()": "current_timestamp",
    "current_date": "current_date",
}

_CHECK_CLAUSE = (
    "CASE WHEN expression LIKE '(%)' "
    "THEN substr(expression, 2, length(expression) - 2) ELSE expression END"
)

_INDEX_COLS = r"string_split(regexp_extract(sql, '\(([^()]*)\)[^()]*$', 1), ',')"


def _capabilities(core):
    return core.Capabilities(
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


# ---------------------------------------------------------------------------
# Dialect class (built over the loaded dialect-core BaseDialect)
# ---------------------------------------------------------------------------

_CLASSES = {}


def _dialect_class(core):
    cls = _CLASSES.get(id(core))
    if cls is None:
        cls = _build_class(core)
        _CLASSES[id(core)] = cls
    globals()["DuckDBDialect"] = cls
    return cls


def _build_class(core):
    base = core.BaseDialect

    class DuckDBDialect(base):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "duckdb"
            self.variant = None
            self.capabilities = _capabilities(core)
            self._identity_node = None

        # -- types ---------------------------------------------------------

        def render_type(self, type_text):
            text = str(type_text).strip()
            low = text.lower()
            if low.startswith("array<") and text.endswith(">"):
                return self.render_type(text[6:-1]) + "[]"
            if low.startswith("struct<") and text.endswith(">"):
                fields = []
                for field in _split_top(text[7:-1]):
                    fname, _, ftype = field.partition(":")
                    fname = fname.strip().strip('"')
                    fields.append(self.quote_identifier(fname) + " " + self.render_type(ftype.strip()))
                return "STRUCT(" + ", ".join(fields) + ")"
            m = _CHAR_RE.fullmatch(low)
            if m:
                return "VARCHAR(" + m.group(1) + ")"
            if _BINARY_N_RE.fullmatch(low):
                return "BLOB"
            if low in _RENDER_SCALARS:
                return _RENDER_SCALARS[low]
            return super().render_type(text)

        def normalize_physical(self, text):
            norm = super().normalize_physical(text)
            norm = _VARCHAR_LEN_RE.sub("VARCHAR", norm)
            return _SYNONYM_RE.sub(lambda m: _PHYSICAL_SYNONYMS[m.group(1)], norm)

        def logical_type(self, physical):
            return self._logical(" ".join(str(physical).split()))

        def _logical(self, text):
            text = text.strip()
            if text.endswith("[]"):
                return "array<" + self._logical(text[:-2]) + ">"
            if text[:7].upper() == "STRUCT(" and _closes_at_end(text, 6):
                fields = []
                for field in _split_top(text[7:-1]):
                    fname, ftype = _split_field(field)
                    fields.append(fname + ":" + self._logical(ftype))
                return "struct<" + ",".join(fields) + ">"
            norm = self.normalize_physical(text)
            if norm in _LOGICAL_SCALARS:
                return _LOGICAL_SCALARS[norm]
            return super().logical_type(norm)

        # -- identity via sequences ----------------------------------------

        def _sequence(self, n, c):
            return (self.quote_identifier(_get(n, "schema")) + "."
                    + self.quote_identifier(f"{_get(n, 'name')}_{_get(c, 'name')}_seq"))

        def _identity_columns(self, n):
            return [c for c in (_get(n, "columns") or []) if _get(c, "identity")]

        def column_definition(self, c):
            if _get(c, "identity"):
                seq = self._sequence(self._identity_node, c)
                text = (self.quote_identifier(_get(c, "name")) + " "
                        + self.render_type(_get(c, "type"))
                        + " DEFAULT nextval(" + self.string_literal(seq) + ")")
                if not _get(c, "nullable"):
                    text += " NOT NULL"
                return text
            return super().column_definition(c)

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            self._identity_node = n
            try:
                statements = super().create_table(
                    n, modes, foreign_keys=foreign_keys, indexes=indexes)
            finally:
                self._identity_node = None
            sequences = ["CREATE SEQUENCE IF NOT EXISTS " + self._sequence(n, c)
                         for c in self._identity_columns(n)]
            return sequences + list(statements)

        def drop_table(self, n):
            return list(super().drop_table(n)) + [
                "DROP SEQUENCE IF EXISTS " + self._sequence(n, c)
                for c in self._identity_columns(n)
            ]

        # -- defaults ------------------------------------------------------

        def normalize_default(self, raw):
            if raw is None:
                return None
            text = str(raw).strip()
            previous = None
            while text != previous:
                previous = text
                if text.startswith("(") and _closes_at_end(text, 0):
                    text = text[1:-1].strip()
                m = _CAST_FN_RE.match(text) or _CAST_OP_RE.match(text)
                if m:
                    text = m.group(1).strip()
            keyword = _DEFAULT_KEYWORDS.get(text.lower())
            if keyword is not None:
                return keyword
            return super().normalize_default(text)

        # -- introspection -------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            in_list = ", ".join(self.string_literal(str(s).lower()) for s in schemas)
            where = f"lower(schema_name) IN ({in_list})"
            tables = (
                "SELECT schema_name AS table_schema, table_name, comment "
                f"FROM duckdb_tables() WHERE {where}"
            )
            columns = (
                "SELECT schema_name AS table_schema, table_name, column_name, "
                "column_index AS ordinal_position, data_type, is_nullable, "
                "column_default, comment, FALSE AS is_identity "
                f"FROM duckdb_columns() WHERE {where} "
                "AND table_oid IN (SELECT table_oid FROM duckdb_tables())"
            )
            key_constraints = (
                "SELECT table_schema, table_name, constraint_name, constraint_type, "
                "cols[pos] AS column_name, pos AS ordinal_position FROM ("
                "SELECT schema_name AS table_schema, table_name, constraint_name, "
                "constraint_type, constraint_column_names AS cols, "
                "unnest(generate_series(1, len(constraint_column_names))) AS pos "
                f"FROM duckdb_constraints() WHERE {where} "
                "AND constraint_type IN ('PRIMARY KEY', 'UNIQUE')) k"
            )
            foreign_keys = (
                "SELECT table_schema, table_name, constraint_name, "
                "cols[pos] AS column_name, pos AS ordinal_position, "
                "table_schema AS ref_schema, ref_table, refs[pos] AS ref_column, "
                "NULL AS on_delete, NULL AS on_update FROM ("
                "SELECT schema_name AS table_schema, table_name, constraint_name, "
                "constraint_column_names AS cols, referenced_table AS ref_table, "
                "referenced_column_names AS refs, "
                "unnest(generate_series(1, len(constraint_column_names))) AS pos "
                f"FROM duckdb_constraints() WHERE {where} "
                "AND constraint_type = 'FOREIGN KEY') f"
            )
            checks = (
                "SELECT schema_name AS table_schema, table_name, constraint_name, "
                f"{_CHECK_CLAUSE} AS check_clause "
                f"FROM duckdb_constraints() WHERE {where} "
                "AND constraint_type = 'CHECK'"
            )
            indexes = (
                "SELECT table_schema, table_name, index_name, is_unique, "
                "trim(trim(cols[pos]), '\"') AS column_name, pos AS ordinal_position "
                "FROM (SELECT table_schema, table_name, index_name, is_unique, cols, "
                "unnest(generate_series(1, len(cols))) AS pos FROM ("
                "SELECT schema_name AS table_schema, table_name, index_name, is_unique, "
                f"{_INDEX_COLS} AS cols "
                f"FROM duckdb_indexes() WHERE {where}) x) y"
            )
            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
            }

        def build_catalog(self, rows):
            catalog = super().build_catalog(rows)
            for node in (_get(catalog, "nodes") or {}).values():
                for column in _get(node, "columns") or []:
                    if str(_get(column, "default") or "").startswith("nextval("):
                        _set(column, "identity", True)
                        _set(column, "default", None)
            return catalog

    DuckDBDialect.__module__ = __name__
    return DuckDBDialect


def __getattr__(name):
    if name == "DuckDBDialect":
        return _dialect_class(_load_core(None))
    raise AttributeError(name)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError(f"the duckdb dialect has no variant {variant!r}")
    core = _load_core(repo_root)
    return _dialect_class(core)(quoting=quoting)
