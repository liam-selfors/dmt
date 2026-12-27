"""DuckDB dialect: DDL rendering, type mapping, sequence-backed identity
columns and catalog introspection over DuckDB's catalog functions."""

import copy
import importlib.util
import re
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    here = Path(__file__).resolve().parent
    for d in [here, *here.parents]:
        if d.name == "gen":
            return d.parent
    return None


def _load(slug, module_name, repo_root):
    base = None
    if repo_root is not None:
        candidate = Path(repo_root) / "gen" / slug
        if candidate.is_dir():
            base = candidate
    if base is None:
        base = _tool_root() / "gen" / slug
    package_init = base / module_name / "__init__.py"
    is_package = package_init.is_file()
    path = package_init if is_package else base / f"{module_name}.py"
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name,
        str(path),
        submodule_search_locations=[str(path.parent)] if is_package else None,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_core(repo_root):
    return _load("dialect-core", "dialect_core", repo_root)


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def _match_close(text, start):
    """Index of the ')' matching the '(' at ``start``, outside literals."""
    depth = 0
    quote = None
    for i in range(start, len(text)):
        ch = text[i]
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
                return i
    return -1


def _top_mask(text):
    """For each character: True when it is outside literals and parentheses."""
    mask = []
    depth = 0
    quote = None
    for ch in text:
        if quote:
            mask.append(False)
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
            mask.append(False)
            continue
        if ch == "(":
            mask.append(depth == 0)
            depth += 1
            continue
        if ch == ")":
            depth -= 1
            mask.append(depth == 0)
            continue
        mask.append(depth == 0)
    return mask


def _split_top(text):
    """Split on commas outside literals and brackets."""
    parts = []
    depth = 0
    quote = None
    start = 0
    for i, ch in enumerate(text):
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
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


_CAST_OPEN = re.compile(r"cast\s*\(", re.IGNORECASE)
_AS = re.compile(r"\s+as\s+", re.IGNORECASE)
_CAST_TYPE = re.compile(r"[A-Za-z0-9_ ]+(\([^()]*\))?\s*")


def _strip_default(text):
    text = text.strip()
    # whole-text parentheses
    if text.startswith("(") and _match_close(text, 0) == len(text) - 1:
        return text[1:-1].strip()
    # CAST(x AS T)
    m = _CAST_OPEN.match(text)
    if m:
        open_at = m.end() - 1
        if _match_close(text, open_at) == len(text) - 1:
            inner = text[open_at + 1:-1]
            mask = _top_mask(inner)
            found = [a for a in _AS.finditer(inner) if mask[a.start()] and mask[a.end() - 1]]
            if found:
                return inner[:found[-1].start()].strip()
    # x::T
    mask = _top_mask(text)
    for i in range(len(text) - 2, -1, -1):
        if text[i:i + 2] == "::" and mask[i] and mask[i + 1]:
            if _CAST_TYPE.fullmatch(text[i + 2:]):
                return text[:i].strip()
            break
    return text


_PHYSICAL_MAP = {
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
_PHYSICAL_RE = re.compile(
    r"\b(" + "|".join(sorted(_PHYSICAL_MAP, key=len, reverse=True)) + r")\b"
)
_VARCHAR_LEN = re.compile(r"\bVARCHAR\(\d+\)")

_LOGICAL_MAP = {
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

_ARRAY_PHYSICAL = re.compile(r"^(.*\S)\s*\[\s*\]$", re.DOTALL)
_STRUCT_PHYSICAL = re.compile(r"^STRUCT\s*\((.*)\)$", re.IGNORECASE | re.DOTALL)
_ENUM_PHYSICAL = re.compile(r"^ENUM\s*\((.*)\)$", re.IGNORECASE | re.DOTALL)
_STRING_LITERAL = re.compile(r"'((?:[^']|'')*)'")
_CHAR_N = re.compile(r"^char\((\d+)\)$", re.IGNORECASE)
_BINARY = re.compile(r"^binary(\(\s*\d+\s*\))?$", re.IGNORECASE)

_SIMPLE_TYPES = {
    "float32": "FLOAT",
    "float64": "DOUBLE",
    "timestamp_tz": "TIMESTAMPTZ",
}

_IDENTITY_TYPES = {"SMALLINT", "INTEGER", "BIGINT"}

_INDEX_KEY = (
    r"""(?:"(?:[^"]|"")*"|'(?:[^']|'')*'|\((?:[^()]|\((?:[^()])*\))*\)|[^,()"'])+"""
)


def _is_generated(value):
    return str(value).upper() in ("ALWAYS", "YES", "TRUE")


# ---------------------------------------------------------------------------
# Dialect class
# ---------------------------------------------------------------------------

_CLASSES = {}


def _dialect_class(core):
    cached = _CLASSES.get(id(core))
    if cached is not None and cached[0] is core:
        return cached[1]

    UnsupportedOperation = core.UnsupportedOperation

    class DuckDBDialect(core.BaseDialect):
        name = "duckdb"
        variant = None
        _dmt_rebuild = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "duckdb"
            self.variant = None
            self._dmt_rebuild = None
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
            text = type_text.strip()
            low = text.lower()
            if low == "geography":
                raise UnsupportedOperation("geography is not supported on duckdb")
            if low.startswith("array<") and text.endswith(">"):
                return self.render_type(text[6:-1]) + "[]"
            if low.startswith("struct<") and text.endswith(">"):
                fields = []
                for field in _split_top(text[7:-1]):
                    fname, ftype = field.split(":", 1)
                    fields.append(
                        f"{self.quote_identifier(fname.strip())} {self.render_type(ftype)}"
                    )
                return "STRUCT(" + ", ".join(fields) + ")"
            m = _CHAR_N.match(text)
            if m:
                return f"VARCHAR({m.group(1)})"
            if _BINARY.match(text):
                return "BLOB"
            if low in _SIMPLE_TYPES:
                return _SIMPLE_TYPES[low]
            return super().render_type(type_text)

        def normalize_physical(self, text):
            out = super().normalize_physical(text)
            out = _VARCHAR_LEN.sub("VARCHAR", out)
            return _PHYSICAL_RE.sub(lambda m: _PHYSICAL_MAP[m.group(1)], out)

        def logical_type(self, physical):
            raw = physical.strip()
            m = _ARRAY_PHYSICAL.match(raw)
            if m:
                return "array<" + self.logical_type(m.group(1)) + ">"
            m = _STRUCT_PHYSICAL.match(raw)
            if m:
                fields = []
                for field in _split_top(m.group(1)):
                    field = field.strip()
                    if field.startswith('"'):
                        j = 1
                        while True:
                            k = field.index('"', j)
                            if field[k + 1:k + 2] == '"':
                                j = k + 2
                                continue
                            break
                        fname = field[1:k].replace('""', '"')
                        ftype = field[k + 1:]
                    else:
                        fname, ftype = field.split(None, 1)
                    fields.append(f"{fname}:{self.logical_type(ftype)}")
                return "struct<" + ",".join(fields) + ">"
            norm = self.normalize_physical(raw)
            if norm in _LOGICAL_MAP:
                return _LOGICAL_MAP[norm]
            return super().logical_type(physical)

        # -- defaults and options -----------------------------------------

        def normalize_default(self, raw):
            if raw is None:
                return None
            text = raw.strip()
            while True:
                stripped = _strip_default(text)
                if stripped == text:
                    break
                text = stripped
            low = text.lower()
            if low in ("current_timestamp", "now()"):
                return "current_timestamp"
            if low == "current_date":
                return "current_date"
            return text

        def validate_physical(self, options):
            return [f"unknown physical option {k}" for k in options]

        # -- identity via sequences ---------------------------------------

        def _sequence(self, schema, table, column):
            return (
                f"{self.quote_identifier(schema)}."
                f"{self.quote_identifier(f'{table}_{column}_seq')}"
            )

        @staticmethod
        def _identity_columns(n):
            return [c for c in n.columns if c.identity]

        def _sequence_column(self, c, sequence):
            col = copy.copy(c)
            col.identity = False
            col.default = "nextval(" + self.string_literal(sequence) + ")"
            col.default_sql = True
            return col

        def _with_sequences(self, n, owner):
            node = copy.copy(n)
            node.columns = [
                self._sequence_column(c, self._sequence(owner.schema, owner.name, c.name))
                if c.identity else c
                for c in n.columns
            ]
            return node

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            owner = n
            if self._dmt_rebuild is not None:
                owner = self._dmt_rebuild[1]
                foreign_keys = True
            sequences = [
                f"CREATE SEQUENCE IF NOT EXISTS {self._sequence(owner.schema, owner.name, c.name)}"
                for c in self._identity_columns(n)
            ]
            return sequences + super().create_table(
                self._with_sequences(n, owner), modes,
                foreign_keys=foreign_keys, indexes=indexes,
            )

        def drop_table(self, n):
            statements = list(super().drop_table(n))
            if self._dmt_rebuild is None:
                return statements + [
                    f"DROP SEQUENCE IF EXISTS {self._sequence(n.schema, n.name, c.name)}"
                    for c in self._identity_columns(n)
                ]
            old, new = self._dmt_rebuild
            kept = {c.name.lower() for c in self._identity_columns(new)}
            statements += [
                f"DROP SEQUENCE IF EXISTS {self._sequence(old.schema, old.name, c.name)}"
                for c in self._identity_columns(old)
                if c.name.lower() not in kept
            ]
            statements += [
                "DROP SEQUENCE IF EXISTS "
                + self._sequence(new.schema, f"{new.name}__dmt_new", c.name)
                for c in self._identity_columns(new)
            ]
            return statements

        def add_column(self, n, c):
            if not c.identity:
                return super().add_column(n, c)
            if not c.nullable:
                raise UnsupportedOperation(
                    "add_column of a required identity column is not supported on duckdb"
                )
            sequence = self._sequence(n.schema, n.name, c.name)
            return [f"CREATE SEQUENCE IF NOT EXISTS {sequence}"] + super().add_column(
                n, self._sequence_column(c, sequence)
            )

        def drop_column(self, n, name):
            return list(super().drop_column(n, name)) + [
                f"DROP SEQUENCE IF EXISTS {self._sequence(n.schema, n.name, name)}"
            ]

        def rebuild_table(self, old, new, modes):
            table = getattr(modes, "modes", modes)
            for fk in new.foreign_keys:
                if table.get(fk.name) == "native" and fk.ref_unique_id == new.unique_id:
                    raise UnsupportedOperation(
                        f"the foreign key {fk.name} references its own table, and DuckDB "
                        "can't keep such a key through a rebuild; set its enforcement to test"
                    )
            self._dmt_rebuild = (old, new)
            try:
                statements = list(super().rebuild_table(old, new, modes))
            finally:
                self._dmt_rebuild = None
            tmp = copy.copy(new)
            tmp.name = f"{new.name}__dmt_new"
            tmp_relation = self.relation(tmp)
            advance = []
            for c in self._identity_columns(new):
                sequence = self._sequence(new.schema, new.name, c.name)
                advance.append(
                    f"SELECT nextval({self.string_literal(sequence)}) FROM range("
                    f"(SELECT coalesce(max({self.quote_identifier(c.name)}), 0) FROM {tmp_relation})"
                    " - (SELECT coalesce(last_value, 0) FROM duckdb_sequences()"
                    f" WHERE schema_name = {self.string_literal(new.schema)}"
                    f" AND sequence_name = {self.string_literal(f'{new.name}_{c.name}_seq')}))"
                )
            at = next(i for i, s in enumerate(statements) if s.startswith("INSERT INTO"))
            return statements[:at + 1] + advance + statements[at + 1:]

        # -- introspection -------------------------------------------------

        def _in_schemas(self, column, schemas):
            values = ", ".join(self.string_literal(s.lower()) for s in schemas)
            return f"lower({column}) IN ({values})"

        def introspection_queries(self, schemas, database=None):
            user_tables = "SELECT table_oid FROM duckdb_tables() WHERE NOT internal"
            tables = (
                "SELECT schema_name AS table_schema, table_name, comment"
                " FROM duckdb_tables()"
                f" WHERE NOT internal AND {self._in_schemas('schema_name', schemas)}"
                " ORDER BY schema_name, table_name"
            )
            columns = (
                "SELECT c.schema_name AS table_schema, c.table_name, c.column_name,"
                " c.column_index AS ordinal_position, c.data_type,"
                " c.is_nullable AS is_nullable, i.column_default, c.comment,"
                " FALSE AS is_identity,"
                " CAST(i.is_generated AS VARCHAR) AS is_generated,"
                " i.generation_expression"
                " FROM duckdb_columns() c"
                " LEFT JOIN information_schema.columns i"
                " ON i.table_catalog = c.database_name AND i.table_schema = c.schema_name"
                " AND i.table_name = c.table_name AND i.column_name = c.column_name"
                f" WHERE c.table_oid IN ({user_tables})"
                f" AND {self._in_schemas('c.schema_name', schemas)}"
                " ORDER BY c.schema_name, c.table_name, c.column_index"
            )
            constraint_filter = (
                f"table_oid IN ({user_tables}) AND {self._in_schemas('schema_name', schemas)}"
            )
            key_constraints = (
                "SELECT schema_name AS table_schema, table_name, constraint_name,"
                " constraint_index AS constraint_id, constraint_type,"
                " unnest(constraint_column_names) AS column_name,"
                " unnest(generate_series(1, len(constraint_column_names))) AS ordinal_position"
                " FROM duckdb_constraints()"
                " WHERE constraint_type IN ('PRIMARY KEY', 'UNIQUE')"
                f" AND {constraint_filter}"
                " ORDER BY schema_name, table_name, constraint_index, ordinal_position"
            )
            foreign_keys = (
                "SELECT schema_name AS table_schema, table_name, constraint_name,"
                " constraint_index AS constraint_id,"
                " unnest(constraint_column_names) AS column_name,"
                " unnest(generate_series(1, len(constraint_column_names))) AS ordinal_position,"
                " schema_name AS ref_schema, referenced_table AS ref_table,"
                " unnest(referenced_column_names) AS ref_column,"
                " CAST(NULL AS VARCHAR) AS on_delete, CAST(NULL AS VARCHAR) AS on_update"
                " FROM duckdb_constraints()"
                " WHERE constraint_type = 'FOREIGN KEY'"
                f" AND {constraint_filter}"
                " ORDER BY schema_name, table_name, constraint_index, ordinal_position"
            )
            checks = (
                "SELECT schema_name AS table_schema, table_name, constraint_name,"
                " CASE WHEN expression LIKE '(%)'"
                " THEN substr(expression, 2, length(expression) - 2)"
                " ELSE expression END AS check_clause,"
                " constraint_column_names AS columns"
                " FROM duckdb_constraints()"
                " WHERE constraint_type = 'CHECK'"
                f" AND {constraint_filter}"
                " ORDER BY schema_name, table_name, constraint_index"
            )
            indexes = (
                "SELECT table_schema, table_name, index_name, is_unique,"
                " CASE WHEN regexp_matches(k, '^\"([^\"]|\"\")*\"$')"
                " THEN replace(substr(k, 2, length(k) - 2), '\"\"', '\"')"
                " ELSE k END AS column_name,"
                " ordinal_position"
                " FROM (SELECT table_schema, table_name, index_name, is_unique,"
                " trim(raw_key) AS k, ordinal_position"
                " FROM (SELECT schema_name AS table_schema, table_name, index_name, is_unique,"
                " unnest(ks) AS raw_key,"
                " unnest(generate_series(1, len(ks))) AS ordinal_position"
                " FROM (SELECT schema_name, table_name, index_name, is_unique,"
                f" regexp_extract_all(regexp_extract(sql, {self.string_literal(r'\((.*)\)')}, 1),"
                f" {self.string_literal(_INDEX_KEY)}) AS ks"
                " FROM duckdb_indexes()"
                f" WHERE {self._in_schemas('schema_name', schemas)}) dmt_i1) dmt_i2) dmt_i3"
                " ORDER BY table_schema, table_name, index_name, ordinal_position"
            )
            views = (
                "SELECT schema_name AS table_schema, view_name AS table_name,"
                " 'view' AS kind"
                " FROM duckdb_views()"
                f" WHERE NOT internal AND {self._in_schemas('schema_name', schemas)}"
                " ORDER BY schema_name, view_name"
            )
            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
                "views": views,
            }

        def build_catalog(self, rows):
            rows = dict(rows)
            if "columns" in rows:
                prepared = []
                for row in rows["columns"]:
                    row = dict(row)
                    data_type = row.get("data_type")
                    m = _ENUM_PHYSICAL.match(data_type.strip())
                    row["enum_labels"] = (
                        [v.replace("''", "'") for v in _STRING_LITERAL.findall(m.group(1))]
                        if m else None
                    )
                    row["generated"] = (
                        row.get("generation_expression")
                        if _is_generated(row.get("is_generated")) else None
                    )
                    default = row.get("column_default")
                    if (
                        isinstance(default, str)
                        and default.strip().startswith("nextval(")
                        and self.normalize_physical(data_type) in _IDENTITY_TYPES
                    ):
                        row["is_identity"] = True
                        row["column_default"] = None
                    prepared.append(row)
                rows["columns"] = prepared
            return super().build_catalog(rows)

    DuckDBDialect.__qualname__ = "DuckDBDialect"
    DuckDBDialect.__module__ = __name__
    _CLASSES[id(core)] = (core, DuckDBDialect)
    return DuckDBDialect


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError(f"the duckdb dialect has no variant {variant!r}")
    return _dialect_class(_load_core(repo_root))(quoting=quoting)


def __getattr__(name):
    if name == "DuckDBDialect":
        return _dialect_class(_load_core(None))
    raise AttributeError(name)
