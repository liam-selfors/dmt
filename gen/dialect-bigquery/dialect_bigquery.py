"""BigQuery dialect: renders dmt models as BigQuery DDL and reads catalogs
from INFORMATION_SCHEMA."""

import importlib.util
import os
import re
import sys

_CLASSES = {}

_GRANULARITIES = ("day", "hour", "month", "year")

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

_ALIAS_RE = re.compile(r"\b(" + "|".join(_PHYSICAL_ALIASES) + r")\b")

_LOGICAL_TYPES = {
    "INT64": "bigint",
    "FLOAT64": "float64",
    "BOOL": "boolean",
    "NUMERIC": "decimal(38,9)",
    "STRING": "string",
    "DATETIME": "timestamp",
    "TIMESTAMP": "timestamp_tz",
    "BYTES": "binary",
    "DATE": "date",
    "TIME": "time",
    "JSON": "json",
    "GEOGRAPHY": "geography",
}

_TRUNC_FUNCTIONS = {
    "timestamp_tz": "TIMESTAMP_TRUNC",
    "timestamp": "DATETIME_TRUNC",
    "date": "DATE_TRUNC",
}

_GRANT_ROLES = {
    "select": "roles/bigquery.dataViewer",
    "insert": "roles/bigquery.dataEditor",
    "update": "roles/bigquery.dataEditor",
    "delete": "roles/bigquery.dataEditor",
    "all": "roles/bigquery.dataEditor",
}

_EXPECTED = {
    "partition_by": (
        "a mapping with a field and a granularity of day, hour, month or year, "
        "or a field and an integer range {start, end, interval}"
    ),
    "cluster_by": "a list of 1 to 4 column names",
    "require_partition_filter": "a boolean",
    "partition_expiration_days": "a positive integer",
    "labels": "a mapping of string to string",
}

_UNESCAPES = {"n": "\n", "r": "\r"}


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen":
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return os.path.dirname(p)


def _load(repo_root, slug, modname):
    directory = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            directory = candidate
    if directory is None:
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, modname + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(directory, modname, "__init__.py")
        locations = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(modname)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", "") or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _split_top(text):
    parts = []
    depth = 0
    current = ""
    for ch in text:
        if ch in "<(":
            depth += 1
        elif ch in ">)":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += ch
    parts.append(current)
    return parts


def _double_quoted(value):
    return (
        '"'
        + value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        + '"'
    )


def _unquote(value):
    if isinstance(value, str) and len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return re.sub(
            r"\\(.)",
            lambda m: _UNESCAPES.get(m.group(1), m.group(1)),
            value[1:-1],
            flags=re.S,
        )
    return value


def _valid_partition_by(value):
    if not isinstance(value, dict) or not isinstance(value.get("field"), str):
        return False
    if "range" in value:
        rng = value["range"]
        return isinstance(rng, dict) and all(
            type(rng.get(key)) is int for key in ("start", "end", "interval")
        )
    return value.get("granularity", "day") in _GRANULARITIES


def _valid(key, value):
    if key == "partition_by":
        return _valid_partition_by(value)
    if key == "cluster_by":
        return (
            isinstance(value, list)
            and 1 <= len(value) <= 4
            and all(isinstance(v, str) for v in value)
        )
    if key == "require_partition_filter":
        return type(value) is bool
    if key == "partition_expiration_days":
        return type(value) is int and value > 0
    return isinstance(value, dict) and all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    )


def _build_class(core):
    base = core.BaseDialect
    unsupported = core.UnsupportedOperation

    class BigQueryDialect(base):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "bigquery"
            self.variant = None
            self.quote_open = "`"
            self.quote_close = "`"
            self.capabilities = core.Capabilities(
                dialect="bigquery",
                modes={
                    "primary_key": ["informational"],
                    "unique": [],
                    "foreign_key": ["informational"],
                    "check": [],
                },
                defaults={
                    "primary_key": "informational",
                    "unique": "test",
                    "foreign_key": "informational",
                    "check": "test",
                },
                inline={
                    "primary_key": True,
                    "unique": False,
                    "foreign_key": True,
                    "check": False,
                },
                alter_add={
                    "primary_key": True,
                    "unique": False,
                    "foreign_key": True,
                    "check": False,
                },
                fk_actions=False,
                transactional_ddl=False,
                indexes=False,
                identity=False,
                constraint_names=False,
                max_identifier_length=300,
            )

        # ---- literals ----

        def string_literal(self, value):
            return (
                "'"
                + value.replace("\\", "\\\\")
                .replace("'", "\\'")
                .replace("\n", "\\n")
                .replace("\r", "\\r")
                + "'"
            )

        # ---- types ----

        def render_type(self, type_text):
            t = type_text.strip()
            if t.startswith("array<") and t.endswith(">"):
                return "ARRAY<" + self.render_type(t[6:-1]) + ">"
            if t.startswith("struct<") and t.endswith(">"):
                fields = []
                for field in _split_top(t[7:-1]):
                    fname, ftype = field.split(":", 1)
                    fields.append(fname.strip() + " " + self.render_type(ftype))
                return "STRUCT<" + ", ".join(fields) + ">"
            m = re.fullmatch(r"(?:string|char)\((\d+)\)", t)
            if m:
                return "STRING(" + m.group(1) + ")"
            m = re.fullmatch(r"decimal\((\d+),(\d+)\)", t)
            if m:
                p, s = int(m.group(1)), int(m.group(2))
                name = "NUMERIC" if p - s <= 29 and s <= 9 else "BIGNUMERIC"
                return "%s(%d,%d)" % (name, p, s)
            m = re.fullmatch(r"binary\((\d+)\)", t)
            if m:
                return "BYTES(" + m.group(1) + ")"
            if t in _SIMPLE_TYPES:
                return _SIMPLE_TYPES[t]
            return super().render_type(t)

        def normalize_physical(self, text):
            s = super().normalize_physical(text)
            s = _ALIAS_RE.sub(lambda m: _PHYSICAL_ALIASES[m.group(1)], s)
            return s.replace(", ", ",")

        def logical_type(self, physical):
            return self._logical(self.normalize_physical(physical))

        def _logical(self, s):
            if s.startswith("ARRAY<") and s.endswith(">"):
                return "array<" + self._logical(s[6:-1]) + ">"
            if s.startswith("STRUCT<") and s.endswith(">"):
                fields = []
                for field in _split_top(s[7:-1]):
                    fname, ftype = field.strip().split(" ", 1)
                    fields.append(fname.lower() + ":" + self._logical(ftype.strip()))
                return "struct<" + ",".join(fields) + ">"
            m = re.fullmatch(r"(?:BIG)?NUMERIC\((\d+),(\d+)\)", s)
            if m:
                return "decimal(%s,%s)" % (m.group(1), m.group(2))
            m = re.fullmatch(r"STRING\((\d+)\)", s)
            if m:
                return "string(" + m.group(1) + ")"
            if s in _LOGICAL_TYPES:
                return _LOGICAL_TYPES[s]
            return super().logical_type(s)

        # ---- renderers ----

        def _cols(self, columns):
            return ", ".join(self.quote_identifier(c) for c in columns)

        def column_definition(self, column):
            text = super().column_definition(column)
            if column.description:
                text += " OPTIONS(description=" + self.string_literal(column.description) + ")"
            return text

        def create_table(self, node, modes, *, foreign_keys=True):
            statements = super().create_table(node, modes, foreign_keys=foreign_keys)
            first = re.sub(
                r"(?m)^  CONSTRAINT (?:`(?:[^`]|``)*`|[^\s`]+) PRIMARY KEY ",
                "  PRIMARY KEY ",
                statements[0],
            )
            comments = set(self.comment_table(node))
            for column in node.columns:
                comments.update(self.comment_column(node, column))
            return [first] + [s for s in statements[1:] if s not in comments]

        def add_constraint(self, node, kind, constraint, mode):
            if kind == "primary_key":
                return [
                    "ALTER TABLE %s ADD PRIMARY KEY (%s) NOT ENFORCED"
                    % (self.relation(node), self._cols(constraint.columns))
                ]
            return super().add_constraint(node, kind, constraint, mode)

        def drop_constraint(self, node, kind, name):
            if kind == "primary_key":
                return ["ALTER TABLE %s DROP PRIMARY KEY" % self.relation(node)]
            return super().drop_constraint(node, kind, name)

        def table_options(self, node):
            opts = node.physical.get("bigquery", {})
            text = ""
            pb = opts.get("partition_by")
            if pb:
                field = self.quote_identifier(pb["field"])
                if "range" in pb:
                    rng = pb["range"]
                    text += " PARTITION BY RANGE_BUCKET(%s, GENERATE_ARRAY(%s, %s, %s))" % (
                        field,
                        rng["start"],
                        rng["end"],
                        rng["interval"],
                    )
                else:
                    granularity = pb.get("granularity", "day")
                    types = {c.name: c.type for c in node.columns}
                    ctype = types[pb["field"]]
                    if ctype == "date" and granularity == "day":
                        text += " PARTITION BY " + field
                    else:
                        text += " PARTITION BY %s(%s, %s)" % (
                            _TRUNC_FUNCTIONS[ctype],
                            field,
                            granularity.upper(),
                        )
            cb = opts.get("cluster_by")
            if cb:
                text += " CLUSTER BY " + self._cols(cb)
            items = []
            if node.description:
                items.append("description=" + self.string_literal(node.description))
            if "require_partition_filter" in opts:
                items.append(
                    "require_partition_filter="
                    + ("TRUE" if opts["require_partition_filter"] else "FALSE")
                )
            if "partition_expiration_days" in opts:
                items.append("partition_expiration_days=%d" % opts["partition_expiration_days"])
            if "labels" in opts:
                items.append(
                    "labels=["
                    + ", ".join(
                        "(%s, %s)" % (_double_quoted(k), _double_quoted(v))
                        for k, v in opts["labels"].items()
                    )
                    + "]"
                )
            if items:
                text += " OPTIONS(" + ", ".join(items) + ")"
            return text

        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                if key not in _EXPECTED:
                    messages.append("unknown physical option %s" % key)
                elif not _valid(key, value):
                    messages.append("%s must be %s" % (key, _EXPECTED[key]))
            return messages

        def comment_table(self, node):
            if not node.description:
                return []
            return [
                "ALTER TABLE %s SET OPTIONS (description=%s)"
                % (self.relation(node), self.string_literal(node.description))
            ]

        def comment_column(self, node, column):
            if not column.description:
                return []
            return [
                "ALTER TABLE %s ALTER COLUMN %s SET OPTIONS (description=%s)"
                % (
                    self.relation(node),
                    self.quote_identifier(column.name),
                    self.string_literal(column.description),
                )
            ]

        def add_column(self, node, column):
            if not column.nullable:
                raise unsupported(
                    "bigquery cannot add non-nullable column %s" % column.name
                )
            return super().add_column(node, column)

        def alter_column_nullable(self, node, column):
            if not column.nullable:
                raise unsupported(
                    "bigquery cannot make column %s non-nullable" % column.name
                )
            return super().alter_column_nullable(node, column)

        def grant(self, node, grant):
            role = _GRANT_ROLES[grant.privilege]
            return [
                "GRANT `%s` ON TABLE %s TO %s"
                % (role, self.relation(node), _double_quoted(principal))
                for principal in grant.to
            ]

        def revoke(self, node, grant):
            role = _GRANT_ROLES[grant.privilege]
            return [
                "REVOKE `%s` ON TABLE %s FROM %s"
                % (role, self.relation(node), _double_quoted(principal))
                for principal in grant.to
            ]

        # ---- introspection ----

        def introspection_queries(self, schemas, database=None):
            if database is None:
                raise ValueError("bigquery introspection requires a database (project)")
            lit = self.string_literal
            tables, columns, keys, fks = [], [], [], []
            for dataset in schemas:
                info = "`%s`.%s.INFORMATION_SCHEMA" % (database, self.quote_identifier(dataset))
                tables.append(
                    "SELECT t.table_schema AS table_schema, t.table_name AS table_name, "
                    "o.option_value AS comment "
                    "FROM %s.TABLES t "
                    "LEFT JOIN %s.TABLE_OPTIONS o ON o.table_name = t.table_name "
                    "AND o.option_name = %s "
                    "WHERE t.table_type = %s" % (info, info, lit("description"), lit("BASE TABLE"))
                )
                columns.append(
                    "SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
                    "c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
                    "c.data_type AS data_type, c.is_nullable AS is_nullable, "
                    "NULLIF(c.column_default, %s) AS column_default, "
                    "f.description AS comment, %s AS is_identity "
                    "FROM %s.COLUMNS c "
                    "LEFT JOIN %s.COLUMN_FIELD_PATHS f ON f.table_name = c.table_name "
                    "AND f.column_name = c.column_name AND f.field_path = c.column_name"
                    % (lit("NULL"), lit("NO"), info, info)
                )
                keys.append(
                    "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                    "tc.constraint_name AS constraint_name, "
                    "tc.constraint_type AS constraint_type, "
                    "k.column_name AS column_name, k.ordinal_position AS ordinal_position "
                    "FROM %s.TABLE_CONSTRAINTS tc "
                    "JOIN %s.KEY_COLUMN_USAGE k ON k.constraint_name = tc.constraint_name "
                    "AND k.table_name = tc.table_name "
                    "WHERE tc.constraint_type = %s" % (info, info, lit("PRIMARY KEY"))
                )
                fks.append(
                    "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                    "tc.constraint_name AS constraint_name, k.column_name AS column_name, "
                    "k.ordinal_position AS ordinal_position, u.table_schema AS ref_schema, "
                    "u.table_name AS ref_table, u.column_name AS ref_column, "
                    "CAST(NULL AS STRING) AS on_delete, CAST(NULL AS STRING) AS on_update "
                    "FROM %s.TABLE_CONSTRAINTS tc "
                    "JOIN %s.KEY_COLUMN_USAGE k ON k.constraint_name = tc.constraint_name "
                    "AND k.table_name = tc.table_name "
                    "JOIN %s.CONSTRAINT_COLUMN_USAGE u ON u.constraint_name = tc.constraint_name "
                    "WHERE tc.constraint_type = %s" % (info, info, info, lit("FOREIGN KEY"))
                )
            return {
                "tables": " UNION ALL ".join(tables),
                "columns": " UNION ALL ".join(columns),
                "key_constraints": " UNION ALL ".join(keys),
                "foreign_keys": " UNION ALL ".join(fks),
                "checks": (
                    "SELECT CAST(NULL AS STRING) AS table_schema, "
                    "CAST(NULL AS STRING) AS table_name, "
                    "CAST(NULL AS STRING) AS constraint_name, "
                    "CAST(NULL AS STRING) AS check_clause LIMIT 0"
                ),
                "indexes": (
                    "SELECT CAST(NULL AS STRING) AS table_schema, "
                    "CAST(NULL AS STRING) AS table_name, "
                    "CAST(NULL AS STRING) AS index_name, "
                    "CAST(NULL AS BOOL) AS is_unique, "
                    "CAST(NULL AS STRING) AS column_name, "
                    "CAST(NULL AS INT64) AS ordinal_position LIMIT 0"
                ),
            }

        def build_catalog(self, rows):
            rows = dict(rows)
            if "tables" in rows:
                rows["tables"] = [
                    dict(row, comment=_unquote(row.get("comment"))) for row in rows["tables"]
                ]
            return super().build_catalog(rows)

    return BigQueryDialect


def _class_for(core):
    if core.BaseDialect not in _CLASSES:
        _CLASSES[core.BaseDialect] = _build_class(core)
    return _CLASSES[core.BaseDialect]


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("unknown bigquery variant %r" % (variant,))
    core = _load(repo_root, "dialect-core", "dialect_core")
    return _class_for(core)(quoting=quoting)


def __getattr__(name):
    if name == "BigQueryDialect":
        return _class_for(_load(None, "dialect-core", "dialect_core"))
    raise AttributeError(name)
