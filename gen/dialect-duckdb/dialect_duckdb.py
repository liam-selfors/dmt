"""DuckDB dialect: DuckDB DDL, type mapping, sequence-backed identity and
catalog introspection over DuckDB's catalog functions."""

import copy
import importlib.util
import os
import re
import sys

_CORE_SLUG = "dialect-core"
_CORE_MODULE = "dialect_core"

_CLASSES = {}

_RENDER_SIMPLE = {
    "float32": "FLOAT",
    "float64": "DOUBLE",
    "binary": "BLOB",
    "timestamp_tz": "TIMESTAMPTZ",
}

_PHYSICAL_ALIASES = {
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

_PHYSICAL_ALIAS_RE = re.compile(
    r"\b(TIMESTAMPTZ|FLOAT4|REAL|FLOAT8|INT|INT4|INT8|INT2|BOOL|BYTEA|NUMERIC)\b"
)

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
    "now()": "current_timestamp",
    "current_timestamp": "current_timestamp",
    "current_date": "current_date",
}

_CAST_TYPE = r"\s*[A-Za-z_][A-Za-z0-9_ ]*(\([^()]*\))?\s*"

_INDEX_COLUMNS_RE = r"'\(([^()]*)\)[^()]*$'"


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(here) != "gen":
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent
    return os.path.dirname(here)


def _load_core(repo_root):
    base = os.path.join(repo_root, "gen", _CORE_SLUG) if repo_root is not None else ""
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", _CORE_SLUG)
    package_init = os.path.join(base, _CORE_MODULE, "__init__.py")
    path = package_init if os.path.isfile(package_init) else os.path.join(base, _CORE_MODULE + ".py")
    existing = sys.modules.get(_CORE_MODULE)
    existing_file = getattr(existing, "__file__", None) or ""
    if existing is not None and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(_CORE_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_CORE_MODULE] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------
# Text helpers
# --------------------------------------------------------------------------

def _close(text, start):
    """Index of the parenthesis closing the one at `start`, outside string
    literals; -1 when it is never closed."""
    depth = 0
    quote = False
    for i in range(start, len(text)):
        ch = text[i]
        if quote:
            quote = ch != "'"
        elif ch == "'":
            quote = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
    return -1


def _top(text):
    """Positions of characters at parenthesis depth 0, outside literals."""
    depth = 0
    quote = False
    for i, ch in enumerate(text):
        if quote:
            quote = ch != "'"
        elif ch == "'":
            quote = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0:
            yield i


def _unwrap(text):
    if text.startswith("(") and _close(text, 0) == len(text) - 1:
        return text[1:-1].strip()
    m = re.match(r"(?i)cast\s*\(", text)
    if m and _close(text, m.end() - 1) == len(text) - 1:
        inner = text[m.end():-1]
        cuts = [i for i in _top(inner) if re.match(r"(?i)\s+as\s", inner[i:])]
        return inner[:cuts[-1]].strip()
    cuts = [i for i in _top(text) if text.startswith("::", i)]
    if cuts and re.fullmatch(_CAST_TYPE, text[cuts[-1] + 2:]):
        return text[:cuts[-1]].strip()
    return text


def _split_top(text):
    """Split on commas outside (), <> and double-quoted names."""
    parts = []
    depth = 0
    quote = False
    start = 0
    for i, ch in enumerate(text):
        if ch == '"':
            quote = not quote
        elif quote:
            continue
        elif ch in "(<":
            depth += 1
        elif ch in ")>":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def _struct_field(part):
    part = part.strip()
    m = re.match(r'"((?:[^"]|"")*)"\s*(.*)$', part, re.S)
    if m:
        return m.group(1).replace('""', '"'), m.group(2)
    name, _, typ = part.partition(" ")
    return name, typ


def _normalize_segment(segment):
    segment = re.sub(r"\bVARCHAR\(\d+\)", "VARCHAR", segment)
    return _PHYSICAL_ALIAS_RE.sub(lambda m: _PHYSICAL_ALIASES[m.group(1)], segment)


def _unquote_simple(segment):
    inner = segment[1:-1]
    return inner if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", inner) else segment


# --------------------------------------------------------------------------
# The dialect class
# --------------------------------------------------------------------------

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


def _make_class(core):
    class DuckDBDialect(core.BaseDialect):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "duckdb"
            self.variant = None
            self.capabilities = _capabilities(core)
            self._rebuild_ctx = None

        # ---------------------------------------------------------- types

        def render_type(self, type_text):
            t = type_text.strip()
            low = t.lower()
            if low.startswith("array<") and low.endswith(">"):
                return self.render_type(t[6:-1]) + "[]"
            if low.startswith("struct<") and low.endswith(">"):
                fields = []
                for part in _split_top(t[7:-1]):
                    name, _, sub = part.partition(":")
                    fields.append(self.quote_identifier(name.strip()) + " " + self.render_type(sub))
                return "STRUCT(" + ", ".join(fields) + ")"
            if low in _RENDER_SIMPLE:
                return _RENDER_SIMPLE[low]
            m = re.fullmatch(r"char\s*\(\s*(\d+)\s*\)", low)
            if m:
                return "VARCHAR(%s)" % m.group(1)
            if re.fullmatch(r"binary\s*\(\s*\d+\s*\)", low):
                return "BLOB"
            return super().render_type(t)

        def normalize_physical(self, text):
            t = super().normalize_physical(text)
            parts = re.split(r'("(?:[^"]|"")*")', t)
            return "".join(
                _unquote_simple(p) if i % 2 else _normalize_segment(p)
                for i, p in enumerate(parts)
            )

        def logical_type(self, physical):
            t = " ".join(str(physical).split())
            if t.endswith("[]"):
                return "array<%s>" % self.logical_type(t[:-2])
            m = re.fullmatch(r"(?is)STRUCT\s*\((.*)\)", t)
            if m:
                fields = []
                for part in _split_top(m.group(1)):
                    name, typ = _struct_field(part)
                    fields.append("%s:%s" % (name, self.logical_type(typ)))
                return "struct<%s>" % ",".join(fields)
            normalized = self.normalize_physical(t)
            if normalized in _LOGICAL:
                return _LOGICAL[normalized]
            return super().logical_type(normalized)

        # ------------------------------------------------------- defaults

        def normalize_default(self, raw):
            if raw is None:
                return None
            text = str(raw).strip()
            while True:
                unwrapped = _unwrap(text)
                if unwrapped == text:
                    break
                text = unwrapped
            return _DEFAULT_KEYWORDS.get(text.lower(), text)

        def validate_physical(self, options):
            return ["unknown physical option %s" % k for k in options]

        # ------------------------------------------------------ sequences

        def _seq(self, schema, table, column):
            return (self.quote_identifier(schema) + "."
                    + self.quote_identifier("%s_%s_seq" % (table, column)))

        def _drop_seq(self, schema, table, column):
            return "DROP SEQUENCE IF EXISTS " + self._seq(schema, table, column)

        def _nextval_column(self, c, seq):
            col = copy.copy(c)
            col.identity = False
            col.default = "nextval(" + self.string_literal(seq) + ")"
            return col

        def _sequenced(self, n, table):
            node = copy.copy(n)
            node.columns = []
            statements = []
            for c in n.columns:
                if c.identity:
                    seq = self._seq(n.schema, table, c.name)
                    statements.append("CREATE SEQUENCE IF NOT EXISTS " + seq)
                    c = self._nextval_column(c, seq)
                node.columns.append(c)
            return node, statements

        # ------------------------------------------------------ renderers

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            ctx = self._rebuild_ctx
            if ctx is not None:
                ctx["tmp"] = n
                node, statements = self._sequenced(n, ctx["new"].name)
                return statements + super().create_table(
                    node, modes, foreign_keys=True, indexes=indexes)
            node, statements = self._sequenced(n, n.name)
            return statements + super().create_table(
                node, modes, foreign_keys=foreign_keys, indexes=indexes)

        def drop_table(self, n):
            ctx = self._rebuild_ctx
            if ctx is None:
                return super().drop_table(n) + [
                    self._drop_seq(n.schema, n.name, c.name) for c in n.columns if c.identity
                ]
            new = ctx["new"]
            tmp_relation = self.relation(ctx["tmp"])
            kept = [c.name for c in new.columns if c.identity]
            advance = [
                "SELECT nextval(%s) FROM range((SELECT coalesce(max(%s), 0) FROM %s) - "
                "(SELECT coalesce(last_value, 0) FROM duckdb_sequences() WHERE schema_name = %s "
                "AND sequence_name = %s))" % (
                    self.string_literal(self._seq(new.schema, new.name, name)),
                    self.quote_identifier(name),
                    tmp_relation,
                    self.string_literal(new.schema),
                    self.string_literal("%s_%s_seq" % (new.name, name)),
                )
                for name in kept
            ]
            dropped = [
                self._drop_seq(n.schema, n.name, c.name)
                for c in n.columns if c.identity and c.name not in kept
            ]
            legacy = [self._drop_seq(new.schema, new.name + "__dmt_new", name) for name in kept]
            return advance + super().drop_table(n) + dropped + legacy

        def add_column(self, n, c):
            if not c.identity:
                return super().add_column(n, c)
            if not c.nullable:
                raise core.UnsupportedOperation(
                    "add_column of a required identity column is not supported on duckdb")
            seq = self._seq(n.schema, n.name, c.name)
            return ["CREATE SEQUENCE IF NOT EXISTS " + seq] + super().add_column(
                n, self._nextval_column(c, seq))

        def drop_column(self, n, name):
            return super().drop_column(n, name) + [self._drop_seq(n.schema, n.name, name)]

        def rebuild_table(self, old, new, modes):
            mode_map = getattr(modes, "modes", modes)
            for fk in new.foreign_keys:
                if fk.ref_unique_id == new.unique_id and mode_map.get(fk.name) == "native":
                    raise core.UnsupportedOperation(
                        "the foreign key %s references its own table, and DuckDB can't keep "
                        "such a key through a rebuild; set its enforcement to test" % fk.name)
            self._rebuild_ctx = {"new": new}
            try:
                return super().rebuild_table(old, new, modes)
            finally:
                self._rebuild_ctx = None

        # -------------------------------------------------- introspection

        def introspection_queries(self, schemas, database=None):
            where = "lower(schema_name) IN (%s)" % ", ".join(
                self.string_literal(s.lower()) for s in schemas)
            return {
                "tables": (
                    "SELECT schema_name AS table_schema, table_name, comment "
                    "FROM duckdb_tables() WHERE %s ORDER BY schema_name, table_name" % where
                ),
                "columns": (
                    "SELECT schema_name AS table_schema, table_name, column_name, "
                    "column_index AS ordinal_position, data_type, is_nullable, column_default, "
                    "comment, FALSE AS is_identity FROM duckdb_columns() WHERE %s "
                    "AND table_oid IN (SELECT table_oid FROM duckdb_tables()) "
                    "ORDER BY schema_name, table_name, column_index" % where
                ),
                "key_constraints": (
                    "SELECT schema_name AS table_schema, table_name, constraint_name, "
                    "constraint_type, unnest(constraint_column_names) AS column_name, "
                    "unnest(range(1, len(constraint_column_names) + 1)) AS ordinal_position, "
                    "constraint_index AS constraint_id FROM duckdb_constraints() "
                    "WHERE constraint_type IN ('PRIMARY KEY', 'UNIQUE') AND %s" % where
                ),
                "foreign_keys": (
                    "SELECT schema_name AS table_schema, table_name, constraint_name, "
                    "unnest(constraint_column_names) AS column_name, "
                    "unnest(range(1, len(constraint_column_names) + 1)) AS ordinal_position, "
                    "schema_name AS ref_schema, referenced_table AS ref_table, "
                    "unnest(referenced_column_names) AS ref_column, NULL AS on_delete, "
                    "NULL AS on_update, constraint_index AS constraint_id "
                    "FROM duckdb_constraints() WHERE constraint_type = 'FOREIGN KEY' AND %s" % where
                ),
                "checks": (
                    "SELECT schema_name AS table_schema, table_name, constraint_name, "
                    "CASE WHEN starts_with(expression, '(') AND ends_with(expression, ')') "
                    "THEN substr(expression, 2, length(expression) - 2) ELSE expression END "
                    "AS check_clause FROM duckdb_constraints() "
                    "WHERE constraint_type = 'CHECK' AND %s" % where
                ),
                "indexes": (
                    "SELECT table_schema, table_name, index_name, is_unique, "
                    "replace(trim(column_name), '\"', '') AS column_name, ordinal_position "
                    "FROM (SELECT table_schema, table_name, index_name, is_unique, "
                    "unnest(cols) AS column_name, unnest(range(1, len(cols) + 1)) AS ordinal_position "
                    "FROM (SELECT schema_name AS table_schema, table_name, index_name, is_unique, "
                    "string_split(regexp_extract(sql, %s, 1), ',') AS cols "
                    "FROM duckdb_indexes() WHERE %s) dmt_i) dmt_j" % (_INDEX_COLUMNS_RE, where)
                ),
            }

        def build_catalog(self, rows):
            rows = dict(rows)
            columns = []
            for r in rows.get("columns", []):
                if str(r.get("column_default") or "").startswith("nextval("):
                    r = dict(r, is_identity=True, column_default=None)
                columns.append(r)
            rows["columns"] = columns
            return super().build_catalog(rows)

    return DuckDBDialect


def _class_for(core):
    if core not in _CLASSES:
        _CLASSES[core] = _make_class(core)
    return _CLASSES[core]


def __getattr__(name):
    if name == "DuckDBDialect":
        return _class_for(_load_core(None))
    raise AttributeError(name)


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("the duckdb dialect has no variant %r" % (variant,))
    return _class_for(_load_core(repo_root))(quoting=quoting)
