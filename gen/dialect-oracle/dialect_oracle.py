"""Oracle Database dialect for dmt."""

import dataclasses
import importlib.util
import os
import re
import sys


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_dependency(slug, module_name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root is not None else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key)


def _replace(obj, **changes):
    if isinstance(obj, dict):
        return {**obj, **changes}
    return dataclasses.replace(obj, **changes)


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

_UNSUPPORTED_TYPES = ("time", "array", "struct", "geography")

_LOGICAL = [
    (r"NUMBER\(5\)", "smallint"),
    (r"NUMBER\(10\)", "integer"),
    (r"NUMBER\(19\)", "bigint"),
    (r"NUMBER\(1\)", "boolean"),
    (r"NUMBER\((\d+)\)", r"decimal(\1,0)"),
    (r"NUMBER\((\d+),(\d+)\)", r"decimal(\1,\2)"),
    (r"NUMBER", "decimal(38,10)"),
    (r"VARCHAR2\((\d+) CHAR\)", r"string(\1)"),
    (r"CHAR\((\d+) CHAR\)", r"char(\1)"),
    (r"N?CLOB", "string"),
    (r"BLOB", "binary"),
    (r"RAW\((\d+)\)", r"binary(\1)"),
    (r"BINARY_FLOAT", "float32"),
    (r"BINARY_DOUBLE", "float64"),
    (r"FLOAT\(126\)", "float64"),
    (r"DATE", "date"),
    (r"TIMESTAMP", "timestamp"),
    (r"TIMESTAMP WITH TIME ZONE", "timestamp_tz"),
]

_DEFAULT_MAP = {
    "SYSDATE": "current_date",
    "CURRENT_DATE": "current_date",
    "SYSTIMESTAMP": "current_timestamp",
    "CURRENT_TIMESTAMP": "current_timestamp",
}

_BOOL_DEFAULTS = {"true": "1", "false": "0"}

_FK_DELETE = {"cascade": "CASCADE", "set_null": "SET NULL"}

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _is_name(v):
    return isinstance(v, str) and bool(_NAME_RE.match(v))


def _is_bool(v):
    return isinstance(v, bool)


def _is_pctfree(v):
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 99


_PHYSICAL = {
    "tablespace": (_is_name, "a name"),
    "compress": (_is_bool, "a boolean"),
    "pctfree": (_is_pctfree, "an integer between 0 and 99"),
}

_CLASSES = {}


def _oracle_class(core):
    cls = _CLASSES.get(core)
    if cls is not None:
        return cls

    Base = core.BaseDialect
    Unsupported = core.UnsupportedOperation

    class OracleDialect(Base):
        name = "oracle"
        variant = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "oracle"
            self.variant = None
            self.capabilities = core.Capabilities(
                dialect="oracle", transactional_ddl=False, max_identifier_length=128
            )

        # ---- types -------------------------------------------------------

        def render_type(self, type_text):
            text = type_text.strip().lower()
            m = re.match(r"^([a-z_0-9]*)\s*(?:\((.*)\))?", text)
            name = m.group(1)
            args = [a.strip() for a in m.group(2).split(",")] if m.group(2) else []
            if name in _UNSUPPORTED_TYPES:
                raise Unsupported(f"oracle does not support type {type_text}")
            if name == "string":
                if args and int(args[0]) <= 4000:
                    return f"VARCHAR2({args[0]} CHAR)"
                return "CLOB"
            if name == "char":
                return f"CHAR({args[0]} CHAR)"
            if name == "decimal":
                return f"NUMBER({','.join(args)})"
            if name == "binary":
                if args and int(args[0]) <= 2000:
                    return f"RAW({args[0]})"
                return "BLOB"
            if name in _SIMPLE_TYPES:
                return _SIMPLE_TYPES[name]
            return super().render_type(type_text)

        def normalize_physical(self, text):
            t = super().normalize_physical(text)
            t = re.sub(r"^NUMBER\((\d+),0\)$", r"NUMBER(\1)", t)
            t = re.sub(r"^TIMESTAMP\(6\)\s*", "TIMESTAMP ", t).strip()
            return t

        def logical_type(self, physical):
            text = self.normalize_physical(physical)
            for pattern, template in _LOGICAL:
                m = re.fullmatch(pattern, text)
                if m:
                    return m.expand(template)
            return super().logical_type(physical)

        # ---- defaults ----------------------------------------------------

        def render_default(self, text):
            if text in _BOOL_DEFAULTS:
                return _BOOL_DEFAULTS[text]
            return super().render_default(text)

        def normalize_default(self, raw):
            if raw is not None:
                raw = raw.strip()
                mapped = _DEFAULT_MAP.get(raw.upper())
                if mapped:
                    return mapped
            return super().normalize_default(raw)

        # ---- constraints -------------------------------------------------

        def constraint_body(self, kind, k, mode="native"):
            if kind != "foreign_key":
                return super().constraint_body(kind, k, mode)
            on_delete = _get(k, "on_delete")
            on_update = _get(k, "on_update")
            if on_update != "no_action":
                raise Unsupported(f"oracle does not support ON UPDATE {on_update}")
            if on_delete == "set_default":
                raise Unsupported("oracle does not support ON DELETE SET DEFAULT")
            body = super().constraint_body(
                kind, _replace(k, on_delete="no_action", on_update="no_action"), mode
            )
            if on_delete in _FK_DELETE:
                body += " ON DELETE " + _FK_DELETE[on_delete]
            return body

        # ---- physical options --------------------------------------------

        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                rule = _PHYSICAL.get(key)
                if rule is None:
                    messages.append(f"unknown physical option {key}")
                elif not rule[0](value):
                    messages.append(f"{key} must be {rule[1]}")
            return messages

        def table_options(self, node):
            opts = (_get(node, "physical") or {}).get("oracle") or {}
            out = ""
            if "pctfree" in opts:
                out += f" PCTFREE {opts['pctfree']}"
            if "compress" in opts:
                out += " COMPRESS" if opts["compress"] else " NOCOMPRESS"
            if "tablespace" in opts:
                out += f" TABLESPACE {opts['tablespace']}"
            return out

        # ---- statements --------------------------------------------------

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
            value = "NULL" if default is None else self.render_default(default)
            return [f"ALTER TABLE {self.relation(n)} MODIFY ({col} DEFAULT {value})"]

        def rename_table(self, n, new_name):
            return [
                f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"
            ]

        def drop_table(self, n):
            return [f"DROP TABLE {self.relation(n)} CASCADE CONSTRAINTS"]

        def create_index(self, n, i):
            name = self.quote_identifier(_get(i, "name"))
            schema = self.quote_identifier(_get(n, "schema"))
            return [
                s.replace(f"INDEX {name} ON ", f"INDEX {schema}.{name} ON ", 1)
                for s in super().create_index(n, i)
            ]

        def limit_query(self, sql, n):
            return f"SELECT * FROM ({sql}) dmt_s FETCH FIRST {n} ROWS ONLY"

        def _privilege(self, n, g, verb, prep):
            priv = _get(g, "privilege")
            text = "ALL PRIVILEGES" if priv == "all" else priv.upper()
            rel = self.relation(n)
            return [
                f"{verb} {text} ON {rel} {prep} {self.quote_identifier(role)}"
                for role in _get(g, "to")
            ]

        def grant(self, n, g):
            return self._privilege(n, g, "GRANT", "TO")

        def revoke(self, n, g):
            return self._privilege(n, g, "REVOKE", "FROM")

        # ---- introspection -----------------------------------------------

        def introspection_queries(self, schemas, database=None):
            owners = ", ".join(self.string_literal(s.upper()) for s in schemas)
            tables = (
                'SELECT t.owner AS "table_schema", t.table_name AS "table_name", '
                'c.comments AS "comment" '
                "FROM all_tables t "
                "LEFT JOIN all_tab_comments c ON c.owner = t.owner AND c.table_name = t.table_name "
                f"WHERE UPPER(t.owner) IN ({owners})"
            )
            columns = (
                'SELECT c.owner AS "table_schema", c.table_name AS "table_name", '
                'c.column_name AS "column_name", c.column_id AS "ordinal_position", '
                "CASE "
                "WHEN c.data_type IN ('VARCHAR2', 'CHAR') AND c.char_used = 'C' "
                "THEN c.data_type || '(' || c.char_length || ' CHAR)' "
                "WHEN c.data_type = 'NUMBER' AND c.data_precision IS NOT NULL "
                "THEN 'NUMBER(' || c.data_precision || "
                "CASE WHEN c.data_scale > 0 THEN ',' || c.data_scale ELSE '' END || ')' "
                "WHEN c.data_type = 'RAW' THEN 'RAW(' || c.data_length || ')' "
                "WHEN c.data_type = 'FLOAT' THEN 'FLOAT(' || c.data_precision || ')' "
                'ELSE c.data_type END AS "data_type", '
                "CASE WHEN c.nullable = 'Y' THEN 'YES' ELSE 'NO' END AS \"is_nullable\", "
                'c.data_default AS "column_default", '
                'cc.comments AS "comment", '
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
                "JOIN all_cons_columns kc ON kc.owner = k.owner "
                "AND kc.constraint_name = k.constraint_name AND kc.table_name = k.table_name "
                "WHERE k.constraint_type IN ('P', 'U') "
                f"AND UPPER(k.owner) IN ({owners})"
            )
            foreign_keys = (
                'SELECT k.owner AS "table_schema", k.table_name AS "table_name", '
                'k.constraint_name AS "constraint_name", '
                'kc.column_name AS "column_name", kc.position AS "ordinal_position", '
                'r.owner AS "ref_schema", r.table_name AS "ref_table", '
                'rc.column_name AS "ref_column", '
                'k.delete_rule AS "on_delete", '
                "'NO ACTION' AS \"on_update\" "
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
                'k.search_condition_vc AS "check_clause" '
                "FROM all_constraints k "
                "WHERE k.constraint_type = 'C' "
                "AND NOT (k.generated = 'GENERATED NAME' "
                "AND k.search_condition_vc LIKE '%IS NOT NULL') "
                f"AND UPPER(k.owner) IN ({owners})"
            )
            indexes = (
                'SELECT i.table_owner AS "table_schema", i.table_name AS "table_name", '
                'i.index_name AS "index_name", '
                "CASE WHEN i.uniqueness = 'UNIQUE' THEN 'YES' ELSE 'NO' END AS \"is_unique\", "
                'ic.column_name AS "column_name", ic.column_position AS "ordinal_position" '
                "FROM all_indexes i "
                "JOIN all_ind_columns ic ON ic.index_owner = i.owner "
                "AND ic.index_name = i.index_name "
                f"WHERE UPPER(i.table_owner) IN ({owners}) "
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

    _CLASSES[core] = OracleDialect
    return OracleDialect


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError(f"oracle has no variant {variant}")
    cls = _oracle_class(_load_dependency("dialect-core", "dialect_core", repo_root))
    globals()["OracleDialect"] = cls
    return cls(quoting=quoting)


def __getattr__(name):
    if name == "OracleDialect":
        return _oracle_class(_load_dependency("dialect-core", "dialect_core", None))
    raise AttributeError(name)
