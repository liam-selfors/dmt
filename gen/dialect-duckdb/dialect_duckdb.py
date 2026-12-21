"""DuckDB dialect: DuckDB DDL, type mapping, sequence-backed identity and
catalog introspection over DuckDB's catalog functions."""

import copy
import dataclasses
import importlib.util
import os
import re
import sys


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return p
        p = parent


def _load(slug, modname, repo_root):
    d = os.path.join(repo_root, "gen", slug) if repo_root else None
    if d is None or not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(d, modname + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(d, modname, "__init__.py")
        locations = [os.path.dirname(path)]
    existing = sys.modules.get(modname)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=locations)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_core(repo_root):
    return _load("dialect-core", "dialect_core", repo_root)


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def _top_level(text):
    """Yield (index, char, depth) for characters outside quotes; depth is
    the parenthesis depth after the character."""
    depth = 0
    quote = None
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        yield i, ch, depth


def _first_close(text):
    for i, ch, depth in _top_level(text):
        if ch == ")" and depth == 0:
            return i
    return None


def _split_commas(text):
    parts = []
    start = 0
    for i, ch, depth in _top_level(text):
        if ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def _split_angle(text):
    parts = []
    start = 0
    depth = 0
    for i, ch in enumerate(text):
        if ch in "<(":
            depth += 1
        elif ch in ">)":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


_CAST_TYPE = re.compile(r"\s*[A-Za-z_][A-Za-z0-9_ ]*(\([^()]*\))?(\[\])*\s*")
_AS = re.compile(r"\s+AS\s", re.I)
_NOW = re.compile(
    r"now\(\s*\)|get_current_timestamp\(\s*\)|current_timestamp(\(\s*\))?")


def _strip_default(text):
    while True:
        t = text.strip()
        if t.startswith("(") and _first_close(t) == len(t) - 1:
            text = t[1:-1]
            continue
        if t[:5].upper() == "CAST(" and _first_close(t) == len(t) - 1:
            inner = t[5:-1]
            positions = [i for i, ch, depth in _top_level(inner)
                         if depth == 0 and _AS.match(inner, i)]
            text = inner[:positions[-1]]
            continue
        casts = [i for i, ch, depth in _top_level(t)
                 if ch == ":" and depth == 0 and t[i + 1:i + 2] == ":"]
        if casts and _CAST_TYPE.fullmatch(t[casts[-1] + 2:]):
            text = t[:casts[-1]]
            continue
        return t


def _unquote_field(f):
    f = f.strip()
    if f.startswith('"'):
        i = 1
        while True:
            if f[i] == '"':
                if f[i + 1:i + 2] == '"':
                    i += 2
                    continue
                break
            i += 1
        return f[1:i].replace('""', '"'), f[i + 1:]
    name, ft = f.split(None, 1)
    return name, ft


_SIMPLE_TYPES = {
    "float32": "FLOAT",
    "float64": "DOUBLE",
    "timestamp_tz": "TIMESTAMPTZ",
}

_PHYSICAL_SUBS = [
    (re.compile(r"\bVARCHAR\(\d+\)"), "VARCHAR"),
    (re.compile(r"\bTIMESTAMPTZ\b"), "TIMESTAMP WITH TIME ZONE"),
    (re.compile(r"\b(FLOAT4|REAL)\b"), "FLOAT"),
    (re.compile(r"\bFLOAT8\b"), "DOUBLE"),
    (re.compile(r"\b(INT|INT4)\b"), "INTEGER"),
    (re.compile(r"\bINT8\b"), "BIGINT"),
    (re.compile(r"\bINT2\b"), "SMALLINT"),
    (re.compile(r"\bBOOL\b"), "BOOLEAN"),
    (re.compile(r"\bBYTEA\b"), "BLOB"),
    (re.compile(r"\bNUMERIC\b"), "DECIMAL"),
]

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


# ---------------------------------------------------------------------------
# Dialect class
# ---------------------------------------------------------------------------

_CLASSES = {}


def _dialect_class(core):
    base = core.BaseDialect
    if base in _CLASSES:
        return _CLASSES[base]

    class DuckDBDialect(base):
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

        # -- types ---------------------------------------------------------

        def render_type(self, type_text):
            t = type_text.strip()
            if t.startswith("array<") and t.endswith(">"):
                return self.render_type(t[6:-1]) + "[]"
            if t.startswith("struct<") and t.endswith(">"):
                fields = []
                for f in _split_angle(t[7:-1]):
                    name, _, ft = f.partition(":")
                    fields.append(self.quote_identifier(name.strip()) + " "
                                  + self.render_type(ft))
                return "STRUCT(" + ", ".join(fields) + ")"
            m = re.fullmatch(r"char\((\d+)\)", t)
            if m:
                return "VARCHAR(" + m.group(1) + ")"
            if re.fullmatch(r"binary(\(\d+\))?", t):
                return "BLOB"
            if t in _SIMPLE_TYPES:
                return _SIMPLE_TYPES[t]
            return super().render_type(type_text)

        def normalize_physical(self, text):
            t = super().normalize_physical(text)
            for pattern, repl in _PHYSICAL_SUBS:
                t = pattern.sub(repl, t)
            return t

        def logical_type(self, physical):
            raw = physical.strip()
            if raw.endswith("[]"):
                return "array<" + self.logical_type(raw[:-2]) + ">"
            m = re.fullmatch(r"STRUCT\s*\((.*)\)", raw, re.I | re.S)
            if m:
                fields = []
                for f in _split_commas(m.group(1)):
                    name, ft = _unquote_field(f)
                    fields.append(name + ":" + self.logical_type(ft))
                return "struct<" + ",".join(fields) + ">"
            t = self.normalize_physical(raw)
            if t in _LOGICAL:
                return _LOGICAL[t]
            return super().logical_type(physical)

        # -- defaults ------------------------------------------------------

        def normalize_default(self, raw):
            if raw is None:
                return None
            t = _strip_default(raw)
            low = t.lower()
            if _NOW.fullmatch(low):
                return "current_timestamp"
            if low == "current_date":
                return "current_date"
            return super().normalize_default(t)

        # -- identity via sequences ---------------------------------------

        def _sequence(self, n, c):
            return (self.quote_identifier(n.schema) + "."
                    + self.quote_identifier(n.name + "_" + c.name + "_seq"))

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            sequences = []
            columns = []
            for c in n.columns:
                if c.identity:
                    seq = self._sequence(n, c)
                    sequences.append("CREATE SEQUENCE IF NOT EXISTS " + seq)
                    c = dataclasses.replace(
                        c, identity=False,
                        default="nextval(" + self.string_literal(seq) + ")")
                columns.append(c)
            node = copy.copy(n)
            node.columns = columns
            return sequences + super().create_table(
                node, modes, foreign_keys=foreign_keys, indexes=indexes)

        def drop_table(self, n):
            return super().drop_table(n) + [
                "DROP SEQUENCE IF EXISTS " + self._sequence(n, c)
                for c in n.columns if c.identity]

        # -- introspection -------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
            where = "lower(schema_name) IN (" + in_list + ")"
            tables = (
                "SELECT schema_name AS table_schema, table_name, comment "
                "FROM duckdb_tables() WHERE " + where)
            columns = (
                "SELECT schema_name AS table_schema, table_name, column_name, "
                "column_index AS ordinal_position, data_type, is_nullable, "
                "column_default, comment, FALSE AS is_identity "
                "FROM duckdb_columns() WHERE " + where)
            key_constraints = (
                "SELECT table_schema, table_name, constraint_name, "
                "constraint_type, cols[ordinal_position] AS column_name, "
                "ordinal_position, constraint_id FROM ("
                "SELECT schema_name AS table_schema, table_name, "
                "constraint_name, constraint_type, "
                "constraint_column_names AS cols, "
                "constraint_index AS constraint_id, "
                "unnest(generate_series(1, len(constraint_column_names))) "
                "AS ordinal_position FROM duckdb_constraints() "
                "WHERE constraint_type IN ('PRIMARY KEY', 'UNIQUE') AND "
                + where + ") AS k")
            foreign_keys = (
                "SELECT table_schema, table_name, constraint_name, "
                "cols[ordinal_position] AS column_name, ordinal_position, "
                "table_schema AS ref_schema, ref_table, "
                "ref_cols[ordinal_position] AS ref_column, "
                "NULL AS on_delete, NULL AS on_update, constraint_id FROM ("
                "SELECT schema_name AS table_schema, table_name, "
                "constraint_name, constraint_column_names AS cols, "
                "referenced_table AS ref_table, "
                "referenced_column_names AS ref_cols, "
                "constraint_index AS constraint_id, "
                "unnest(generate_series(1, len(constraint_column_names))) "
                "AS ordinal_position FROM duckdb_constraints() "
                "WHERE constraint_type = 'FOREIGN KEY' AND "
                + where + ") AS f")
            checks = (
                "SELECT schema_name AS table_schema, table_name, "
                "constraint_name, "
                "substr(expression, 2, length(expression) - 2) AS check_clause "
                "FROM duckdb_constraints() WHERE constraint_type = 'CHECK' AND "
                + where)
            indexes = (
                "SELECT table_schema, table_name, index_name, is_unique, "
                "trim(cols[ordinal_position], ' \"') AS column_name, "
                "ordinal_position FROM ("
                "SELECT *, unnest(generate_series(1, len(cols))) "
                "AS ordinal_position FROM ("
                "SELECT schema_name AS table_schema, table_name, index_name, "
                "is_unique, string_split(regexp_extract(sql, "
                "'\\(([^()]*)\\)[^()]*$', 1), ',') AS cols "
                "FROM duckdb_indexes() WHERE " + where + ") AS i0) AS i1")
            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
            }

        def build_catalog(self, rows):
            manifest = super().build_catalog(rows)
            for node in _get(manifest, "nodes").values():
                for c in _get(node, "columns"):
                    if (_get(c, "default") or "").startswith("nextval("):
                        _set(c, "identity", True)
                        _set(c, "default", None)
            return manifest

    _CLASSES[base] = DuckDBDialect
    return DuckDBDialect


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("duckdb has no variant " + repr(variant))
    return _dialect_class(_load_core(repo_root))(quoting=quoting)


def __getattr__(name):
    if name == "DuckDBDialect":
        return _dialect_class(_load_core(None))
    raise AttributeError(name)
