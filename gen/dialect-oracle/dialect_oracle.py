"""Oracle Database dialect for dmt."""

import copy
import importlib.util
import os
import re
import sys


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(repo_root, slug, modname):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, modname + ".py")
    path = flat if os.path.isfile(flat) else os.path.join(base, modname, "__init__.py")
    existing = sys.modules.get(modname)
    if existing is not None and os.path.realpath(
        getattr(existing, "__file__", None) or ""
    ) == os.path.realpath(path):
        return existing
    locations = None if path == flat else [os.path.dirname(path)]
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=locations
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_core(repo_root):
    return _load(repo_root, "dialect-core", "dialect_core")


_FIXED_TYPES = {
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

_SIZED_TYPES = {
    "string": ("VARCHAR2({} CHAR)", 4000, "CLOB"),
    "binary": ("RAW({})", 2000, "BLOB"),
}

_ARG_TYPES = {
    "char": "CHAR({} CHAR)",
    "decimal": "NUMBER({})",
}

_PHYSICAL_RULES = [
    (r"^NUMBER\((\d+),0\)$", r"NUMBER(\1)"),
    (r"^TIMESTAMP\(6\)$", "TIMESTAMP"),
    (r"^TIMESTAMP\(6\) ?WITH TIME ZONE$", "TIMESTAMP WITH TIME ZONE"),
]

_LOGICAL_EXACT = {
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
}

_LOGICAL_PATTERNS = [
    (r"NUMBER\((\d+)\)", "decimal({0},0)"),
    (r"NUMBER\((\d+),(\d+)\)", "decimal({0},{1})"),
    (r"VARCHAR2\((\d+) CHAR\)", "string({0})"),
    (r"CHAR\((\d+) CHAR\)", "char({0})"),
    (r"RAW\((\d+)\)", "binary({0})"),
]

_DEFAULTS = {
    "SYSDATE": "current_date",
    "CURRENT_DATE": "current_date",
    "SYSTIMESTAMP": "current_timestamp",
    "CURRENT_TIMESTAMP": "current_timestamp",
}

_PHYSICAL_OPTIONS = {
    "tablespace": (lambda v: isinstance(v, str), "a name"),
    "compress": (lambda v: isinstance(v, bool), "a boolean"),
    "pctfree": (
        lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 99,
        "an integer from 0 to 99",
    ),
}

_CLASSES = {}


def _make_class(core):
    class OracleDialect(core.BaseDialect):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "oracle"
            self.variant = None
            self.capabilities = core.Capabilities(
                dialect="oracle", transactional_ddl=False, max_identifier_length=128
            )

        def fold_identifier(self, name):
            return name.upper()

        # Types

        def render_type(self, type_text):
            compact = re.sub(r"\s+", "", type_text).lower()
            head = re.match(r"\w*", compact).group(0)
            args = re.findall(r"\d+", compact[len(head):])
            if head == "time":
                raise core.UnsupportedOperation(f"oracle does not support type {type_text}")
            if head in _FIXED_TYPES:
                return _FIXED_TYPES[head]
            if head in _SIZED_TYPES:
                fmt, limit, big = _SIZED_TYPES[head]
                return fmt.format(args[0]) if args and int(args[0]) <= limit else big
            if head in _ARG_TYPES:
                return _ARG_TYPES[head].format(",".join(args))
            return super().render_type(type_text)

        def normalize_physical(self, text):
            text = super().normalize_physical(text)
            for pattern, repl in _PHYSICAL_RULES:
                text = re.sub(pattern, repl, text)
            return text

        def logical_type(self, physical):
            text = self.normalize_physical(physical)
            if text in _LOGICAL_EXACT:
                return _LOGICAL_EXACT[text]
            for pattern, template in _LOGICAL_PATTERNS:
                m = re.fullmatch(pattern, text)
                if m:
                    return template.format(*m.groups())
            return super().logical_type(physical)

        # Defaults

        def render_default(self, text):
            key = ("true" if text else "false") if isinstance(text, bool) else text
            if key in ("true", "false"):
                return "1" if key == "true" else "0"
            return super().render_default(text)

        def normalize_default(self, raw):
            value = super().normalize_default(raw)
            return _DEFAULTS.get(str(value).upper(), value)

        # Constraints

        def constraint_body(self, kind, k, mode="native"):
            if kind == "foreign_key":
                on_delete = _get(k, "on_delete")
                on_update = _get(k, "on_update")
                if on_delete == "set_default" or on_update != "no_action":
                    raise core.UnsupportedOperation(
                        f"oracle does not support foreign key actions "
                        f"on_delete {on_delete} / on_update {on_update}"
                    )
                k = copy.copy(k)
                k.on_delete = on_delete if on_delete in ("cascade", "set_null") else "no_action"
            return super().constraint_body(kind, k, mode)

        # Physical options

        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                rule = _PHYSICAL_OPTIONS.get(key)
                if rule is None:
                    messages.append(f"unknown physical option {key}")
                elif not rule[0](value):
                    messages.append(f"{key} must be {rule[1]}")
            return messages

        def table_options(self, node):
            opts = _get(node, "physical", {}).get("oracle", {})
            parts = []
            if "pctfree" in opts:
                parts.append(f" PCTFREE {opts['pctfree']}")
            if "compress" in opts:
                parts.append(" COMPRESS" if opts["compress"] else " NOCOMPRESS")
            if "tablespace" in opts:
                parts.append(f" TABLESPACE {self.quote_identifier(opts['tablespace'])}")
            return "".join(parts)

        # Statements

        def create_schema(self, schema, database=None):
            return []

        def add_column(self, n, c):
            return [f"ALTER TABLE {self.relation(n)} ADD ({self.column_definition(c)})"]

        def alter_column_type(self, n, c, *, old=None):
            col = self.quote_identifier(_get(c, "name"))
            typ = self.render_type(_get(c, "type"))
            return [f"ALTER TABLE {self.relation(n)} MODIFY ({col} {typ})"]

        def alter_column_nullable(self, n, c):
            col = self.quote_identifier(_get(c, "name"))
            null = "NULL" if _get(c, "nullable") else "NOT NULL"
            return [f"ALTER TABLE {self.relation(n)} MODIFY ({col} {null})"]

        def alter_column_default(self, n, c):
            col = self.quote_identifier(_get(c, "name"))
            default = _get(c, "default")
            if default is None:
                d = "NULL"
            elif _get(c, "default_sql"):
                d = default
            else:
                d = self.render_default(default)
            return [f"ALTER TABLE {self.relation(n)} MODIFY ({col} DEFAULT {d})"]

        def drop_table(self, n):
            return [f"DROP TABLE {self.relation(n)} CASCADE CONSTRAINTS"]

        def create_index(self, n, i):
            unique = "UNIQUE " if _get(i, "unique") else ""
            name = (
                f"{self.quote_identifier(_get(n, 'schema'))}."
                f"{self.quote_identifier(_get(i, 'name'))}"
            )
            cols = ", ".join(self.quote_identifier(c) for c in _get(i, "columns"))
            return [f"CREATE {unique}INDEX {name} ON {self.relation(n)} ({cols})"]

        def limit_query(self, sql, n):
            return f"SELECT * FROM ({sql}) dmt_s FETCH FIRST {n} ROWS ONLY"

        def _privilege(self, g):
            p = _get(g, "privilege").upper()
            return "ALL PRIVILEGES" if p == "ALL" else p

        def grant(self, n, g):
            priv = self._privilege(g)
            rel = self.relation(n)
            return [f"GRANT {priv} ON {rel} TO {self.quote_identifier(r)}" for r in _get(g, "to")]

        def revoke(self, n, g):
            priv = self._privilege(g)
            rel = self.relation(n)
            return [
                f"REVOKE {priv} ON {rel} FROM {self.quote_identifier(r)}" for r in _get(g, "to")
            ]

        # Introspection

        def introspection_queries(self, schemas, database=None):
            owners = ", ".join(self.string_literal(s.upper()) for s in schemas)
            tables = (
                'SELECT t.owner AS "table_schema", t.table_name AS "table_name", '
                'tc.comments AS "comment" '
                "FROM all_tables t "
                "LEFT JOIN all_tab_comments tc ON tc.owner = t.owner "
                "AND tc.table_name = t.table_name "
                f"WHERE UPPER(t.owner) IN ({owners})"
            )
            data_type = (
                "CASE "
                "WHEN c.data_type IN ('VARCHAR2', 'CHAR') AND c.char_used = 'C' "
                "THEN c.data_type || '(' || c.char_length || ' CHAR)' "
                "WHEN c.data_type IN ('VARCHAR2', 'CHAR') AND c.char_used = 'B' "
                "THEN c.data_type || '(' || c.char_length || ' BYTE)' "
                "WHEN c.data_type = 'NUMBER' AND c.data_precision IS NOT NULL "
                "THEN 'NUMBER(' || c.data_precision || "
                "CASE WHEN c.data_scale IS NULL THEN '' ELSE ',' || c.data_scale END || ')' "
                "WHEN c.data_type = 'RAW' THEN 'RAW(' || c.data_length || ')' "
                "WHEN c.data_type = 'FLOAT' THEN 'FLOAT(' || c.data_precision || ')' "
                "ELSE c.data_type END"
            )
            columns = (
                'SELECT c.owner AS "table_schema", c.table_name AS "table_name", '
                'c.column_name AS "column_name", c.column_id AS "ordinal_position", '
                f'{data_type} AS "data_type", '
                "CASE WHEN c.nullable = 'Y' THEN 'YES' ELSE 'NO' END AS \"is_nullable\", "
                'c.data_default AS "column_default", cc.comments AS "comment", '
                'c.identity_column AS "is_identity" '
                "FROM all_tab_columns c "
                "JOIN all_tables t ON t.owner = c.owner AND t.table_name = c.table_name "
                "LEFT JOIN all_col_comments cc ON cc.owner = c.owner "
                "AND cc.table_name = c.table_name AND cc.column_name = c.column_name "
                f"WHERE UPPER(c.owner) IN ({owners})"
            )
            key_constraints = (
                'SELECT k.owner AS "table_schema", k.table_name AS "table_name", '
                'k.constraint_name AS "constraint_name", '
                "CASE WHEN k.constraint_type = 'P' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END "
                'AS "constraint_type", '
                'kc.column_name AS "column_name", kc.position AS "ordinal_position" '
                "FROM all_constraints k "
                "JOIN all_tables t ON t.owner = k.owner AND t.table_name = k.table_name "
                "JOIN all_cons_columns kc ON kc.owner = k.owner "
                "AND kc.constraint_name = k.constraint_name AND kc.table_name = k.table_name "
                "WHERE k.constraint_type IN ('P', 'U') "
                f"AND UPPER(k.owner) IN ({owners})"
            )
            foreign_keys = (
                'SELECT k.owner AS "table_schema", k.table_name AS "table_name", '
                'k.constraint_name AS "constraint_name", kc.column_name AS "column_name", '
                'kc.position AS "ordinal_position", r.owner AS "ref_schema", '
                'r.table_name AS "ref_table", rc.column_name AS "ref_column", '
                'k.delete_rule AS "on_delete", \'NO ACTION\' AS "on_update", '
                "CASE WHEN k.validated = 'VALIDATED' THEN 'YES' ELSE 'NO' END "
                'AS "is_validated" '
                "FROM all_constraints k "
                "JOIN all_cons_columns kc ON kc.owner = k.owner "
                "AND kc.constraint_name = k.constraint_name AND kc.table_name = k.table_name "
                "JOIN all_constraints r ON r.owner = k.r_owner "
                "AND r.constraint_name = k.r_constraint_name "
                "JOIN all_cons_columns rc ON rc.owner = r.owner "
                "AND rc.constraint_name = r.constraint_name AND rc.position = kc.position "
                "WHERE k.constraint_type = 'R' "
                f"AND UPPER(k.owner) IN ({owners})"
            )
            checks = (
                'SELECT k.owner AS "table_schema", k.table_name AS "table_name", '
                'k.constraint_name AS "constraint_name", '
                'k.search_condition_vc AS "check_clause", '
                "CASE WHEN k.validated = 'VALIDATED' THEN 'YES' ELSE 'NO' END "
                'AS "is_validated" '
                "FROM all_constraints k "
                "JOIN all_tables t ON t.owner = k.owner AND t.table_name = k.table_name "
                "WHERE k.constraint_type = 'C' "
                "AND NOT (k.generated = 'GENERATED NAME' "
                "AND k.search_condition_vc LIKE '%IS NOT NULL') "
                f"AND UPPER(k.owner) IN ({owners})"
            )
            indexes = (
                'SELECT i.table_owner AS "table_schema", i.table_name AS "table_name", '
                'i.index_name AS "index_name", '
                "CASE WHEN i.uniqueness = 'UNIQUE' THEN 'YES' ELSE 'NO' END "
                'AS "is_unique", '
                'ic.column_name AS "column_name", ic.column_position AS "ordinal_position" '
                "FROM all_indexes i "
                "JOIN all_ind_columns ic ON ic.index_owner = i.owner "
                "AND ic.index_name = i.index_name "
                "WHERE i.index_type <> 'LOB' "
                f"AND UPPER(i.table_owner) IN ({owners}) "
                "AND NOT EXISTS (SELECT 1 FROM all_constraints k "
                "WHERE k.index_owner = i.owner AND k.index_name = i.index_name)"
            )
            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
            }

    OracleDialect.__module__ = __name__
    return OracleDialect


def _oracle_class(core):
    cls = _CLASSES.get(core.BaseDialect)
    if cls is None:
        cls = _CLASSES[core.BaseDialect] = _make_class(core)
    return cls


def __getattr__(name):
    if name == "OracleDialect":
        return _oracle_class(_load_core(None))
    raise AttributeError(name)


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError(f"oracle dialect has no variant {variant!r}")
    return _oracle_class(_load_core(repo_root))(quoting=quoting)
