"""BigQuery dialect for dmt: datasets as schemas, projects as databases."""

import importlib.util
import os
import re
import sys

_GRANULARITIES = ("day", "hour", "month", "year")

_PLAIN_TYPES = {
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

_SIZED_TYPES = {"string": "STRING", "char": "STRING", "binary": "BYTES"}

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

_PHYSICAL_ALIASES = (
    (re.compile(r"\b(?:INTEGER|INT|SMALLINT|BIGINT|TINYINT|BYTEINT)\b"), "INT64"),
    (re.compile(r"\bFLOAT\b"), "FLOAT64"),
    (re.compile(r"\bBOOLEAN\b"), "BOOL"),
    (re.compile(r"\bDECIMAL\b"), "NUMERIC"),
    (re.compile(r"\bBIGDECIMAL\b"), "BIGNUMERIC"),
)

_TRUNC_FUNCTIONS = {
    "timestamp_tz": "TIMESTAMP_TRUNC",
    "timestamp": "DATETIME_TRUNC",
    "date": "DATE_TRUNC",
}

_ROLES = {
    "select": "roles/bigquery.dataViewer",
    "insert": "roles/bigquery.dataEditor",
    "update": "roles/bigquery.dataEditor",
    "delete": "roles/bigquery.dataEditor",
    "all": "roles/bigquery.dataEditor",
}

_UNESCAPES = {"n": "\n", "r": "\r", "t": "\t"}


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(repo_root, slug, mod_name):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, mod_name + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(base, mod_name, "__init__.py")
        locations = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(mod_name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        mod_name, path, submodule_search_locations=locations)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _split_top(text):
    parts, depth, cur = [], 0, ""
    for ch in text:
        if ch in "<(":
            depth += 1
        elif ch in ">)":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return parts


def _escape(value, quote):
    return (str(value).replace("\\", "\\\\").replace(quote, "\\" + quote)
            .replace("\n", "\\n").replace("\r", "\\r"))


def _single_quoted(value):
    return "'" + _escape(value, "'") + "'"


def _double_quoted(value):
    return '"' + _escape(value, '"') + '"'


def _unquote(value):
    if isinstance(value, str) and len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return re.sub(r"\\(.)", lambda m: _UNESCAPES.get(m.group(1), m.group(1)),
                      value[1:-1])
    return value


def _valid_partition(v):
    if not isinstance(v, dict) or not isinstance(v.get("field"), str):
        return False
    if "range" in v:
        r = v["range"]
        return isinstance(r, dict) and all(
            type(r.get(key)) is int for key in ("start", "end", "interval"))
    return v.get("granularity", "day") in _GRANULARITIES


_OPTION_CHECKS = {
    "partition_by": (
        _valid_partition,
        "a mapping with a field and a granularity of day, hour, month or year, "
        "or a field and a range of integer start, end and interval"),
    "cluster_by": (
        lambda v: isinstance(v, list) and 1 <= len(v) <= 4
        and all(isinstance(x, str) for x in v),
        "a list of 1 to 4 column names"),
    "require_partition_filter": (lambda v: isinstance(v, bool), "a boolean"),
    "partition_expiration_days": (
        lambda v: type(v) is int and v > 0, "a positive integer"),
    "labels": (
        lambda v: isinstance(v, dict) and all(
            isinstance(k, str) and isinstance(x, str) for k, x in v.items()),
        "a mapping of string to string"),
}


def _capabilities(core):
    return core.Capabilities(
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
        comments=True,
        grants=True,
        rename_column=True,
        rename_table=True,
        alter_type=True,
        constraint_names=False,
        drop_constraint=True,
        index_blocks_alter=False,
        max_identifier_length=300,
    )


_CLASSES = {}


def _dialect_class(core):
    cls = _CLASSES.get(core.BaseDialect)
    if cls is None:
        cls = _build_class(core)
        _CLASSES[core.BaseDialect] = cls
    return cls


def _build_class(core):
    Base = core.BaseDialect
    Unsupported = core.UnsupportedOperation

    class BigQueryDialect(Base):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "bigquery"
            self.variant = None
            self.capabilities = _capabilities(core)
            self.quote_open = "`"
            self.quote_close = "`"

        # ---- literals and types -------------------------------------------

        def string_literal(self, value):
            return _single_quoted(value)

        def render_type(self, type_text):
            t = type_text.strip()
            low = t.lower()
            if low.startswith("array<"):
                return "ARRAY<" + self.render_type(t[6:-1]) + ">"
            if low.startswith("struct<"):
                fields = []
                for field in _split_top(t[7:-1]):
                    name, _, ftype = field.partition(":")
                    fields.append(name.strip() + " " + self.render_type(ftype))
                return "STRUCT<" + ", ".join(fields) + ">"
            name, _, args = low.partition("(")
            name = name.strip()
            nums = [a.strip() for a in args.rstrip(")").split(",")] if args else []
            if name == "decimal":
                p, s = int(nums[0]), int(nums[1])
                kind = "NUMERIC" if p - s <= 29 and s <= 9 else "BIGNUMERIC"
                return f"{kind}({p},{s})"
            if name in _SIZED_TYPES and nums:
                return f"{_SIZED_TYPES[name]}({nums[0]})"
            if name in _PLAIN_TYPES:
                return _PLAIN_TYPES[name]
            return super().render_type(type_text)

        def normalize_physical(self, text):
            out = super().normalize_physical(text)
            for pattern, replacement in _PHYSICAL_ALIASES:
                out = pattern.sub(replacement, out)
            return re.sub(r",\s+", ",", out)

        def logical_type(self, physical):
            p = self.normalize_physical(physical)
            if p.startswith("ARRAY<") and p.endswith(">"):
                return "array<" + self.logical_type(p[6:-1]) + ">"
            if p.startswith("STRUCT<") and p.endswith(">"):
                fields = []
                for field in _split_top(p[7:-1]):
                    name, _, ftype = field.strip().partition(" ")
                    fields.append(name.lower() + ":" + self.logical_type(ftype))
                return "struct<" + ",".join(fields) + ">"
            m = re.fullmatch(r"(?:BIG)?NUMERIC\((\d+),(\d+)\)", p)
            if m:
                return f"decimal({m.group(1)},{m.group(2)})"
            m = re.fullmatch(r"STRING\((\d+)\)", p)
            if m:
                return f"string({m.group(1)})"
            if p in _LOGICAL_TYPES:
                return _LOGICAL_TYPES[p]
            return super().logical_type(p)

        # ---- physical options ---------------------------------------------

        def validate_physical(self, options):
            errors = []
            for key, value in options.items():
                if key not in _OPTION_CHECKS:
                    errors.append(f"unknown physical option {key}")
                elif not _OPTION_CHECKS[key][0](value):
                    errors.append(f"{key} must be {_OPTION_CHECKS[key][1]}")
            return errors

        def table_options(self, node):
            opts = node.physical.get("bigquery", {})
            text = ""
            partition = opts.get("partition_by")
            if partition:
                field = self.quote_identifier(partition["field"])
                if "range" in partition:
                    r = partition["range"]
                    text += (f" PARTITION BY RANGE_BUCKET({field}, GENERATE_ARRAY("
                             f"{r['start']}, {r['end']}, {r['interval']}))")
                else:
                    granularity = partition.get("granularity", "day")
                    ltype = next(c.type for c in node.columns
                                 if c.name == partition["field"])
                    if ltype == "date" and granularity == "day":
                        text += f" PARTITION BY {field}"
                    else:
                        text += (f" PARTITION BY {_TRUNC_FUNCTIONS[ltype]}"
                                 f"({field}, {granularity.upper()})")
            cluster = opts.get("cluster_by")
            if cluster:
                text += " CLUSTER BY " + ", ".join(
                    self.quote_identifier(c) for c in cluster)
            items = []
            if node.description:
                items.append("description=" + self.string_literal(node.description))
            if "require_partition_filter" in opts:
                items.append("require_partition_filter="
                             + ("TRUE" if opts["require_partition_filter"] else "FALSE"))
            if "partition_expiration_days" in opts:
                items.append(f"partition_expiration_days={opts['partition_expiration_days']}")
            if "labels" in opts:
                items.append("labels=[" + ", ".join(
                    f"({_double_quoted(k)}, {_double_quoted(v)})"
                    for k, v in opts["labels"].items()) + "]")
            if items:
                text += " OPTIONS(" + ", ".join(items) + ")"
            return text

        # ---- renderers ----------------------------------------------------

        def column_definition(self, c):
            text = super().column_definition(c)
            if c.description:
                text += " OPTIONS(description=" + self.string_literal(c.description) + ")"
            return text

        def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
            stmts = list(super().create_table(
                n, modes, foreign_keys=foreign_keys, indexes=indexes))
            pk = n.primary_key
            if pk is not None:
                stmts[0] = stmts[0].replace(
                    "\n  CONSTRAINT " + self.quote_identifier(pk.name) + " PRIMARY KEY (",
                    "\n  PRIMARY KEY (")
            comments = list(self.comment_table(n))
            for c in n.columns:
                comments.extend(self.comment_column(n, c))
            return [s for s in stmts if s not in comments]

        def _columns(self, names):
            return ", ".join(self.quote_identifier(c) for c in names)

        def add_constraint(self, n, kind, k, m):
            if kind == "primary_key":
                return [f"ALTER TABLE {self.relation(n)} ADD PRIMARY KEY "
                        f"({self._columns(k.columns)}) NOT ENFORCED"]
            return super().add_constraint(n, kind, k, m)

        def drop_constraint(self, n, kind, name):
            if kind == "primary_key":
                return [f"ALTER TABLE {self.relation(n)} DROP PRIMARY KEY"]
            return super().drop_constraint(n, kind, name)

        def comment_table(self, n):
            if not n.description:
                return []
            return [f"ALTER TABLE {self.relation(n)} SET OPTIONS "
                    f"(description={self.string_literal(n.description)})"]

        def comment_column(self, n, c):
            if not c.description:
                return []
            return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                    f"{self.quote_identifier(c.name)} SET OPTIONS "
                    f"(description={self.string_literal(c.description)})"]

        def add_column(self, n, c):
            if not c.nullable:
                raise Unsupported(
                    f"bigquery cannot add non-nullable column {c.name}")
            return super().add_column(n, c)

        def alter_column_nullable(self, n, c):
            if not c.nullable:
                raise Unsupported(
                    f"bigquery cannot make column {c.name} non-nullable")
            return super().alter_column_nullable(n, c)

        def grant(self, n, g):
            role = _ROLES[g.privilege]
            rel = self.relation(n)
            return [f"GRANT `{role}` ON TABLE {rel} TO {_double_quoted(p)}"
                    for p in g.to]

        def revoke(self, n, g):
            role = _ROLES[g.privilege]
            rel = self.relation(n)
            return [f"REVOKE `{role}` ON TABLE {rel} FROM {_double_quoted(p)}"
                    for p in g.to]

        # ---- introspection ------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            if database is None:
                raise ValueError("bigquery introspection requires a database (project)")
            base_table = self.string_literal("BASE TABLE")
            primary = self.string_literal("PRIMARY KEY")
            foreign = self.string_literal("FOREIGN KEY")
            null_text = self.string_literal("NULL")
            no = self.string_literal("NO")
            parts = {"tables": [], "columns": [], "key_constraints": [],
                     "foreign_keys": []}
            for schema in schemas:
                v = f"`{database}`.{self.quote_identifier(schema)}.INFORMATION_SCHEMA."
                parts["tables"].append(
                    "SELECT t.table_schema AS table_schema, t.table_name AS table_name, "
                    "o.option_value AS comment "
                    f"FROM {v}TABLES t "
                    f"LEFT JOIN {v}TABLE_OPTIONS o ON o.table_name = t.table_name "
                    'AND o.option_name = "description" '
                    f"WHERE t.table_type = {base_table}")
                parts["columns"].append(
                    "SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
                    "c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
                    "c.data_type AS data_type, c.is_nullable AS is_nullable, "
                    f"NULLIF(c.column_default, {null_text}) AS column_default, "
                    f"f.description AS comment, {no} AS is_identity "
                    f"FROM {v}COLUMNS c "
                    f"LEFT JOIN {v}COLUMN_FIELD_PATHS f ON f.table_name = c.table_name "
                    "AND f.column_name = c.column_name AND f.field_path = c.column_name")
                parts["key_constraints"].append(
                    "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                    "tc.constraint_name AS constraint_name, "
                    "tc.constraint_type AS constraint_type, k.column_name AS column_name, "
                    "k.ordinal_position AS ordinal_position "
                    f"FROM {v}TABLE_CONSTRAINTS tc "
                    f"JOIN {v}KEY_COLUMN_USAGE k ON k.constraint_name = tc.constraint_name "
                    "AND k.table_name = tc.table_name "
                    f"WHERE tc.constraint_type = {primary}")
                parts["foreign_keys"].append(
                    "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
                    "tc.constraint_name AS constraint_name, k.column_name AS column_name, "
                    "k.ordinal_position AS ordinal_position, u.table_schema AS ref_schema, "
                    "u.table_name AS ref_table, u.column_name AS ref_column, "
                    "CAST(NULL AS STRING) AS on_delete, CAST(NULL AS STRING) AS on_update "
                    f"FROM {v}TABLE_CONSTRAINTS tc "
                    f"JOIN {v}KEY_COLUMN_USAGE k ON k.constraint_name = tc.constraint_name "
                    "AND k.table_name = tc.table_name "
                    f"JOIN {v}CONSTRAINT_COLUMN_USAGE u "
                    "ON u.constraint_name = tc.constraint_name "
                    f"WHERE tc.constraint_type = {foreign}")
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
            fixed = dict(rows)
            fixed["tables"] = [dict(r, comment=_unquote(r.get("comment")))
                               for r in rows.get("tables", [])]
            return super().build_catalog(fixed)

    BigQueryDialect.__module__ = __name__
    BigQueryDialect.__qualname__ = "BigQueryDialect"
    return BigQueryDialect


def dialect(variant=None, *, quoting=False, repo_root=None):
    global BigQueryDialect
    if variant is not None:
        raise ValueError(f"unknown bigquery variant {variant!r}")
    core = _load(repo_root, "dialect-core", "dialect_core")
    cls = _dialect_class(core)
    BigQueryDialect = cls
    return cls(quoting=quoting)


def __getattr__(name):
    if name == "BigQueryDialect":
        core = _load(None, "dialect-core", "dialect_core")
        return _dialect_class(core)
    raise AttributeError(name)
