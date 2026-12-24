"""Amazon Redshift dialect for dmt.

Renders dmt models as Redshift DDL (primary, unique and foreign keys as
informational constraints, checks left to integrity tests), maps logical
types to Redshift types and back, applies distribution and sort keys, and
reads a schema's actual state from Redshift's catalog.
"""

import importlib.util
import os
import re
import sys

_CORE_NAME = "dialect_core"
_CORE_SLUG = "dialect-core"

_MAX_VARCHAR = 65535

_SIMPLE_TYPES = {
    "string": "VARCHAR(65535)",
    "binary": "VARBYTE(65535)",
    "timestamp_tz": "TIMESTAMPTZ",
    "json": "SUPER",
    "uuid": "CHAR(36)",
    "geography": "GEOGRAPHY",
}

_FIXED_LOGICAL = {
    "VARCHAR(65535)": "string",
    "SUPER": "json",
    "VARBYTE(65535)": "binary",
    "TIMESTAMPTZ": "timestamp_tz",
    "DOUBLE PRECISION": "float64",
    "REAL": "float32",
}

_PHYSICAL_RENAMES = [
    ("CHARACTER VARYING", "VARCHAR"),
    ("CHARACTER", "CHAR"),
    ("NUMERIC", "DECIMAL"),
    ("INT4", "INTEGER"),
    ("INT8", "BIGINT"),
    ("INT2", "SMALLINT"),
    ("INT", "INTEGER"),
    ("FLOAT8", "DOUBLE PRECISION"),
    ("FLOAT4", "REAL"),
    ("FLOAT", "DOUBLE PRECISION"),
    ("BOOL", "BOOLEAN"),
    ("TIMESTAMP WITHOUT TIME ZONE", "TIMESTAMP"),
    ("TIMESTAMP WITH TIME ZONE", "TIMESTAMPTZ"),
    ("VARBINARY", "VARBYTE"),
    ("BINARY VARYING", "VARBYTE"),
]

_DISTSTYLES = ("auto", "even", "key", "all")
_SORTKEY_STYLES = ("compound", "interleaved")
_KEY_KINDS = ("primary_key", "unique", "foreign_key")


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _module_file(directory, module_name):
    flat = os.path.join(directory, module_name + ".py")
    if os.path.isfile(flat):
        return flat, False
    return os.path.join(directory, module_name, "__init__.py"), True


def _load_dependency(module_name, slug, repo_root):
    directory = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            directory = candidate
    if directory is None:
        directory = os.path.join(_tool_root(), "gen", slug)
    path, is_package = _module_file(directory, module_name)
    real = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == real:
            return existing
    if is_package:
        spec = importlib.util.spec_from_file_location(
            module_name, path, submodule_search_locations=[os.path.dirname(path)]
        )
    else:
        spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_CLASSES = {}


def _build_class(core):
    base = core.BaseDialect
    unsupported = core.UnsupportedOperation

    class RedshiftDialect(base):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "redshift"
            self.variant = None
            self.capabilities = core.Capabilities(
                dialect="redshift",
                modes={
                    "primary_key": ["informational"],
                    "unique": ["informational"],
                    "foreign_key": ["informational"],
                    "check": [],
                },
                defaults={
                    "primary_key": "informational",
                    "unique": "informational",
                    "foreign_key": "informational",
                    "check": "test",
                },
                inline={
                    "primary_key": True,
                    "unique": True,
                    "foreign_key": True,
                    "check": False,
                },
                alter_add={
                    "primary_key": True,
                    "unique": True,
                    "foreign_key": True,
                    "check": False,
                },
                fk_actions=False,
                transactional_ddl=False,
                indexes=False,
                max_identifier_length=127,
            )

        # -- identifiers -------------------------------------------------

        def fold_identifier(self, name):
            return name.lower()

        # -- types -------------------------------------------------------

        def render_type(self, type_text):
            t = type_text.strip().lower()
            if t in _SIMPLE_TYPES:
                return _SIMPLE_TYPES[t]
            m = re.fullmatch(r"(string|binary)\((\d+)\)", t)
            if m:
                n = int(m.group(2))
                if m.group(1) == "string":
                    if n > _MAX_VARCHAR:
                        raise unsupported(
                            "redshift VARCHAR is limited to %d characters, got string(%d)"
                            % (_MAX_VARCHAR, n)
                        )
                    return "VARCHAR(%d)" % n
                return "VARBYTE(%d)" % n
            if re.match(r"(array|struct)\b", t):
                return "SUPER"
            return super().render_type(type_text)

        def normalize_physical(self, text):
            text = super().normalize_physical(text)
            for old, new in _PHYSICAL_RENAMES:
                if text == old or text.startswith(old + "("):
                    return new + text[len(old):]
            return text

        def logical_type(self, physical):
            p = self.normalize_physical(physical)
            if p in _FIXED_LOGICAL:
                return _FIXED_LOGICAL[p]
            m = re.fullmatch(r"(VARCHAR|VARBYTE)\((\d+)\)", p)
            if m:
                kind = "string" if m.group(1) == "VARCHAR" else "binary"
                return "%s(%s)" % (kind, m.group(2))
            return super().logical_type(p)

        # -- renderers ---------------------------------------------------

        def identity_clause(self, column):
            return "IDENTITY(1,1)"

        def mode_suffix(self, kind, mode):
            if mode == "informational":
                return ""
            return super().mode_suffix(kind, mode)

        def alter_column_type(self, n, c, *, old=None):
            if old is None:
                raise unsupported(
                    "redshift cannot change the type of column %s without its previous type"
                    % _get(c, "name")
                )
            old_type = self.render_type(_get(old, "type"))
            new_type = self.render_type(_get(c, "type"))
            if old_type.startswith("VARCHAR") and new_type.startswith("VARCHAR"):
                return [
                    "ALTER TABLE %s ALTER COLUMN %s TYPE %s"
                    % (self.relation(n), self.quote_identifier(_get(c, "name")), new_type)
                ]
            raise unsupported(
                "redshift cannot change column %s from %s to %s"
                % (_get(c, "name"), old_type, new_type)
            )

        def alter_column_nullable(self, n, c):
            raise unsupported(
                "redshift cannot change the nullability of column %s" % _get(c, "name")
            )

        def alter_column_default(self, n, c):
            raise unsupported(
                "redshift cannot change the default of column %s" % _get(c, "name")
            )

        # -- physical options --------------------------------------------

        def validate_physical(self, options):
            messages = []
            for key, value in options.items():
                if key == "diststyle":
                    if value not in _DISTSTYLES:
                        messages.append("diststyle must be one of auto, even, key, all")
                elif key == "distkey":
                    if not isinstance(value, str):
                        messages.append("distkey must be a column name")
                elif key == "sortkey":
                    if not (
                        isinstance(value, list)
                        and value
                        and all(isinstance(v, str) for v in value)
                    ):
                        messages.append("sortkey must be a non-empty list of column names")
                elif key == "sortkey_style":
                    if value not in _SORTKEY_STYLES:
                        messages.append("sortkey_style must be compound or interleaved")
                elif key == "backup":
                    if not isinstance(value, bool):
                        messages.append("backup must be a bool")
                else:
                    messages.append("unknown physical option %s" % key)
            if "distkey" in options and options.get("diststyle", "key") != "key":
                messages.append("distkey requires diststyle key")
            return messages

        def table_options(self, node):
            physical = _get(node, "physical") or {}
            opts = _get(physical, "redshift") or {}
            parts = []
            if "diststyle" in opts:
                parts.append(" DISTSTYLE %s" % opts["diststyle"].upper())
            if "distkey" in opts:
                parts.append(" DISTKEY (%s)" % self.quote_identifier(opts["distkey"]))
            if "sortkey" in opts:
                style = opts.get("sortkey_style", "compound")
                cols = ", ".join(self.quote_identifier(c) for c in opts["sortkey"])
                parts.append(" %s SORTKEY (%s)" % (style.upper(), cols))
            if opts.get("backup") is False:
                parts.append(" BACKUP NO")
            return "".join(parts)

        # -- introspection -----------------------------------------------

        def introspection_queries(self, schemas, database=None):
            in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
            tables = (
                "SELECT t.table_schema, t.table_name, d.description AS comment"
                " FROM information_schema.tables t"
                " LEFT JOIN pg_catalog.pg_namespace n ON n.nspname = t.table_schema"
                " LEFT JOIN pg_catalog.pg_class c"
                " ON c.relnamespace = n.oid AND c.relname = t.table_name"
                " LEFT JOIN pg_catalog.pg_description d"
                " ON d.objoid = c.oid AND d.objsubid = 0"
                " WHERE t.table_type = 'BASE TABLE'"
                " AND LOWER(t.table_schema) IN (%s)" % in_list
            )
            identity = "ad.adsrc LIKE '\"identity\"%'"
            columns = (
                "SELECT col.table_schema, col.table_name, col.column_name,"
                " col.ordinal_position,"
                " CASE WHEN col.character_maximum_length IS NOT NULL"
                " THEN col.data_type || '(' || col.character_maximum_length || ')'"
                " WHEN col.data_type IN ('numeric', 'decimal')"
                " AND col.numeric_precision IS NOT NULL"
                " THEN col.data_type || '(' || col.numeric_precision || ','"
                " || col.numeric_scale || ')'"
                " ELSE col.data_type END AS data_type,"
                " col.is_nullable,"
                " CASE WHEN " + identity + " THEN NULL"
                " ELSE col.column_default END AS column_default,"
                " d.description AS comment,"
                " CASE WHEN " + identity + " THEN 'YES' ELSE 'NO' END AS is_identity"
                " FROM information_schema.columns col"
                " LEFT JOIN pg_catalog.pg_namespace n ON n.nspname = col.table_schema"
                " LEFT JOIN pg_catalog.pg_class c"
                " ON c.relnamespace = n.oid AND c.relname = col.table_name"
                " LEFT JOIN pg_catalog.pg_attribute a"
                " ON a.attrelid = c.oid AND a.attname = col.column_name"
                " LEFT JOIN pg_catalog.pg_attrdef ad"
                " ON ad.adrelid = c.oid AND ad.adnum = a.attnum"
                " LEFT JOIN pg_catalog.pg_description d"
                " ON d.objoid = c.oid AND d.objsubid = a.attnum"
                " WHERE LOWER(col.table_schema) IN (%s)" % in_list
            )
            key_constraints = (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name,"
                " tc.constraint_type, kcu.column_name, kcu.ordinal_position"
                " FROM information_schema.table_constraints tc"
                " JOIN information_schema.key_column_usage kcu"
                " ON kcu.constraint_schema = tc.constraint_schema"
                " AND kcu.constraint_name = tc.constraint_name"
                " AND kcu.table_schema = tc.table_schema"
                " AND kcu.table_name = tc.table_name"
                " WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE')"
                " AND LOWER(tc.table_schema) IN (%s)" % in_list
            )
            foreign_keys = (
                "SELECT kcu.table_schema, kcu.table_name, rc.constraint_name,"
                " kcu.column_name, kcu.ordinal_position,"
                " rk.table_schema AS ref_schema, rk.table_name AS ref_table,"
                " rk.column_name AS ref_column,"
                " rc.delete_rule AS on_delete, rc.update_rule AS on_update"
                " FROM information_schema.referential_constraints rc"
                " JOIN information_schema.key_column_usage kcu"
                " ON kcu.constraint_schema = rc.constraint_schema"
                " AND kcu.constraint_name = rc.constraint_name"
                " JOIN information_schema.key_column_usage rk"
                " ON rk.constraint_schema = rc.unique_constraint_schema"
                " AND rk.constraint_name = rc.unique_constraint_name"
                " AND rk.ordinal_position = kcu.position_in_unique_constraint"
                " WHERE LOWER(kcu.table_schema) IN (%s)" % in_list
            )
            checks = (
                "SELECT NULL AS table_schema, NULL AS table_name,"
                " NULL AS constraint_name, NULL AS check_clause"
                " WHERE 1 = 0"
            )
            indexes = (
                "SELECT NULL AS table_schema, NULL AS table_name,"
                " NULL AS index_name, NULL AS is_unique,"
                " NULL AS column_name, NULL AS ordinal_position"
                " WHERE 1 = 0"
            )
            return {
                "tables": tables,
                "columns": columns,
                "key_constraints": key_constraints,
                "foreign_keys": foreign_keys,
                "checks": checks,
                "indexes": indexes,
            }

    RedshiftDialect.__module__ = __name__
    RedshiftDialect.__qualname__ = "RedshiftDialect"
    return RedshiftDialect


def _class_for(core):
    cls = _CLASSES.get(id(core))
    if cls is None:
        cls = _build_class(core)
        _CLASSES[id(core)] = cls
    globals()["RedshiftDialect"] = cls
    return cls


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("unknown redshift variant %s" % variant)
    core = _load_dependency(_CORE_NAME, _CORE_SLUG, repo_root)
    cls = _class_for(core)
    return cls(quoting=quoting)


def __getattr__(name):
    if name == "RedshiftDialect":
        return _class_for(_load_dependency(_CORE_NAME, _CORE_SLUG, None))
    raise AttributeError("module %r has no attribute %r" % (__name__, name))
