"""Oracle Database dialect for dmt (comp-dialect-oracle)."""

import copy
import importlib.util
import os
import re
import sys


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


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
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _with(obj, **changes):
    if isinstance(obj, dict):
        new = dict(obj)
        new.update(changes)
        return new
    new = copy.copy(obj)
    for key, value in changes.items():
        setattr(new, key, value)
    return new


_UNSUPPORTED_TYPES = {"time", "array", "struct", "geography"}

_SIMPLE_TYPES = {
    "smallint": "NUMBER(5)",
    "integer": "NUMBER(10)",
    "bigint": "NUMBER(19)",
    "float32": "BINARY_FLOAT",
    "float64": "BINARY_DOUBLE",
    "boolean": "NUMBER(1)",
    "date": "DATE",
    "timestamp": "TIMESTAMP",
    "timestamp_tz": "TIMESTAMP WITH TIME ZONE",
    "json": "CLOB",
    "uuid": "CHAR(36 CHAR)",
}

_LOGICAL_FIXED = {
    "NUMBER(5)": "smallint",
    "NUMBER(10)": "integer",
    "NUMBER(19)": "bigint",
    "NUMBER(1)": "boolean",
    "NUMBER": "decimal(38,10)",
    "CLOB": "string",
    "NCLOB": "string",
    "BLOB": "binary",
    "BINARY_FLOAT": "float32",
    "BINARY_DOUBLE": "float64",
    "FLOAT(126)": "float64",
    "DATE": "date",
    "TIMESTAMP": "timestamp",
    "TIMESTAMP WITH TIME ZONE": "timestamp_tz",
}

_LOGICAL_PATTERNS = [
    (re.compile(r"NUMBER\((\d+)\)"), "decimal({0},0)"),
    (re.compile(r"NUMBER\((\d+),(\d+)\)"), "decimal({0},{1})"),
    (re.compile(r"VARCHAR2\((\d+) CHAR\)"), "string({0})"),
    (re.compile(r"CHAR\((\d+) CHAR\)"), "char({0})"),
    (re.compile(r"RAW\((\d+)\)"), "binary({0})"),
]

_TYPE_RE = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(([^)]*)\))?")

_BOOL_DEFAULTS = {"true": "1", "false": "0"}

_DEFAULT_KEYWORDS = {
    "SYSDATE": "current_date",
    "CURRENT_DATE": "current_date",
    "SYSTIMESTAMP": "current_timestamp",
    "CURRENT_TIMESTAMP": "current_timestamp",
}

_ON_DELETE = {"cascade": " ON DELETE CASCADE", "set_null": " ON DELETE SET NULL"}

_PHYSICAL = {
    "tablespace": ("name", lambda v: isinstance(v, str)),
    "compress": ("bool", lambda v: isinstance(v, bool)),
    "pctfree": (
        "int 0\u201399",
        lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 99,
    ),
}


def _sized(args, template, limit, fallback):
    if args and int(args[0]) <= limit:
        return template.format(args[0])
    return fallback


# ---------------------------------------------------------------------------
# Dialect class
# ---------------------------------------------------------------------------

_CLASSES = {}


def _make_class(core):
    base_cls = core.BaseDialect
    cached = _CLASSES.get(base_cls)
    if cached is not None:
        return cached

    capabilities_cls = core.Capabilities
    unsupported = core.UnsupportedOperation

    class OracleDialect(base_cls):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "oracle"
            self.variant = None
            self.capabilities = capabilities_cls(
                dialect="oracle",
                transactional_ddl=False,
                max_identifier_length=128,
            )

        # -- types ---------------------------------------------------------

        def render_type(self, type_text):
            m = _TYPE_RE.match(type_text)
            name = m.group(1).lower()
            args = [a.strip() for a in m.group(2).split(",")] if m.group(2) else []
            if name in _UNSUPPORTED_TYPES:
                raise unsupported(f"oracle does not support type {type_text}")
            if name == "string":
                return _sized(args, "VARCHAR2({} CHAR)", 4000, "CLOB")
            if name == "binary":
                return _sized(args, "RAW({})", 2000, "BLOB")
            if name == "char":
                return f"CHAR({args[0]} CHAR)"
            if name == "decimal":
                return f"NUMBER({','.join(args)})"
            return _SIMPLE_TYPES[name]

        def normalize_physical(self, text):
            s = super().normalize_physical(text)
            s = re.sub(r"^NUMBER\((\d+),0\)$", r"NUMBER(\1)", s)
            s = re.sub(r"^TIMESTAMP\(6\) ?", "TIMESTAMP ", s).strip()
            return s

        def logical_type(self, physical):
            p = self.normalize_physical(physical)
            if p in _LOGICAL_FIXED:
                return _LOGICAL_FIXED[p]
            for pattern, fmt in _LOGICAL_PATTERNS:
                m = pattern.fullmatch(p)
                if m:
                    return fmt.format(*m.groups())
            return super().logical_type(physical)

        # -- defaults ------------------------------------------------------

        def render_default(self, text):
            if text in _BOOL_DEFAULTS:
                return _BOOL_DEFAULTS[text]
            return super().render_default(text)

        def normalize_default(self, raw):
            value = super().normalize_default(raw)
            return _DEFAULT_KEYWORDS.get(str(value).upper(), value)

        def _default_text(self, c):
            d = _get(c, "default")
            if _get(c, "default_sql"):
                return str(d)
            return str(self.render_default(d))

        # -- renderers -----------------------------------------------------

        def column_definition(self, c):
            parts = [self.quote_identifier(_get(c, "name")), self.render_type(_get(c, "type"))]
            if _get(c, "identity"):
                parts.append("GENERATED BY DEFAULT AS IDENTITY")
            if _get(c, "default") is not None:
                parts.append("DEFAULT " + self._default_text(c))
            if not _get(c, "nullable"):
                parts.append("NOT NULL")
            return " ".join(parts)

        def constraint_body(self, kind, k, mode="native"):
            if kind != "foreign_key":
                return super().constraint_body(kind, k, mode)
            on_delete = _get(k, "on_delete")
            on_update = _get(k, "on_update")
            if on_delete == "set_default" or on_update != "no_action":
                raise unsupported(
                    f"oracle does not support on_delete {on_delete} / on_update "
                    f"{on_update} on foreign key {_get(k, 'name')}"
                )
            body = super().constraint_body(
                kind, _with(k, on_delete="no_action", on_update="no_action"), mode
            )
            return body + _ON_DELETE.get(on_delete, "")

        def create_schema(self, schema, database=None):
            return []

        def add_column(self, n, c):
            return [f"ALTER TABLE {self.relation(n)} ADD ({self.column_definition(c)})"]

        def alter_column_type(self, n, c, *, old=None):
            col = self.quote_identifier(_get(c, "name"))
            return [
                f"ALTER TABLE {self.relation(n)} MODIFY ({col} {self.render_type(_get(c, 'type'))})"
            ]

        def alter_column_nullable(self, n, c):
            col = self.quote_identifier(_get(c, "name"))
            null = "NULL" if _get(c, "nullable") else "NOT NULL"
            return [f"ALTER TABLE {self.relation(n)} MODIFY ({col} {null})"]

        def alter_column_default(self, n, c):
            col = self.quote_identifier(_get(c, "name"))
            if _get(c, "default") is None:
                tail = "DEFAULT NULL"
            else:
                tail = "DEFAULT " + self._default_text(c)
            return [f"ALTER TABLE {self.relation(n)} MODIFY ({col} {tail})"]

        def rename_table(self, n, new_name):
            return [
                f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"
            ]

        def drop_table(self, n):
            return [f"DROP TABLE {self.relation(n)} CASCADE CONSTRAINTS"]

        def drop_index(self, n, name):
            schema = self.quote_identifier(_get(n, "schema"))
            return [f"DROP INDEX {schema}.{self.quote_identifier(name)}"]

        def create_index(self, n, i):
            schema = self.quote_identifier(_get(n, "schema"))
            name = self.quote_identifier(_get(i, "name"))
            cols = ", ".join(self.quote_identifier(col) for col in _get(i, "columns"))
            unique = "UNIQUE " if _get(i, "unique") else ""
            return [f"CREATE {unique}INDEX {schema}.{name} ON {self.relation(n)} ({cols})"]

        def limit_query(self, sql, n):
            return f"SELECT * FROM ({sql}) dmt_s FETCH FIRST {n} ROWS ONLY"

        def grant(self, n, g):
            return [s.replace(" ON TABLE ", " ON ", 1) for s in super().grant(n, g)]

        def revoke(self, n, g):
            return [s.replace(" ON TABLE ", " ON ", 1) for s in super().revoke(n, g)]

        # -- physical options ----------------------------------------------

        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                if key not in _PHYSICAL:
                    messages.append(f"unknown physical option {key}")
                    continue
                expected, ok = _PHYSICAL[key]
                if not ok(value):
                    messages.append(f"{key} must be {expected}")
            return messages

        def table_options(self, node):
            opts = (_get(node, "physical") or {}).get("oracle", {})
            out = ""
            if "pctfree" in opts:
                out += f" PCTFREE {opts['pctfree']}"
            if "compress" in opts:
                out += " COMPRESS" if opts["compress"] else " NOCOMPRESS"
            if "tablespace" in opts:
                out += f" TABLESPACE {opts['tablespace']}"
            return out

        # -- introspection -------------------------------------------------

        def introspection_queries(self, schemas, database=None):
            owners = ", ".join(self.string_literal(str(s).upper()) for s in schemas)
            owner_filter = f"UPPER(owner) IN ({owners})"
            tables = (
                'SELECT t.owner AS "table_schema", t.table_name AS "table_name", '
                "(SELECT tc.comments FROM ALL_TAB_COMMENTS tc "
                "WHERE tc.owner = t.owner AND tc.table_name = t.table_name) AS \"comment\" "
                f"FROM ALL_TABLES t WHERE {owner_filter} AND t.dropped = 'NO'"
            )
            columns = (
                'SELECT c.owner AS "table_schema", c.table_name AS "table_name", '
                'c.column_name AS "column_name", c.column_id AS "ordinal_position", '
                "CASE "
                "WHEN c.data_type IN ('VARCHAR2', 'CHAR') AND c.char_used = 'C' "
                "THEN c.data_type || '(' || c.char_length || ' CHAR)' "
                "WHEN c.data_type = 'NUMBER' AND c.data_precision IS NOT NULL "
                "THEN 'NUMBER(' || c.data_precision || ',' || NVL(c.data_scale, 0) || ')' "
                "WHEN c.data_type = 'RAW' THEN 'RAW(' || c.data_length || ')' "
                'ELSE c.data_type END AS "data_type", '
                "CASE WHEN c.nullable = 'Y' THEN 'YES' ELSE 'NO' END AS \"is_nullable\", "
                'c.data_default AS "column_default", '
                "(SELECT cc.comments FROM ALL_COL_COMMENTS cc WHERE cc.owner = c.owner "
                "AND cc.table_name = c.table_name AND cc.column_name = c.column_name) "
                'AS "comment", '
                'c.identity_column AS "is_identity" '
                f"FROM ALL_TAB_COLUMNS c WHERE {owner_filter}"
            )
            key_constraints = (
                'SELECT k.owner AS "table_schema", k.table_name AS "table_name", '
                'k.constraint_name AS "constraint_name", '
                "CASE WHEN k.constraint_type = 'P' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END "
                'AS "constraint_type", '
                'cc.column_name AS "column_name", cc.position AS "ordinal_position" '
                "FROM (SELECT owner, table_name, constraint_name, constraint_type "
                f"FROM ALL_CONSTRAINTS WHERE {owner_filter} "
                "AND constraint_type IN ('P', 'U')) k "
                "JOIN ALL_CONS_COLUMNS cc ON cc.owner = k.owner "
                "AND cc.table_name = k.table_name AND cc.constraint_name = k.constraint_name"
            )
            foreign_keys = (
                'SELECT k.owner AS "table_schema", k.table_name AS "table_name", '
                'k.constraint_name AS "constraint_name", '
                'cc.column_name AS "column_name", cc.position AS "ordinal_position", '
                'rc.owner AS "ref_schema", rc.table_name AS "ref_table", '
                'rc.column_name AS "ref_column", '
                'k.delete_rule AS "on_delete", \'NO ACTION\' AS "on_update" '
                "FROM (SELECT owner, table_name, constraint_name, r_owner, "
                "r_constraint_name, delete_rule "
                f"FROM ALL_CONSTRAINTS WHERE {owner_filter} AND constraint_type = 'R') k "
                "JOIN ALL_CONS_COLUMNS cc ON cc.owner = k.owner "
                "AND cc.table_name = k.table_name AND cc.constraint_name = k.constraint_name "
                "JOIN ALL_CONS_COLUMNS rc ON rc.owner = k.r_owner "
                "AND rc.constraint_name = k.r_constraint_name AND rc.position = cc.position"
            )
            checks = (
                'SELECT owner AS "table_schema", table_name AS "table_name", '
                'constraint_name AS "constraint_name", '
                'search_condition_vc AS "check_clause" '
                f"FROM ALL_CONSTRAINTS WHERE {owner_filter} AND constraint_type = 'C' "
                "AND NOT (generated = 'GENERATED NAME' "
                "AND search_condition_vc LIKE '%IS NOT NULL')"
            )
            indexes = (
                'SELECT i.table_owner AS "table_schema", i.table_name AS "table_name", '
                'i.index_name AS "index_name", '
                "CASE WHEN i.uniqueness = 'UNIQUE' THEN 'YES' ELSE 'NO' END "
                'AS "is_unique", '
                'ic.column_name AS "column_name", ic.column_position AS "ordinal_position" '
                "FROM (SELECT owner, index_name, table_owner, table_name, uniqueness "
                f"FROM ALL_INDEXES WHERE {owner_filter}) i "
                "JOIN ALL_IND_COLUMNS ic ON ic.index_owner = i.owner "
                "AND ic.index_name = i.index_name "
                "WHERE NOT EXISTS (SELECT 1 FROM ALL_CONSTRAINTS k "
                "WHERE k.owner = i.table_owner AND k.index_name = i.index_name)"
            )
            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
            }

    OracleDialect.__name__ = "OracleDialect"
    OracleDialect.__qualname__ = "OracleDialect"
    OracleDialect.__module__ = __name__
    _CLASSES[base_cls] = OracleDialect
    return OracleDialect


OracleDialect = _make_class(_load("dialect-core", "dialect_core", None))


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError(f"oracle has no variant {variant}")
    cls = _make_class(_load("dialect-core", "dialect_core", repo_root))
    return cls(quoting=quoting)
