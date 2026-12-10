"""Oracle dialect: Oracle Database DDL, type mapping and ALL_ dictionary introspection."""

import dataclasses
import importlib.util
import os
import re
import sys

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

_UNSUPPORTED_TYPES = ("time", "array", "struct", "geography")

_FIXED_LOGICAL = {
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

_PATTERN_LOGICAL = (
    (r"NUMBER\((\d+)\)", "decimal({0},0)"),
    (r"NUMBER\((\d+),(\d+)\)", "decimal({0},{1})"),
    (r"VARCHAR2\((\d+) CHAR\)", "string({0})"),
    (r"CHAR\((\d+) CHAR\)", "char({0})"),
    (r"RAW\((\d+)\)", "binary({0})"),
)

_ORACLE_DEFAULTS = {
    "SYSDATE": "current_date",
    "CURRENT_DATE": "current_date",
    "SYSTIMESTAMP": "current_timestamp",
    "CURRENT_TIMESTAMP": "current_timestamp",
}

_BOOL_DEFAULTS = {"true": "1", "false": "0"}

_ON_DELETE = {"cascade": " ON DELETE CASCADE", "set_null": " ON DELETE SET NULL"}

_CLASSES = {}


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen":
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _load_core(repo_root):
    directory = os.path.join(str(repo_root), "gen", "dialect-core")
    if repo_root is None or not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", "dialect-core")
    path = os.path.join(directory, "dialect_core.py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(directory, "dialect_core", "__init__.py")
        locations = [os.path.dirname(path)]
    existing = sys.modules.get("dialect_core")
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        "dialect_core", path, submodule_search_locations=locations)
    module = importlib.util.module_from_spec(spec)
    sys.modules["dialect_core"] = module
    spec.loader.exec_module(module)
    return module


def _build_class(core):
    UnsupportedOperation = core.UnsupportedOperation

    class OracleDialect(core.BaseDialect):
        name = "oracle"
        variant = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "oracle"
            self.variant = None
            self.capabilities = core.Capabilities(
                dialect="oracle", transactional_ddl=False, max_identifier_length=128)

        # ---- types -------------------------------------------------------
        def render_type(self, type_text):
            text = str(type_text).strip()
            kind = re.match(r"[A-Za-z0-9_]*", text).group(0).lower()
            args = [int(a) for a in re.findall(r"\d+", text[len(kind):])]
            if kind in _UNSUPPORTED_TYPES:
                raise UnsupportedOperation(f"oracle does not support type {text}")
            if kind == "string":
                if args and args[0] <= 4000:
                    return f"VARCHAR2({args[0]} CHAR)"
                return "CLOB"
            if kind == "binary":
                if args and args[0] <= 2000:
                    return f"RAW({args[0]})"
                return "BLOB"
            if kind == "char":
                return f"CHAR({args[0]} CHAR)"
            if kind == "decimal":
                return f"NUMBER({args[0]},{args[1]})"
            return _FIXED_TYPES[kind]

        def normalize_physical(self, text):
            t = super().normalize_physical(text)
            t = re.sub(r"^NUMBER\((\d+),0\)$", r"NUMBER(\1)", t)
            return re.sub(r"^TIMESTAMP\(6\)", "TIMESTAMP", t)

        def logical_type(self, physical):
            p = self.normalize_physical(physical)
            if p in _FIXED_LOGICAL:
                return _FIXED_LOGICAL[p]
            for pattern, fmt in _PATTERN_LOGICAL:
                m = re.fullmatch(pattern, p)
                if m:
                    return fmt.format(*m.groups())
            return super().logical_type(p)

        # ---- defaults ----------------------------------------------------
        def render_default(self, text):
            if text in _BOOL_DEFAULTS:
                return _BOOL_DEFAULTS[text]
            return super().render_default(text)

        def normalize_default(self, raw):
            if raw is None:
                return None
            t = str(raw).strip()
            return super().normalize_default(_ORACLE_DEFAULTS.get(t.upper(), t))

        # ---- constraints -------------------------------------------------
        def constraint_body(self, kind, k, mode="native"):
            if kind != "foreign_key":
                return super().constraint_body(kind, k, mode)
            if k.on_delete == "set_default":
                raise UnsupportedOperation(
                    f"oracle does not support ON DELETE SET DEFAULT ({k.name})")
            if k.on_update != "no_action":
                raise UnsupportedOperation(
                    f"oracle does not support ON UPDATE actions ({k.name})")
            plain = dataclasses.replace(k, on_delete="no_action")
            body = super().constraint_body(kind, plain, mode)
            return body + _ON_DELETE.get(k.on_delete, "")

        # ---- physical options --------------------------------------------
        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                if key == "tablespace":
                    if not isinstance(value, str):
                        messages.append("tablespace must be a string")
                elif key == "compress":
                    if not isinstance(value, bool):
                        messages.append("compress must be a boolean")
                elif key == "pctfree":
                    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 99:
                        messages.append("pctfree must be an integer between 0 and 99")
                else:
                    messages.append(f"unknown physical option {key}")
            return messages

        def table_options(self, node):
            options = node.physical.get("oracle", {})
            out = ""
            if "pctfree" in options:
                out += f" PCTFREE {options['pctfree']}"
            if "compress" in options:
                out += " COMPRESS" if options["compress"] else " NOCOMPRESS"
            if "tablespace" in options:
                out += f" TABLESPACE {self.quote_identifier(options['tablespace'])}"
            return out

        # ---- statements --------------------------------------------------
        def create_schema(self, schema, database=None):
            return []

        def add_column(self, n, c):
            return [f"ALTER TABLE {self.relation(n)} ADD ({self.column_definition(c)})"]

        def alter_column_type(self, n, c, *, old=None):
            return [f"ALTER TABLE {self.relation(n)} MODIFY "
                    f"({self.quote_identifier(c.name)} {self.render_type(c.type)})"]

        def alter_column_nullable(self, n, c):
            null = "NULL" if c.nullable else "NOT NULL"
            return [f"ALTER TABLE {self.relation(n)} MODIFY ({self.quote_identifier(c.name)} {null})"]

        def alter_column_default(self, n, c):
            default = "NULL" if c.default is None else self.render_default(c.default)
            return [f"ALTER TABLE {self.relation(n)} MODIFY "
                    f"({self.quote_identifier(c.name)} DEFAULT {default})"]

        def rename_table(self, n, new_name):
            return [f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"]

        def drop_table(self, n):
            return [f"DROP TABLE {self.relation(n)} CASCADE CONSTRAINTS"]

        def create_index(self, n, i):
            name = self.quote_identifier(i.name)
            qualified = f"{self.quote_identifier(n.schema)}.{name}"
            return [s.replace(f"INDEX {name} ON ", f"INDEX {qualified} ON ", 1)
                    for s in super().create_index(n, i)]

        def limit_query(self, sql, n):
            return f"SELECT * FROM ({sql}) dmt_s FETCH FIRST {int(n)} ROWS ONLY"

        def grant(self, n, g):
            return [s.replace(" ON TABLE ", " ON ", 1) for s in super().grant(n, g)]

        def revoke(self, n, g):
            return [s.replace(" ON TABLE ", " ON ", 1) for s in super().revoke(n, g)]

        # ---- introspection -----------------------------------------------
        def introspection_queries(self, schemas, database=None):
            owners = ", ".join(self.string_literal(str(s).upper()) for s in schemas)

            def scoped(view):
                return f"(SELECT * FROM {view} WHERE UPPER(owner) IN ({owners}))"

            data_type = (
                "CASE"
                " WHEN c.data_type IN ('VARCHAR2', 'CHAR') AND c.char_used = 'C'"
                " THEN c.data_type || '(' || c.char_length || ' CHAR)'"
                " WHEN c.data_type IN ('VARCHAR2', 'CHAR')"
                " THEN c.data_type || '(' || c.data_length || ')'"
                " WHEN c.data_type = 'NUMBER' AND c.data_precision IS NOT NULL AND c.data_scale <> 0"
                " THEN 'NUMBER(' || c.data_precision || ',' || c.data_scale || ')'"
                " WHEN c.data_type = 'NUMBER' AND c.data_precision IS NOT NULL"
                " THEN 'NUMBER(' || c.data_precision || ')'"
                " WHEN c.data_type = 'FLOAT' THEN 'FLOAT(' || c.data_precision || ')'"
                " WHEN c.data_type = 'RAW' THEN 'RAW(' || c.data_length || ')'"
                " ELSE c.data_type END"
            )
            return {
                "tables": (
                    'SELECT t.owner AS "table_schema", t.table_name AS "table_name",'
                    ' tc.comments AS "comment"'
                    f" FROM {scoped('all_tables')} t"
                    " LEFT JOIN all_tab_comments tc"
                    " ON tc.owner = t.owner AND tc.table_name = t.table_name"
                ),
                "columns": (
                    'SELECT c.owner AS "table_schema", c.table_name AS "table_name",'
                    ' c.column_name AS "column_name", c.column_id AS "ordinal_position",'
                    f' {data_type} AS "data_type",'
                    " CASE c.nullable WHEN 'Y' THEN 'YES' ELSE 'NO' END AS \"is_nullable\","
                    ' c.data_default AS "column_default", cc.comments AS "comment",'
                    ' c.identity_column AS "is_identity"'
                    f" FROM {scoped('all_tab_columns')} c"
                    " JOIN all_tables t ON t.owner = c.owner AND t.table_name = c.table_name"
                    " LEFT JOIN all_col_comments cc ON cc.owner = c.owner"
                    " AND cc.table_name = c.table_name AND cc.column_name = c.column_name"
                ),
                "key_constraints": (
                    'SELECT k.owner AS "table_schema", k.table_name AS "table_name",'
                    ' k.constraint_name AS "constraint_name",'
                    " CASE k.constraint_type WHEN 'P' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END"
                    ' AS "constraint_type",'
                    ' kc.column_name AS "column_name", kc.position AS "ordinal_position"'
                    f" FROM {scoped('all_constraints')} k"
                    " JOIN all_cons_columns kc ON kc.owner = k.owner"
                    " AND kc.constraint_name = k.constraint_name"
                    " WHERE k.constraint_type IN ('P', 'U')"
                ),
                "foreign_keys": (
                    'SELECT f.owner AS "table_schema", f.table_name AS "table_name",'
                    ' f.constraint_name AS "constraint_name", fc.column_name AS "column_name",'
                    ' fc.position AS "ordinal_position", r.owner AS "ref_schema",'
                    ' r.table_name AS "ref_table", rc.column_name AS "ref_column",'
                    " f.delete_rule AS \"on_delete\", 'NO ACTION' AS \"on_update\""
                    f" FROM {scoped('all_constraints')} f"
                    " JOIN all_cons_columns fc ON fc.owner = f.owner"
                    " AND fc.constraint_name = f.constraint_name"
                    " JOIN all_constraints r ON r.owner = f.r_owner"
                    " AND r.constraint_name = f.r_constraint_name"
                    " JOIN all_cons_columns rc ON rc.owner = r.owner"
                    " AND rc.constraint_name = r.constraint_name AND rc.position = fc.position"
                    " WHERE f.constraint_type = 'R'"
                ),
                "checks": (
                    'SELECT ck.owner AS "table_schema", ck.table_name AS "table_name",'
                    ' ck.constraint_name AS "constraint_name",'
                    ' ck.search_condition_vc AS "check_clause"'
                    f" FROM {scoped('all_constraints')} ck"
                    " WHERE ck.constraint_type = 'C'"
                    " AND NOT (ck.generated = 'GENERATED NAME'"
                    " AND ck.search_condition_vc LIKE '% IS NOT NULL')"
                ),
                "indexes": (
                    'SELECT i.table_owner AS "table_schema", i.table_name AS "table_name",'
                    ' i.index_name AS "index_name",'
                    " CASE i.uniqueness WHEN 'UNIQUE' THEN 1 ELSE 0 END AS \"is_unique\","
                    ' ic.column_name AS "column_name", ic.column_position AS "ordinal_position"'
                    f" FROM {scoped('all_indexes')} i"
                    " JOIN all_ind_columns ic ON ic.index_owner = i.owner"
                    " AND ic.index_name = i.index_name"
                    " WHERE NOT EXISTS (SELECT 1 FROM all_constraints x"
                    " WHERE x.index_owner = i.owner AND x.index_name = i.index_name)"
                ),
            }

    OracleDialect.__module__ = __name__
    OracleDialect.__qualname__ = "OracleDialect"
    return OracleDialect


def _oracle_class(core):
    cls = _CLASSES.get(core)
    if cls is None:
        cls = _CLASSES[core] = _build_class(core)
    return cls


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError(f"oracle dialect has no variant {variant!r}")
    return _oracle_class(_load_core(repo_root))(quoting=quoting)


def __getattr__(name):
    if name == "OracleDialect":
        return _oracle_class(_load_core(None))
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
