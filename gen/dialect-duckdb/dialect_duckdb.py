"""DuckDB dialect: DuckDB DDL, type mapping, sequence-backed identity and
catalog introspection over DuckDB's catalog functions."""

import copy
import importlib.util
import os
import re
import sys

_MODULE_NAME = "dialect_core"
_SLUG = "dialect-core"


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_core(repo_root):
    base = None
    if repo_root is not None:
        base = os.path.join(repo_root, "gen", _SLUG)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", _SLUG)
    path = os.path.join(base, _MODULE_NAME + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, _MODULE_NAME, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(_MODULE_NAME)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        _MODULE_NAME, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


def _split_top(text):
    parts = []
    depth = 0
    start = 0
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


def _struct_field(text):
    if text.startswith('"'):
        name = []
        i = 1
        while True:
            if text[i] == '"':
                if text[i + 1:i + 2] == '"':
                    name.append('"')
                    i += 2
                    continue
                break
            name.append(text[i])
            i += 1
        return "".join(name), text[i + 1:].strip()
    name, rest = text.split(None, 1)
    return name, rest.strip()


def _wrapped(text):
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth = 0
    quote = False
    for i, ch in enumerate(text):
        if ch == "'":
            quote = not quote
        elif not quote:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i < len(text) - 1:
                    return False
    return True


_RENDER = {
    "float32": "FLOAT",
    "float64": "DOUBLE",
    "timestamp_tz": "TIMESTAMPTZ",
}

_PHYSICAL = [
    (r"\bTIMESTAMPTZ\b", "TIMESTAMP WITH TIME ZONE"),
    (r"\b(FLOAT4|REAL)\b", "FLOAT"),
    (r"\bFLOAT8\b", "DOUBLE"),
    (r"\bINT4?\b", "INTEGER"),
    (r"\bINT8\b", "BIGINT"),
    (r"\bINT2\b", "SMALLINT"),
    (r"\bBOOL\b", "BOOLEAN"),
    (r"\bBYTEA\b", "BLOB"),
    (r"\bNUMERIC\b", "DECIMAL"),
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

_CAST = re.compile(r"CAST\((.*) AS [A-Za-z_][A-Za-z0-9_ ]*(\([0-9, ]*\))?\)",
                   re.IGNORECASE | re.DOTALL)
_COLON_CAST = re.compile(r"(.*)::[A-Za-z_][A-Za-z0-9_ ]*(\([0-9, ]*\))?(\[\])?",
                         re.DOTALL)

_INDEX_COLUMNS = "string_split(regexp_extract(i.sql, '[(](.*)[)]', 1), ',')"


class _DuckDBMixin:
    def __init__(self, *, quoting=False):
        super().__init__(quoting=quoting)
        self.name = "duckdb"
        self.variant = None
        self.capabilities = self._core.Capabilities(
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

    # -- types -------------------------------------------------------------

    def render_type(self, type_text):
        t = type_text.strip()
        if t == "geography":
            raise self._core.UnsupportedOperation(
                "duckdb does not support type geography")
        m = re.fullmatch(r"char\((\d+)\)", t)
        if m:
            return "VARCHAR(" + m.group(1) + ")"
        if re.fullmatch(r"binary(\(\d+\))?", t):
            return "BLOB"
        if t in _RENDER:
            return _RENDER[t]
        if t.startswith("array<") and t.endswith(">"):
            return self.render_type(t[len("array<"):-1]) + "[]"
        if t.startswith("struct<") and t.endswith(">"):
            fields = []
            for field in _split_top(t[len("struct<"):-1]):
                name, ftype = field.split(":", 1)
                fields.append(self.quote_identifier(name.strip()) + " "
                              + self.render_type(ftype.strip()))
            return "STRUCT(" + ", ".join(fields) + ")"
        return super().render_type(t)

    def normalize_physical(self, text):
        text = re.sub(r"\bVARCHAR\(\d+\)", "VARCHAR",
                      super().normalize_physical(text))
        for pattern, replacement in _PHYSICAL:
            text = re.sub(pattern, replacement, text)
        return text

    def logical_type(self, physical):
        raw = physical.strip()
        norm = self.normalize_physical(raw)
        if norm.endswith("[]"):
            return "array<" + self.logical_type(raw[:raw.rindex("[")]) + ">"
        if norm.startswith("STRUCT("):
            inner = raw[raw.index("(") + 1:raw.rindex(")")]
            fields = []
            for field in _split_top(inner):
                name, ftype = _struct_field(field.strip())
                fields.append(name + ":" + self.logical_type(ftype))
            return "struct<" + ",".join(fields) + ">"
        if norm in _LOGICAL:
            return _LOGICAL[norm]
        return super().logical_type(raw)

    # -- defaults ----------------------------------------------------------

    def normalize_default(self, raw):
        if raw is None:
            return None
        text = raw.strip()
        prev = None
        while text != prev:
            prev = text
            if _wrapped(text):
                text = text[1:-1].strip()
            m = _CAST.fullmatch(text) or _COLON_CAST.fullmatch(text)
            if m:
                text = m.group(1).strip()
        if text.lower() == "now()":
            return "current_timestamp"
        return super().normalize_default(text)

    def validate_physical(self, options):
        return ["unknown physical option " + str(k) for k in options]

    # -- identity via sequences ----------------------------------------------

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
                c = copy.copy(c)
                c.identity = False
                c.default = "nextval(" + self.string_literal(seq) + ")"
            columns.append(c)
        node = copy.copy(n)
        node.columns = columns
        return sequences + super().create_table(
            node, modes, foreign_keys=foreign_keys, indexes=indexes)

    def drop_table(self, n):
        return super().drop_table(n) + [
            "DROP SEQUENCE IF EXISTS " + self._sequence(n, c)
            for c in n.columns if c.identity
        ]

    # -- introspection -------------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
        return {
            "tables": (
                "SELECT t.schema_name AS table_schema, t.table_name, t.comment "
                "FROM duckdb_tables() t "
                f"WHERE lower(t.schema_name) IN ({in_list})"
            ),
            "columns": (
                "SELECT c.schema_name AS table_schema, c.table_name, c.column_name, "
                "c.column_index AS ordinal_position, c.data_type, c.is_nullable, "
                "c.column_default, c.comment, FALSE AS is_identity "
                "FROM duckdb_columns() c JOIN duckdb_tables() t "
                "ON c.database_name = t.database_name AND c.schema_name = t.schema_name "
                "AND c.table_name = t.table_name "
                f"WHERE lower(c.schema_name) IN ({in_list})"
            ),
            "key_constraints": (
                "SELECT k.schema_name AS table_schema, k.table_name, k.constraint_name, "
                "k.constraint_type, unnest(k.constraint_column_names) AS column_name, "
                "unnest(generate_series(1, len(k.constraint_column_names))) AS ordinal_position "
                "FROM duckdb_constraints() k "
                "WHERE k.constraint_type IN ('PRIMARY KEY', 'UNIQUE') "
                f"AND lower(k.schema_name) IN ({in_list})"
            ),
            "foreign_keys": (
                "SELECT k.schema_name AS table_schema, k.table_name, k.constraint_name, "
                "unnest(k.constraint_column_names) AS column_name, "
                "unnest(generate_series(1, len(k.constraint_column_names))) AS ordinal_position, "
                "k.schema_name AS ref_schema, k.referenced_table AS ref_table, "
                "unnest(k.referenced_column_names) AS ref_column, "
                "NULL AS on_delete, NULL AS on_update "
                "FROM duckdb_constraints() k "
                "WHERE k.constraint_type = 'FOREIGN KEY' "
                f"AND lower(k.schema_name) IN ({in_list})"
            ),
            "checks": (
                "SELECT k.schema_name AS table_schema, k.table_name, k.constraint_name, "
                "CASE WHEN k.expression LIKE '(%)' "
                "THEN substr(k.expression, 2, length(k.expression) - 2) "
                "ELSE k.expression END AS check_clause "
                "FROM duckdb_constraints() k "
                "WHERE k.constraint_type = 'CHECK' "
                f"AND lower(k.schema_name) IN ({in_list})"
            ),
            "indexes": (
                "SELECT x.table_schema, x.table_name, x.index_name, x.is_unique, "
                "trim(replace(x.column_name, '\"', '')) AS column_name, x.ordinal_position "
                "FROM (SELECT i.schema_name AS table_schema, i.table_name, i.index_name, "
                f"i.is_unique, unnest({_INDEX_COLUMNS}) AS column_name, "
                f"unnest(generate_series(1, len({_INDEX_COLUMNS}))) AS ordinal_position "
                "FROM duckdb_indexes() i "
                f"WHERE lower(i.schema_name) IN ({in_list})) x"
            ),
        }

    def build_catalog(self, rows):
        if "columns" in rows:
            rows = dict(rows)
            rows["columns"] = [self._identity_row(r) for r in rows["columns"]]
        return super().build_catalog(rows)

    @staticmethod
    def _identity_row(row):
        default = row.get("column_default")
        if isinstance(default, str) and default.startswith("nextval("):
            return {**row, "column_default": None, "is_identity": True}
        return row


_CLASSES = {}


def _duckdb_class(core):
    base = core.BaseDialect
    cls = _CLASSES.get(base)
    if cls is None:
        cls = type("DuckDBDialect", (_DuckDBMixin, base),
                   {"__module__": __name__, "_core": core})
        _CLASSES[base] = cls
    return cls


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("duckdb has no variant " + repr(variant))
    return _duckdb_class(_load_core(repo_root))(quoting=quoting)


def __getattr__(name):
    if name == "DuckDBDialect":
        return _duckdb_class(_load_core(None))
    raise AttributeError(name)
