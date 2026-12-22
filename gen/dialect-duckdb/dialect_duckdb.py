"""DuckDB dialect: DuckDB DDL, type mapping, sequence-backed identity and
catalog introspection over DuckDB's catalog functions."""

import copy
import importlib.util
import os
import re
import sys


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, module_name, repo_root):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    if os.path.isfile(flat):
        path = os.path.realpath(flat)
        locations = None
    else:
        path = os.path.realpath(os.path.join(base, module_name, "__init__.py"))
        locations = [os.path.dirname(path)]
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=locations)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _core(repo_root):
    return _load("dialect-core", "dialect_core", repo_root)


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def _close(s, i):
    """Index of the parenthesis closing the one at s[i], or -1."""
    depth = 0
    quote = None
    for j in range(i, len(s)):
        ch = s[j]
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return j
    return -1


def _split_top(s):
    """Split on commas not nested in brackets or quotes."""
    parts = []
    depth = 0
    quote = None
    cur = ""
    for ch in s:
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch in "(<[":
            depth += 1
        elif ch in ")>]":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
            continue
        cur += ch
    parts.append(cur.strip())
    return parts


_SIMPLE_TYPES = {
    "float32": "FLOAT",
    "float64": "DOUBLE",
    "binary": "BLOB",
    "timestamp_tz": "TIMESTAMPTZ",
}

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
_PHYS_RE = re.compile(
    r"\b(TIMESTAMPTZ|FLOAT4|REAL|FLOAT8|INT4|INT8|INT2|INT|BOOL|BYTEA|NUMERIC)\b")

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

_TYPE = r"[A-Za-z_][A-Za-z0-9_ ]*(?:\([^()]*\))?(?:\[\])*"
_CAST_RE = re.compile(r"CAST\s*\((.*)\s+AS\s+" + _TYPE + r"\s*\)", re.I | re.S)
_COLON_RE = re.compile(r"(.*?)\s*::\s*" + _TYPE, re.S)
_ARRAY_RE = re.compile(r"(.*\S)\s*\[\s*\]", re.S)
_STRUCT_RE = re.compile(r"STRUCT\s*\((.*)\)", re.I | re.S)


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
            low = t.lower()
            if low in _SIMPLE_TYPES:
                return _SIMPLE_TYPES[low]
            m = re.fullmatch(r"char\s*\(\s*(\d+)\s*\)", low)
            if m:
                return "VARCHAR(%s)" % m.group(1)
            if re.fullmatch(r"binary\s*\(\s*\d+\s*\)", low):
                return "BLOB"
            if low.startswith("array<") and low.endswith(">"):
                return self.render_type(t[6:-1]) + "[]"
            if low.startswith("struct<") and low.endswith(">"):
                fields = []
                for field in _split_top(t[7:-1]):
                    fname, ftype = field.split(":", 1)
                    fields.append("%s %s" % (self.quote_identifier(fname.strip()),
                                             self.render_type(ftype)))
                return "STRUCT(" + ", ".join(fields) + ")"
            return super().render_type(type_text)

        def normalize_physical(self, text):
            s = super().normalize_physical(text)
            s = re.sub(r"\bVARCHAR\(\d+\)", "VARCHAR", s)
            return _PHYS_RE.sub(lambda m: _PHYS_ALIASES[m.group(1)], s)

        def logical_type(self, physical):
            raw = physical.strip()
            m = _ARRAY_RE.fullmatch(raw)
            if m:
                return "array<" + self.logical_type(m.group(1)) + ">"
            m = _STRUCT_RE.fullmatch(raw)
            if m:
                fields = []
                for field in _split_top(m.group(1)):
                    if field.startswith('"'):
                        j = 1
                        name = ""
                        while True:
                            if field[j] == '"':
                                if field[j + 1:j + 2] == '"':
                                    name += '"'
                                    j += 2
                                    continue
                                break
                            name += field[j]
                            j += 1
                        rest = field[j + 1:]
                    else:
                        name, rest = field.split(None, 1)
                    fields.append("%s:%s" % (name, self.logical_type(rest)))
                return "struct<" + ",".join(fields) + ">"
            norm = self.normalize_physical(raw)
            if norm in _LOGICAL:
                return _LOGICAL[norm]
            return super().logical_type(physical)

        # -- defaults ------------------------------------------------------

        def normalize_default(self, raw):
            if raw is None:
                return None
            s = raw.strip()
            prev = None
            while s != prev:
                prev = s
                if s.startswith("(") and _close(s, 0) == len(s) - 1:
                    s = s[1:-1].strip()
                m = _CAST_RE.fullmatch(s)
                if m and _close(s, s.index("(")) == len(s) - 1:
                    s = m.group(1).strip()
                m = _COLON_RE.fullmatch(s)
                if m:
                    s = m.group(1).strip()
            low = s.lower()
            if re.fullmatch(r"current_timestamp(\(\))?|now\(\)", low):
                return "current_timestamp"
            if re.fullmatch(r"current_date(\(\))?", low):
                return "current_date"
            if low in ("true", "false"):
                return low
            return s

        # -- identity through sequences ------------------------------------

        def _sequence(self, n, column_name):
            return "%s.%s" % (self.quote_identifier(n.schema),
                              self.quote_identifier("%s_%s_seq" % (n.name, column_name)))

        def _create_sequence(self, n, c):
            return "CREATE SEQUENCE IF NOT EXISTS " + self._sequence(n, c.name)

        def _sequence_column(self, n, c):
            c2 = copy.copy(c)
            c2.identity = False
            c2.default = "nextval(%s)" % self.string_literal(self._sequence(n, c.name))
            return c2

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            n2 = copy.copy(n)
            n2.columns = [self._sequence_column(n, c) if c.identity else c
                          for c in n.columns]
            sequences = [self._create_sequence(n, c) for c in n.columns if c.identity]
            return sequences + super().create_table(
                n2, modes, foreign_keys=foreign_keys, indexes=indexes)

        def drop_table(self, n):
            return super().drop_table(n) + [
                "DROP SEQUENCE IF EXISTS " + self._sequence(n, c.name)
                for c in n.columns if c.identity]

        def add_column(self, n, c):
            if not c.identity:
                return super().add_column(n, c)
            c2 = self._sequence_column(n, c)
            c2.nullable = True
            out = [self._create_sequence(n, c)] + super().add_column(n, c2)
            if not c.nullable:
                out += self.alter_column_nullable(n, c)
            return out

        # -- introspection -------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            lit = self.string_literal
            in_schemas = "lower(schema_name) IN (%s)" % ", ".join(
                lit(s.lower()) for s in schemas)
            tables = (
                "SELECT schema_name AS table_schema, table_name, comment "
                "FROM duckdb_tables() WHERE " + in_schemas)
            columns = (
                "SELECT schema_name AS table_schema, table_name, column_name, "
                "column_index AS ordinal_position, data_type, is_nullable, "
                "column_default, comment, FALSE AS is_identity "
                "FROM duckdb_columns() WHERE " + in_schemas)
            key_constraints = (
                "SELECT schema_name AS table_schema, table_name, constraint_name, "
                "constraint_type, constraint_index AS constraint_id, "
                "unnest(constraint_column_names) AS column_name, "
                "unnest(range(1, len(constraint_column_names) + 1)) AS ordinal_position "
                "FROM duckdb_constraints() WHERE constraint_type IN (%s, %s) AND %s"
                % (lit("PRIMARY KEY"), lit("UNIQUE"), in_schemas))
            foreign_keys = (
                "SELECT schema_name AS table_schema, table_name, constraint_name, "
                "constraint_index AS constraint_id, "
                "unnest(constraint_column_names) AS column_name, "
                "unnest(range(1, len(constraint_column_names) + 1)) AS ordinal_position, "
                "schema_name AS ref_schema, referenced_table AS ref_table, "
                "unnest(referenced_column_names) AS ref_column, "
                "%s AS on_delete, %s AS on_update "
                "FROM duckdb_constraints() WHERE constraint_type = %s AND %s"
                % (lit("NO ACTION"), lit("NO ACTION"), lit("FOREIGN KEY"), in_schemas))
            checks = (
                "SELECT schema_name AS table_schema, table_name, constraint_name, "
                "CASE WHEN expression LIKE %s "
                "THEN substr(expression, 2, length(expression) - 2) "
                "ELSE expression END AS check_clause "
                "FROM duckdb_constraints() WHERE constraint_type = %s AND %s"
                % (lit("(%)"), lit("CHECK"), in_schemas))
            indexes = (
                "SELECT table_schema, table_name, index_name, is_unique, "
                "trim(replace(col, %s, %s)) AS column_name, ordinal_position "
                "FROM (SELECT table_schema, table_name, index_name, is_unique, "
                "unnest(cols) AS col, unnest(range(1, len(cols) + 1)) AS ordinal_position "
                "FROM (SELECT schema_name AS table_schema, table_name, index_name, "
                "is_unique, string_split(regexp_extract(sql, %s, 1), %s) AS cols "
                "FROM duckdb_indexes() WHERE %s) d) u"
                % (lit('"'), lit(""), lit(r"\(([^()]*)\)[^()]*$"), lit(","), in_schemas))
            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
            }

        def build_catalog(self, rows):
            rows = dict(rows)
            if "columns" in rows:
                rows["columns"] = [
                    dict(r, is_identity=True, column_default=None)
                    if str(r.get("column_default") or "").startswith("nextval(")
                    else r
                    for r in rows["columns"]]
            return super().build_catalog(rows)

    _CLASSES[base] = DuckDBDialect
    return DuckDBDialect


DuckDBDialect = _dialect_class(_core(None))


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("duckdb has no variant %r" % (variant,))
    return _dialect_class(_core(repo_root))(quoting=quoting)
