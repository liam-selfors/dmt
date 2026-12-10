"""Amazon Redshift dialect for dmt.

Renders dmt models as Redshift DDL (keys declared as informational
constraints, checks left to integrity tests), maps logical types to
Redshift types and back, applies distribution and sort keys, and reads a
schema's actual state from Redshift's catalog.
"""
import importlib.util
import os
import re
import sys

_CORE_SLUG = "dialect-core"
_CORE_MODULE = "dialect_core"
_MAX_VARCHAR = 65535

_FIXED_TYPES = {
    "json": "SUPER",
    "array": "SUPER",
    "struct": "SUPER",
    "uuid": "CHAR(36)",
    "geography": "GEOGRAPHY",
    "timestamp_tz": "TIMESTAMPTZ",
}

_PHYSICAL_ALIASES = {
    "CHARACTER VARYING": "VARCHAR",
    "CHARACTER": "CHAR",
    "NUMERIC": "DECIMAL",
    "INT": "INTEGER",
    "INT4": "INTEGER",
    "INT8": "BIGINT",
    "INT2": "SMALLINT",
    "FLOAT8": "DOUBLE PRECISION",
    "FLOAT": "DOUBLE PRECISION",
    "FLOAT4": "REAL",
    "BOOL": "BOOLEAN",
    "TIMESTAMP WITHOUT TIME ZONE": "TIMESTAMP",
    "TIMESTAMP WITH TIME ZONE": "TIMESTAMPTZ",
    "VARBINARY": "VARBYTE",
    "BINARY VARYING": "VARBYTE",
}

_LOGICAL_FIXED = {
    "VARCHAR(65535)": "string",
    "SUPER": "json",
    "VARBYTE(65535)": "binary",
    "TIMESTAMPTZ": "timestamp_tz",
    "DOUBLE PRECISION": "float64",
    "REAL": "float32",
}

_DISTSTYLES = ("auto", "even", "key", "all")
_SORTKEY_STYLES = ("compound", "interleaved")


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen":
        parent = os.path.dirname(path)
        if parent == path:
            raise ImportError("no directory named gen above " + __file__)
        path = parent
    return os.path.dirname(path)


def _load_dependency(repo_root, slug, module_name):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    package_dir = None
    if not os.path.isfile(path):
        package_dir = os.path.join(base, module_name)
        path = os.path.join(package_dir, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    if package_dir is None:
        spec = importlib.util.spec_from_file_location(module_name, path)
    else:
        spec = importlib.util.spec_from_file_location(
            module_name, path, submodule_search_locations=[os.path.dirname(path)]
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class _RedshiftMixin:
    """Redshift overrides of the dialect-core BaseDialect."""

    _core = None

    def __init__(self, *, quoting=False):
        super().__init__(quoting=quoting)
        core = self._core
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

    # ------------------------------------------------------------ types

    def render_type(self, type_text):
        m = re.match(r"\s*([a-z_0-9]+)\s*(?:\((.*)\))?", type_text.lower())
        name, arg = m.group(1), m.group(2)
        if name in _FIXED_TYPES:
            return _FIXED_TYPES[name]
        if name == "string":
            if arg is None:
                return "VARCHAR(%d)" % _MAX_VARCHAR
            length = int(arg)
            if length > _MAX_VARCHAR:
                raise self._core.UnsupportedOperation(
                    "redshift VARCHAR length %d exceeds %d" % (length, _MAX_VARCHAR)
                )
            return "VARCHAR(%d)" % length
        if name == "binary":
            if arg is None:
                return "VARBYTE(%d)" % _MAX_VARCHAR
            return "VARBYTE(%d)" % int(arg)
        return super().render_type(type_text)

    def normalize_physical(self, text):
        normalized = super().normalize_physical(text)
        i = normalized.find("(")
        if i < 0:
            head, tail = normalized, ""
        else:
            head, tail = normalized[:i], normalized[i:]
        return _PHYSICAL_ALIASES.get(head, head) + tail

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        if p in _LOGICAL_FIXED:
            return _LOGICAL_FIXED[p]
        m = re.fullmatch(r"VARCHAR\((\d+)\)", p)
        if m:
            return "string(%s)" % m.group(1)
        m = re.fullmatch(r"VARBYTE\((\d+)\)", p)
        if m:
            return "binary(%s)" % m.group(1)
        return super().logical_type(p)

    # -------------------------------------------------------- renderers

    def identity_clause(self, column):
        return "IDENTITY(1,1)"

    def mode_suffix(self, kind, mode):
        if mode == "informational":
            return ""
        return super().mode_suffix(kind, mode)

    def alter_column_type(self, n, c, *, old=None):
        new_type = self.render_type(_get(c, "type"))
        old_type = None if old is None else self.render_type(_get(old, "type"))
        if not (str(old_type).startswith("VARCHAR(") and new_type.startswith("VARCHAR(")):
            raise self._core.UnsupportedOperation(
                "redshift cannot change the type of column %s from %s to %s"
                % (_get(c, "name"), old_type, new_type)
            )
        return [
            "ALTER TABLE %s ALTER COLUMN %s TYPE %s"
            % (self.relation(n), self.quote_identifier(_get(c, "name")), new_type)
        ]

    def alter_column_nullable(self, n, c):
        raise self._core.UnsupportedOperation(
            "redshift cannot change the nullability of column %s" % _get(c, "name")
        )

    def alter_column_default(self, n, c):
        raise self._core.UnsupportedOperation(
            "redshift cannot change the default of column %s" % _get(c, "name")
        )

    # ------------------------------------------------- physical options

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
                    and all(isinstance(col, str) for col in value)
                ):
                    messages.append("sortkey must be a non-empty list of column names")
            elif key == "sortkey_style":
                if value not in _SORTKEY_STYLES:
                    messages.append("sortkey_style must be one of compound, interleaved")
            elif key == "backup":
                if not isinstance(value, bool):
                    messages.append("backup must be a boolean")
            else:
                messages.append("unknown physical option %s" % key)
        if "distkey" in options and "diststyle" in options and options["diststyle"] != "key":
            messages.append("distkey requires diststyle key")
        return messages

    def table_options(self, node):
        opts = _get(_get(node, "physical", {}), "redshift", {})
        out = ""
        if "diststyle" in opts:
            out += " DISTSTYLE %s" % str(opts["diststyle"]).upper()
        if "distkey" in opts:
            out += " DISTKEY (%s)" % self.quote_identifier(opts["distkey"])
        if "sortkey" in opts:
            style = opts.get("sortkey_style", "compound").upper()
            cols = ", ".join(self.quote_identifier(col) for col in opts["sortkey"])
            out += " %s SORTKEY (%s)" % (style, cols)
        if opts.get("backup") is False:
            out += " BACKUP NO"
        return out

    # ----------------------------------------------------- introspection

    def introspection_queries(self, schemas, database=None):
        in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
        tables = (
            "SELECT t.table_schema AS table_schema, t.table_name AS table_name, "
            "d.description AS comment "
            "FROM information_schema.tables t "
            "LEFT JOIN pg_namespace n ON n.nspname = t.table_schema "
            "LEFT JOIN pg_class cl ON cl.relnamespace = n.oid AND cl.relname = t.table_name "
            "LEFT JOIN pg_description d ON d.objoid = cl.oid AND d.objsubid = 0 "
            "WHERE t.table_type = 'BASE TABLE' "
            "AND LOWER(t.table_schema) IN (%s)" % in_list
        )
        columns = (
            "SELECT c.table_schema AS table_schema, c.table_name AS table_name, "
            "c.column_name AS column_name, c.ordinal_position AS ordinal_position, "
            "CASE WHEN c.character_maximum_length IS NOT NULL "
            "THEN c.data_type || '(' || CAST(c.character_maximum_length AS VARCHAR) || ')' "
            "WHEN c.data_type = 'numeric' AND c.numeric_precision IS NOT NULL "
            "THEN c.data_type || '(' || CAST(c.numeric_precision AS VARCHAR) || ',' "
            "|| CAST(c.numeric_scale AS VARCHAR) || ')' "
            "ELSE c.data_type END AS data_type, "
            "c.is_nullable AS is_nullable, c.column_default AS column_default, "
            "d.description AS comment, "
            "CASE WHEN ad.adsrc LIKE '\"identity\"%%' THEN 'YES' ELSE 'NO' END AS is_identity "
            "FROM information_schema.columns c "
            "JOIN information_schema.tables t ON t.table_schema = c.table_schema "
            "AND t.table_name = c.table_name AND t.table_type = 'BASE TABLE' "
            "LEFT JOIN pg_namespace n ON n.nspname = c.table_schema "
            "LEFT JOIN pg_class cl ON cl.relnamespace = n.oid AND cl.relname = c.table_name "
            "LEFT JOIN pg_attribute a ON a.attrelid = cl.oid AND a.attname = c.column_name "
            "LEFT JOIN pg_description d ON d.objoid = cl.oid AND d.objsubid = a.attnum "
            "LEFT JOIN pg_attrdef ad ON ad.adrelid = cl.oid AND ad.adnum = a.attnum "
            "WHERE LOWER(c.table_schema) IN (%s)" % in_list
        )
        key_constraints = (
            "SELECT tc.table_schema AS table_schema, tc.table_name AS table_name, "
            "tc.constraint_name AS constraint_name, tc.constraint_type AS constraint_type, "
            "kcu.column_name AS column_name, kcu.ordinal_position AS ordinal_position "
            "FROM information_schema.table_constraints tc "
            "JOIN information_schema.key_column_usage kcu "
            "ON kcu.constraint_schema = tc.constraint_schema "
            "AND kcu.constraint_name = tc.constraint_name "
            "AND kcu.table_schema = tc.table_schema AND kcu.table_name = tc.table_name "
            "WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') "
            "AND LOWER(tc.table_schema) IN (%s)" % in_list
        )
        foreign_keys = (
            "SELECT kcu.table_schema AS table_schema, kcu.table_name AS table_name, "
            "rc.constraint_name AS constraint_name, kcu.column_name AS column_name, "
            "kcu.ordinal_position AS ordinal_position, rk.table_schema AS ref_schema, "
            "rk.table_name AS ref_table, rk.column_name AS ref_column, "
            "rc.delete_rule AS on_delete, rc.update_rule AS on_update "
            "FROM information_schema.referential_constraints rc "
            "JOIN information_schema.key_column_usage kcu "
            "ON kcu.constraint_schema = rc.constraint_schema "
            "AND kcu.constraint_name = rc.constraint_name "
            "JOIN information_schema.key_column_usage rk "
            "ON rk.constraint_schema = rc.unique_constraint_schema "
            "AND rk.constraint_name = rc.unique_constraint_name "
            "AND rk.ordinal_position = kcu.position_in_unique_constraint "
            "WHERE LOWER(kcu.table_schema) IN (%s)" % in_list
        )
        checks = (
            "SELECT CAST(NULL AS VARCHAR) AS table_schema, "
            "CAST(NULL AS VARCHAR) AS table_name, "
            "CAST(NULL AS VARCHAR) AS constraint_name, "
            "CAST(NULL AS VARCHAR) AS check_clause "
            "WHERE 1 = 0"
        )
        indexes = (
            "SELECT CAST(NULL AS VARCHAR) AS table_schema, "
            "CAST(NULL AS VARCHAR) AS table_name, "
            "CAST(NULL AS VARCHAR) AS index_name, "
            "CAST(NULL AS BOOLEAN) AS is_unique, "
            "CAST(NULL AS VARCHAR) AS column_name, "
            "CAST(NULL AS INTEGER) AS ordinal_position "
            "WHERE 1 = 0"
        )
        return {
            "tables": tables,
            "columns": columns,
            "key_constraints": key_constraints,
            "foreign_keys": foreign_keys,
            "checks": checks,
            "indexes": indexes,
        }


_CLASSES = {}


def _class_for(core):
    base = _get(core, "BaseDialect")
    cls = _CLASSES.get(base)
    if cls is None:
        cls = type("RedshiftDialect", (_RedshiftMixin, base), {"_core": core, "__module__": __name__})
        _CLASSES[base] = cls
    return cls


def dialect(variant=None, *, quoting=False, repo_root=None):
    """Return a RedshiftDialect; Redshift has no variants."""
    if variant is not None:
        raise ValueError("redshift dialect has no variant %r" % (variant,))
    core = _load_dependency(repo_root, _CORE_SLUG, _CORE_MODULE)
    return _class_for(core)(quoting=quoting)


def __getattr__(name):
    if name == "RedshiftDialect":
        return _class_for(_load_dependency(None, _CORE_SLUG, _CORE_MODULE))
    raise AttributeError("module %r has no attribute %r" % (__name__, name))
