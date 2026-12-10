"""BigQuery dialect: renders dmt models as BigQuery DDL and reads catalogs
from INFORMATION_SCHEMA."""

import importlib.util
import os
import re
import sys

_CORE_SLUG = "dialect-core"
_CORE_MODULE = "dialect_core"


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    current = here
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            raise ImportError("no 'gen' directory above " + here)
        current = parent


def _load(slug, module_name, repo_root):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(path)]
    real = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# Type tables
# ---------------------------------------------------------------------------

_SIMPLE_TYPES = {
    "string": "STRING",
    "smallint": "INT64",
    "integer": "INT64",
    "bigint": "INT64",
    "float32": "FLOAT64",
    "float64": "FLOAT64",
    "boolean": "BOOL",
    "date": "DATE",
    "time": "TIME",
    "timestamp": "DATETIME",
    "timestamp_tz": "TIMESTAMP",
    "binary": "BYTES",
    "json": "JSON",
    "uuid": "STRING(36)",
    "geography": "GEOGRAPHY",
}

_PARAM_TYPE_RE = re.compile(r"(\w+)\s*\(\s*(\d+)\s*(?:,\s*(\d+)\s*)?\)")

_PHYSICAL_ALIASES = {
    "INTEGER": "INT64",
    "INT": "INT64",
    "SMALLINT": "INT64",
    "BIGINT": "INT64",
    "TINYINT": "INT64",
    "BYTEINT": "INT64",
    "FLOAT": "FLOAT64",
    "BOOLEAN": "BOOL",
    "DECIMAL": "NUMERIC",
    "BIGDECIMAL": "BIGNUMERIC",
}
_PHYSICAL_ALIAS_RE = re.compile(
    r"\b(" + "|".join(sorted(_PHYSICAL_ALIASES, key=len, reverse=True)) + r")\b")

_LOGICAL_TYPES = {
    "INT64": "bigint",
    "FLOAT64": "float64",
    "BOOL": "boolean",
    "NUMERIC": "decimal(38,9)",
    "STRING": "string",
    "DATETIME": "timestamp",
    "TIMESTAMP": "timestamp_tz",
    "BYTES": "binary",
}

_NUMERIC_RE = re.compile(r"(?:BIG)?NUMERIC\((\d+),(\d+)\)")
_STRING_N_RE = re.compile(r"STRING\((\d+)\)")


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
            parts.append(text[start:i].strip())
            start = i + 1
    parts.append(text[start:].strip())
    return parts


# ---------------------------------------------------------------------------
# Physical options
# ---------------------------------------------------------------------------

_GRANULARITIES = ("day", "hour", "month", "year")

_TRUNC_FUNCTIONS = {
    "timestamp_tz": "TIMESTAMP_TRUNC",
    "timestamp": "DATETIME_TRUNC",
    "date": "DATE_TRUNC",
}


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _valid_partition_by(v):
    if not isinstance(v, dict) or not isinstance(v.get("field"), str):
        return False
    if "range" in v:
        r = v["range"]
        return isinstance(r, dict) and all(
            _is_int(r.get(key)) for key in ("start", "end", "interval"))
    return v.get("granularity", "day") in _GRANULARITIES


def _valid_cluster_by(v):
    return (isinstance(v, list) and 1 <= len(v) <= 4
            and all(isinstance(x, str) for x in v))


def _valid_labels(v):
    return isinstance(v, dict) and all(
        isinstance(k, str) and isinstance(x, str) for k, x in v.items())


_PHYSICAL_OPTIONS = {
    "partition_by": (
        _valid_partition_by,
        "a mapping with a field and a granularity of day, hour, month or year, "
        "or a range of integer start, end and interval"),
    "cluster_by": (_valid_cluster_by, "a list of 1 to 4 column names"),
    "require_partition_filter": (lambda v: isinstance(v, bool), "a boolean"),
    "partition_expiration_days": (lambda v: _is_int(v) and v > 0,
                                  "a positive integer"),
    "labels": (_valid_labels, "a mapping of string to string"),
}

_ROLES = {
    "select": "roles/bigquery.dataViewer",
    "insert": "roles/bigquery.dataEditor",
    "update": "roles/bigquery.dataEditor",
    "delete": "roles/bigquery.dataEditor",
    "all": "roles/bigquery.dataEditor",
}

_PK_ITEM_RE = re.compile(r"^  CONSTRAINT .+? (?=PRIMARY KEY \()", re.M)

_UNESCAPES = {"n": "\n", "r": "\r", "t": "\t"}


def _unquote(value):
    if isinstance(value, str) and len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return re.sub(r"\\(.)", lambda m: _UNESCAPES.get(m.group(1), m.group(1)),
                      value[1:-1], flags=re.S)
    return value


# ---------------------------------------------------------------------------
# Dialect class
# ---------------------------------------------------------------------------

_CLASSES = {}


def _dialect_class(core):
    base = core.BaseDialect
    if base in _CLASSES:
        return _CLASSES[base]

    class BigQueryDialect(base):
        name = "bigquery"
        variant = None
        quote_open = "`"
        quote_close = "`"

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "bigquery"
            self.variant = None
            self.quote_open = "`"
            self.quote_close = "`"
            self.capabilities = core.Capabilities(
                dialect="bigquery",
                modes={"primary_key": ["informational"], "unique": [],
                       "foreign_key": ["informational"], "check": []},
                defaults={"primary_key": "informational", "unique": "test",
                          "foreign_key": "informational", "check": "test"},
                inline={"primary_key": True, "unique": False,
                        "foreign_key": True, "check": False},
                alter_add={"primary_key": True, "unique": False,
                           "foreign_key": True, "check": False},
                fk_actions=False,
                transactional_ddl=False,
                indexes=False,
                identity=False,
                constraint_names=False,
                max_identifier_length=300,
            )

        # -- literals -------------------------------------------------------

        def string_literal(self, value):
            return "'" + (value.replace("\\", "\\\\").replace("'", "\\'")
                          .replace("\n", "\\n").replace("\r", "\\r")) + "'"

        def _double_quoted(self, value):
            return '"' + (value.replace("\\", "\\\\").replace('"', '\\"')
                          .replace("\n", "\\n").replace("\r", "\\r")) + '"'

        # -- types ----------------------------------------------------------

        def render_type(self, type_text):
            text = type_text.strip()
            low = text.lower()
            if low.startswith("array<") and low.endswith(">"):
                return "ARRAY<" + self.render_type(text[6:-1]) + ">"
            if low.startswith("struct<") and low.endswith(">"):
                fields = []
                for field in _split_top(text[7:-1]):
                    fname, _, ftype = field.partition(":")
                    fields.append(fname.strip() + " " + self.render_type(ftype))
                return "STRUCT<" + ", ".join(fields) + ">"
            m = _PARAM_TYPE_RE.fullmatch(low)
            if m:
                tname, a, b = m.group(1), m.group(2), m.group(3)
                if tname in ("string", "char"):
                    return "STRING(%s)" % a
                if tname == "binary":
                    return "BYTES(%s)" % a
                if tname == "decimal":
                    p, s = int(a), int(b)
                    kind = "NUMERIC" if p - s <= 29 and s <= 9 else "BIGNUMERIC"
                    return "%s(%d,%d)" % (kind, p, s)
            if low in _SIMPLE_TYPES:
                return _SIMPLE_TYPES[low]
            return super().render_type(type_text)

        def normalize_physical(self, text):
            norm = super().normalize_physical(text)
            norm = re.sub(r",\s+", ",", norm)
            return _PHYSICAL_ALIAS_RE.sub(lambda m: _PHYSICAL_ALIASES[m.group(1)], norm)

        def logical_type(self, physical):
            norm = self.normalize_physical(physical)
            if norm.startswith("ARRAY<") and norm.endswith(">"):
                return "array<" + self.logical_type(norm[6:-1]) + ">"
            if norm.startswith("STRUCT<") and norm.endswith(">"):
                fields = []
                for field in _split_top(norm[7:-1]):
                    fname, _, ftype = field.partition(" ")
                    fields.append(fname.lower() + ":" + self.logical_type(ftype))
                return "struct<" + ",".join(fields) + ">"
            m = _NUMERIC_RE.fullmatch(norm)
            if m:
                return "decimal(%s,%s)" % (m.group(1), m.group(2))
            m = _STRING_N_RE.fullmatch(norm)
            if m:
                return "string(%s)" % m.group(1)
            if norm in _LOGICAL_TYPES:
                return _LOGICAL_TYPES[norm]
            return super().logical_type(norm)

        # -- physical options -----------------------------------------------

        def validate_physical(self, options):
            errors = []
            for key, value in options.items():
                if key not in _PHYSICAL_OPTIONS:
                    errors.append("unknown physical option %s" % key)
                    continue
                check, expected = _PHYSICAL_OPTIONS[key]
                if not check(value):
                    errors.append("%s must be %s" % (key, expected))
            return errors

        def table_options(self, node):
            physical = _g(node, "physical") or {}
            opts = _g(physical, "bigquery") or {}
            text = ""
            partition = opts.get("partition_by")
            if partition is not None:
                field = partition["field"]
                qfield = self.quote_identifier(field)
                if "range" in partition:
                    r = partition["range"]
                    text += " PARTITION BY RANGE_BUCKET(%s, GENERATE_ARRAY(%d, %d, %d))" % (
                        qfield, r["start"], r["end"], r["interval"])
                else:
                    granularity = partition.get("granularity", "day")
                    ctype = None
                    for column in _g(node, "columns") or []:
                        if _g(column, "name") == field:
                            ctype = _g(column, "type")
                    if ctype == "date" and granularity == "day":
                        text += " PARTITION BY %s" % qfield
                    else:
                        text += " PARTITION BY %s(%s, %s)" % (
                            _TRUNC_FUNCTIONS[ctype], qfield, granularity.upper())
            cluster = opts.get("cluster_by")
            if cluster is not None:
                text += " CLUSTER BY " + ", ".join(
                    self.quote_identifier(c) for c in cluster)
            items = []
            description = _g(node, "description")
            if description:
                items.append("description=" + self.string_literal(description))
            if "require_partition_filter" in opts:
                items.append("require_partition_filter=" + (
                    "TRUE" if opts["require_partition_filter"] else "FALSE"))
            if "partition_expiration_days" in opts:
                items.append("partition_expiration_days=%d" % opts["partition_expiration_days"])
            if "labels" in opts:
                items.append("labels=[" + ", ".join(
                    "(%s, %s)" % (self._double_quoted(k), self._double_quoted(v))
                    for k, v in opts["labels"].items()) + "]")
            if items:
                text += " OPTIONS(" + ", ".join(items) + ")"
            return text

        # -- renderers ------------------------------------------------------

        def column_definition(self, c):
            text = super().column_definition(c)
            description = _g(c, "description")
            if description:
                text += " OPTIONS(description=%s)" % self.string_literal(description)
            return text

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            statements = super().create_table(
                n, modes, foreign_keys=foreign_keys, indexes=indexes)
            comments = set(self.comment_table(n))
            for column in _g(n, "columns") or []:
                comments.update(self.comment_column(n, column))
            return [_PK_ITEM_RE.sub("  ", s) for s in statements if s not in comments]

        def add_constraint(self, n, kind, k, m):
            if kind == "primary_key":
                return ["ALTER TABLE %s ADD %s%s" % (
                    self.relation(n), self.constraint_body(kind, k, m),
                    self.mode_suffix(kind, m))]
            return super().add_constraint(n, kind, k, m)

        def drop_constraint(self, n, kind, name):
            if kind == "primary_key":
                return ["ALTER TABLE %s DROP PRIMARY KEY" % self.relation(n)]
            return super().drop_constraint(n, kind, name)

        def comment_table(self, n):
            description = _g(n, "description")
            if not description:
                return []
            return ["ALTER TABLE %s SET OPTIONS (description=%s)" % (
                self.relation(n), self.string_literal(description))]

        def comment_column(self, n, c):
            description = _g(c, "description")
            if not description:
                return []
            return ["ALTER TABLE %s ALTER COLUMN %s SET OPTIONS (description=%s)" % (
                self.relation(n), self.quote_identifier(_g(c, "name")),
                self.string_literal(description))]

        def add_column(self, n, c):
            if not _g(c, "nullable"):
                raise core.UnsupportedOperation(
                    "bigquery cannot add non-nullable column %s" % _g(c, "name"))
            return super().add_column(n, c)

        def alter_column_nullable(self, n, c):
            if not _g(c, "nullable"):
                raise core.UnsupportedOperation(
                    "bigquery cannot make column %s non-nullable" % _g(c, "name"))
            return ["ALTER TABLE %s ALTER COLUMN %s DROP NOT NULL" % (
                self.relation(n), self.quote_identifier(_g(c, "name")))]

        def grant(self, n, g):
            role = _ROLES[_g(g, "privilege")]
            rel = self.relation(n)
            return ["GRANT `%s` ON TABLE %s TO %s" % (role, rel, self._double_quoted(p))
                    for p in _g(g, "to") or []]

        def revoke(self, n, g):
            role = _ROLES[_g(g, "privilege")]
            rel = self.relation(n)
            return ["REVOKE `%s` ON TABLE %s FROM %s" % (role, rel, self._double_quoted(p))
                    for p in _g(g, "to") or []]

        # -- introspection --------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            if database is None:
                raise ValueError("bigquery introspection requires a database (project id)")
            description = self.string_literal("description")
            base_table = self.string_literal("BASE TABLE")
            primary_key = self.string_literal("PRIMARY KEY")
            foreign_key = self.string_literal("FOREIGN KEY")
            no = self.string_literal("NO")
            parts = {"tables": [], "columns": [], "key_constraints": [], "foreign_keys": []}
            for schema in schemas:
                v = "`%s`.%s.INFORMATION_SCHEMA" % (database, self.quote_identifier(schema))
                parts["tables"].append(
                    "SELECT t.table_schema AS table_schema, t.table_name AS table_name, "
                    "o.option_value AS comment "
                    "FROM %s.TABLES t "
                    "LEFT JOIN %s.TABLE_OPTIONS o ON o.table_name = t.table_name "
                    "AND o.option_name = %s "
                    "WHERE t.table_type = %s" % (v, v, description, base_table))
                parts["columns"].append(
                    "SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
                    "c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
                    "c.data_type AS data_type, c.is_nullable AS is_nullable, "
                    "c.column_default AS column_default, p.description AS comment, "
                    "%s AS is_identity "
                    "FROM %s.COLUMNS c "
                    "LEFT JOIN %s.COLUMN_FIELD_PATHS p ON p.table_name = c.table_name "
                    "AND p.column_name = c.column_name AND p.field_path = c.column_name"
                    % (no, v, v))
                parts["key_constraints"].append(
                    "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                    "tc.constraint_name AS constraint_name, "
                    "tc.constraint_type AS constraint_type, k.column_name AS column_name, "
                    "k.ordinal_position AS ordinal_position "
                    "FROM %s.TABLE_CONSTRAINTS tc "
                    "JOIN %s.KEY_COLUMN_USAGE k ON k.constraint_name = tc.constraint_name "
                    "AND k.table_name = tc.table_name "
                    "WHERE tc.constraint_type = %s" % (v, v, primary_key))
                parts["foreign_keys"].append(
                    "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                    "tc.constraint_name AS constraint_name, k.column_name AS column_name, "
                    "k.ordinal_position AS ordinal_position, u.table_schema AS ref_schema, "
                    "u.table_name AS ref_table, u.column_name AS ref_column, "
                    "CAST(NULL AS STRING) AS on_delete, CAST(NULL AS STRING) AS on_update "
                    "FROM %s.TABLE_CONSTRAINTS tc "
                    "JOIN %s.KEY_COLUMN_USAGE k ON k.constraint_name = tc.constraint_name "
                    "AND k.table_name = tc.table_name "
                    "JOIN %s.CONSTRAINT_COLUMN_USAGE u ON u.constraint_name = tc.constraint_name "
                    "JOIN %s.KEY_COLUMN_USAGE r ON r.table_name = u.table_name "
                    "AND r.column_name = u.column_name "
                    "AND r.position_in_unique_constraint IS NULL "
                    "AND r.ordinal_position = k.position_in_unique_constraint "
                    "WHERE tc.constraint_type = %s" % (v, v, v, v, foreign_key))
            queries = {name: " UNION ALL ".join(sqls) for name, sqls in parts.items()}
            queries["checks"] = (
                "SELECT CAST(NULL AS STRING) AS table_schema, "
                "CAST(NULL AS STRING) AS table_name, "
                "CAST(NULL AS STRING) AS constraint_name, "
                "CAST(NULL AS STRING) AS check_clause LIMIT 0")
            queries["indexes"] = (
                "SELECT CAST(NULL AS STRING) AS table_schema, "
                "CAST(NULL AS STRING) AS table_name, "
                "CAST(NULL AS STRING) AS index_name, "
                "CAST(NULL AS BOOL) AS is_unique, "
                "CAST(NULL AS STRING) AS column_name, "
                "CAST(NULL AS INT64) AS ordinal_position LIMIT 0")
            return queries

        def build_catalog(self, rows):
            rows = dict(rows)
            if "tables" in rows:
                rows["tables"] = [dict(r, comment=_unquote(r.get("comment")))
                                  for r in rows["tables"]]
            return super().build_catalog(rows)

    BigQueryDialect.__module__ = __name__
    _CLASSES[base] = BigQueryDialect
    globals()["BigQueryDialect"] = BigQueryDialect
    return BigQueryDialect


def __getattr__(name):
    if name == "BigQueryDialect":
        return _dialect_class(_load(_CORE_SLUG, _CORE_MODULE, None))
    raise AttributeError(name)


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("bigquery has no variant %r" % (variant,))
    core = _load(_CORE_SLUG, _CORE_MODULE, repo_root)
    cls = _dialect_class(core)
    return cls(quoting=quoting)
