"""DuckDB dialect for dmt: types, sequence-backed identity, DDL overrides and catalog introspection."""
import copy
import importlib.util
import os
import re
import sys


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, name, repo_root=None):
    base = os.path.join(repo_root, "gen", slug) if repo_root is not None else ""
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
    path = os.path.realpath(path)
    mod = sys.modules.get(name)
    existing = getattr(mod, "__file__", None)
    if existing is not None and os.path.realpath(existing) == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_QUOTED = re.compile(r'"((?:[^"]|"")*)"')
_ALIASES = {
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
_ALIAS_RE = re.compile(
    r"(?<![A-Za-z0-9_])("
    + "|".join(sorted(_ALIASES, key=len, reverse=True))
    + r")(?![A-Za-z0-9_])"
)
_VARCHAR_LEN = re.compile(r"(?<![A-Za-z0-9_])VARCHAR\(\d+\)")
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
_RENDER = {"float32": "FLOAT", "float64": "DOUBLE", "timestamp_tz": "TIMESTAMPTZ"}
_CAST_TYPE = re.compile(r"[A-Za-z0-9_ ]+(\([^()]*\))?")


def _split_top(s):
    parts, depth, start, inq = [], 0, 0, False
    for i, ch in enumerate(s):
        if ch == '"':
            inq = not inq
        elif inq:
            continue
        elif ch in "(<":
            depth += 1
        elif ch in ")>":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(s[start:i].strip())
            start = i + 1
    parts.append(s[start:].strip())
    return parts


def _physical_field(f):
    m = re.match(r'^("(?:[^"]|"")*"|\S+)\s+(.*)$', f, re.S)
    name = m.group(1)
    if name.startswith('"'):
        name = name[1:-1].replace('""', '"')
    return name, m.group(2)


def _top_level(s):
    """Indices of characters at parenthesis depth 0, outside string literals."""
    depth, inq, out = 0, False, []
    for i, ch in enumerate(s):
        if inq:
            if ch == "'":
                inq = False
            continue
        if ch == "'":
            inq = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0:
            out.append(i)
    return out


def _wraps(s):
    if not (s.startswith("(") and s.endswith(")")):
        return False
    depth, inq = 0, False
    for i, ch in enumerate(s):
        if inq:
            if ch == "'":
                inq = False
            continue
        if ch == "'":
            inq = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i < len(s) - 1:
                return False
    return True


def _strip_cast(s):
    m = re.match(r"(?is)^cast\s*(\(.*\))$", s)
    if m and _wraps(m.group(1)):
        inner = m.group(1)[1:-1]
        for i in reversed(_top_level(inner)):
            if re.match(r"(?i)\s+AS\s", inner[i:]):
                return inner[:i].strip()
    for i in reversed(_top_level(s)):
        if s.startswith("::", i) and _CAST_TYPE.fullmatch(s[i + 2:].strip()):
            return s[:i].strip()
    return s


def _build(core):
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
            self._duck_rebuild = None

        # ---- types -------------------------------------------------------

        def render_type(self, type_text):
            t = type_text.strip()
            if t.startswith("array<"):
                return self.render_type(t[6:-1]) + "[]"
            if t.startswith("struct<"):
                fields = []
                for part in _split_top(t[7:-1]):
                    fname, ftype = part.split(":", 1)
                    fields.append(
                        f"{self.quote_identifier(fname.strip())} {self.render_type(ftype)}")
                return "STRUCT(" + ", ".join(fields) + ")"
            if t == "geography":
                raise core.UnsupportedOperation("geography is not supported on duckdb")
            m = re.fullmatch(r"char\((\d+)\)", t)
            if m:
                return f"VARCHAR({m.group(1)})"
            if re.fullmatch(r"binary(\(\d+\))?", t):
                return "BLOB"
            if t in _RENDER:
                return _RENDER[t]
            return super().render_type(type_text)

        def normalize_physical(self, text):
            s = _QUOTED.sub(lambda m: m.group(1).replace('""', '"'), text)
            s = super().normalize_physical(s)
            s = _VARCHAR_LEN.sub("VARCHAR", s)
            return _ALIAS_RE.sub(lambda m: _ALIASES[m.group(1)], s)

        def logical_type(self, physical):
            s = physical.strip()
            if s.endswith("[]"):
                return "array<" + self.logical_type(s[:-2]) + ">"
            m = re.match(r"(?is)^STRUCT\s*\((.*)\)$", s)
            if m:
                parts = []
                for f in _split_top(m.group(1)):
                    fname, ftype = _physical_field(f)
                    parts.append(f"{fname}:{self.logical_type(ftype)}")
                return "struct<" + ",".join(parts) + ">"
            n = self.normalize_physical(s)
            if n in _LOGICAL:
                return _LOGICAL[n]
            return super().logical_type(physical)

        # ---- defaults and physical options -------------------------------

        def normalize_default(self, raw):
            if raw is None:
                return None
            s = str(raw).strip()
            while True:
                prev = s
                if _wraps(s):
                    s = s[1:-1].strip()
                s = _strip_cast(s)
                if s == prev:
                    break
            low = s.lower()
            if low in ("current_timestamp", "now()"):
                return "current_timestamp"
            if low in ("current_date", "true", "false"):
                return low
            return s

        def validate_physical(self, options):
            return [f"unknown physical option {k}" for k in options]

        # ---- sequences ---------------------------------------------------

        def _sequence(self, schema, table, column):
            return (self.quote_identifier(schema) + "."
                    + self.quote_identifier(f"{table}_{column}_seq"))

        def _seq_column(self, c, seq):
            c2 = copy.copy(c)
            c2.identity = False
            c2.default = f"nextval({self.string_literal(seq)})"
            return c2

        def create_table(self, n, modes, **kw):
            table = self._duck_rebuild[1].name if self._duck_rebuild else n.name
            seqs, cols = [], []
            for c in n.columns:
                if c.identity:
                    seq = self._sequence(n.schema, table, c.name)
                    seqs.append(f"CREATE SEQUENCE IF NOT EXISTS {seq}")
                    c = self._seq_column(c, seq)
                cols.append(c)
            n2 = copy.copy(n)
            n2.columns = cols
            return seqs + list(super().create_table(n2, modes, **kw))

        def drop_table(self, n):
            out = list(super().drop_table(n))
            if self._duck_rebuild is None:
                return out + [
                    f"DROP SEQUENCE IF EXISTS {self._sequence(n.schema, n.name, c.name)}"
                    for c in n.columns if c.identity]
            new = self._duck_rebuild[1]
            new_ids = {c.name for c in new.columns if c.identity}
            out += [
                f"DROP SEQUENCE IF EXISTS {self._sequence(n.schema, n.name, c.name)}"
                for c in n.columns if c.identity and c.name not in new_ids]
            out += [
                "DROP SEQUENCE IF EXISTS "
                + self._sequence(new.schema, f"{new.name}__dmt_new", c.name)
                for c in new.columns if c.identity]
            return out

        def add_column(self, n, c):
            if not c.identity:
                return super().add_column(n, c)
            if not c.nullable:
                raise core.UnsupportedOperation(
                    "add_column of a required identity column is not supported on duckdb")
            seq = self._sequence(n.schema, n.name, c.name)
            return ([f"CREATE SEQUENCE IF NOT EXISTS {seq}"]
                    + list(super().add_column(n, self._seq_column(c, seq))))

        def drop_column(self, n, name):
            return list(super().drop_column(n, name)) + [
                f"DROP SEQUENCE IF EXISTS {self._sequence(n.schema, n.name, name)}"]

        def rebuild_table(self, old, new, modes):
            self._duck_rebuild = (old, new)
            try:
                stmts = list(super().rebuild_table(old, new, modes))
            finally:
                self._duck_rebuild = None
            tmp = copy.copy(new)
            tmp.name = f"{new.name}__dmt_new"
            tmp_rel = self.relation(tmp)
            advance = []
            for c in new.columns:
                if c.identity:
                    seq = self._sequence(new.schema, new.name, c.name)
                    advance.append(
                        f"SELECT nextval({self.string_literal(seq)}) FROM range("
                        f"(SELECT coalesce(max({self.quote_identifier(c.name)}), 0) FROM {tmp_rel})"
                        " - (SELECT coalesce(last_value, 0) FROM duckdb_sequences()"
                        f" WHERE schema_name = {self.string_literal(new.schema)}"
                        f" AND sequence_name = {self.string_literal(f'{new.name}_{c.name}_seq')}))")
            i = next(k for k, s in enumerate(stmts) if s.startswith("INSERT INTO "))
            return stmts[:i + 1] + advance + stmts[i + 1:]

        # ---- introspection -----------------------------------------------

        def introspection_queries(self, schemas, database=None):
            w = "lower(schema_name) IN (" + ", ".join(
                self.string_literal(s.lower()) for s in schemas) + ")"
            if database is not None:
                w += f" AND lower(database_name) = {self.string_literal(database.lower())}"
            return {
                "tables": (
                    'SELECT schema_name AS table_schema, table_name, "comment"'
                    f" FROM duckdb_tables() WHERE {w}"
                    " ORDER BY table_schema, table_name"),
                "columns": (
                    "SELECT schema_name AS table_schema, table_name, column_name,"
                    " column_index AS ordinal_position, data_type, is_nullable,"
                    ' column_default, "comment", FALSE AS is_identity'
                    f" FROM duckdb_columns() WHERE {w}"
                    " AND table_oid IN (SELECT table_oid FROM duckdb_tables())"
                    " ORDER BY table_schema, table_name, ordinal_position"),
                "key_constraints": (
                    "SELECT table_schema, table_name, constraint_name, constraint_type,"
                    " constraint_id, constraint_column_names[dmt_i] AS column_name,"
                    " dmt_i AS ordinal_position FROM ("
                    "SELECT schema_name AS table_schema, table_name, constraint_name,"
                    " constraint_type, constraint_index AS constraint_id,"
                    " constraint_column_names,"
                    " unnest(range(1, len(constraint_column_names) + 1)) AS dmt_i"
                    " FROM duckdb_constraints()"
                    f" WHERE constraint_type IN ('PRIMARY KEY', 'UNIQUE') AND {w}) AS dmt_k"
                    " ORDER BY table_schema, table_name, constraint_id, ordinal_position"),
                "foreign_keys": (
                    "SELECT table_schema, table_name, constraint_name, constraint_id,"
                    " constraint_column_names[dmt_i] AS column_name,"
                    " dmt_i AS ordinal_position, table_schema AS ref_schema,"
                    " referenced_table AS ref_table,"
                    " referenced_column_names[dmt_i] AS ref_column,"
                    " CAST(NULL AS VARCHAR) AS on_delete,"
                    " CAST(NULL AS VARCHAR) AS on_update FROM ("
                    "SELECT schema_name AS table_schema, table_name, constraint_name,"
                    " constraint_index AS constraint_id, constraint_column_names,"
                    " referenced_table, referenced_column_names,"
                    " unnest(range(1, len(constraint_column_names) + 1)) AS dmt_i"
                    " FROM duckdb_constraints()"
                    f" WHERE constraint_type = 'FOREIGN KEY' AND {w}) AS dmt_f"
                    " ORDER BY table_schema, table_name, constraint_id, ordinal_position"),
                "checks": (
                    "SELECT schema_name AS table_schema, table_name, constraint_name,"
                    " CASE WHEN expression LIKE '(%)'"
                    " THEN substr(expression, 2, length(expression) - 2)"
                    " ELSE expression END AS check_clause"
                    " FROM duckdb_constraints()"
                    f" WHERE constraint_type = 'CHECK' AND {w}"
                    " ORDER BY table_schema, table_name, constraint_index"),
                "indexes": (
                    "SELECT table_schema, table_name, index_name, is_unique,"
                    " trim(dmt_cols[dmt_i], ' \"') AS column_name,"
                    " dmt_i AS ordinal_position FROM ("
                    "SELECT table_schema, table_name, index_name, is_unique, dmt_cols,"
                    " unnest(range(1, len(dmt_cols) + 1)) AS dmt_i FROM ("
                    "SELECT schema_name AS table_schema, table_name, index_name, is_unique,"
                    r""" string_split(regexp_extract("sql", '\(([^()]*)\)[^()]*$', 1), ',')"""
                    " AS dmt_cols"
                    f" FROM duckdb_indexes() WHERE {w}) AS dmt_x) AS dmt_y"
                    " ORDER BY table_schema, table_name, index_name, ordinal_position"),
            }

        def build_catalog(self, rows):
            rows = dict(rows)
            if "columns" in rows:
                cols = []
                for r in rows["columns"]:
                    d = dict(r)
                    dflt = d.get("column_default")
                    if isinstance(dflt, str) and dflt.startswith("nextval("):
                        d["is_identity"] = True
                        d["column_default"] = None
                    cols.append(d)
                rows["columns"] = cols
            return super().build_catalog(rows)

    return DuckDBDialect


_core = _load("dialect-core", "dialect_core")
DuckDBDialect = _build(_core)
_classes = {_core: DuckDBDialect}


def dialect(variant: str = None, *, quoting: bool = False, repo_root: str = None):
    if variant is not None:
        raise ValueError(f"duckdb has no variant {variant!r}")
    core = _load("dialect-core", "dialect_core", repo_root)
    if core not in _classes:
        _classes[core] = _build(core)
    return _classes[core](quoting=quoting)
