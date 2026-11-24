"""Amazon Redshift dialect for dmt."""

import importlib.util
import re
import sys
from pathlib import Path

_CORE_SLUG = "dialect-core"
_CORE_MODULE = "dialect_core"

_VARCHAR_MAX = 65535
_DISTSTYLES = ("auto", "even", "key", "all")
_SORTKEY_STYLES = ("compound", "interleaved")
_KNOWN_OPTIONS = ("diststyle", "distkey", "sortkey", "sortkey_style", "backup")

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
_ALIAS_RE = re.compile(
    r"^("
    + "|".join(re.escape(k) for k in sorted(_PHYSICAL_ALIASES, key=len, reverse=True))
    + r")(?=\(|$)"
)

_LOGICAL_RULES = [
    (re.compile(r"^VARCHAR\(65535\)$"), lambda m: "string"),
    (re.compile(r"^VARCHAR\((\d+)\)$"), lambda m: "string(%s)" % m.group(1)),
    (re.compile(r"^SUPER$"), lambda m: "json"),
    (re.compile(r"^VARBYTE\(65535\)$"), lambda m: "binary"),
    (re.compile(r"^VARBYTE\((\d+)\)$"), lambda m: "binary(%s)" % m.group(1)),
    (re.compile(r"^TIMESTAMPTZ$"), lambda m: "timestamp_tz"),
    (re.compile(r"^DOUBLE PRECISION$"), lambda m: "float64"),
    (re.compile(r"^REAL$"), lambda m: "float32"),
]


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    for parent in Path(__file__).resolve().parents:
        if parent.name == "gen":
            return parent.parent
    return None


def _load(repo_root, slug, modname):
    base = None
    if repo_root is not None:
        candidate = Path(repo_root) / "gen" / slug
        if candidate.is_dir():
            base = candidate
    if base is None:
        base = _tool_root() / "gen" / slug
    package_init = base / modname / "__init__.py"
    if package_init.is_file():
        file_path = package_init
        locations = [str(package_init.parent)]
    else:
        file_path = base / (modname + ".py")
        locations = None
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and Path(existing_file).resolve() == file_path.resolve():
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, str(file_path), submodule_search_locations=locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _capabilities(core):
    return core.Capabilities(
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
        inline={"primary_key": True, "unique": True, "foreign_key": True, "check": False},
        alter_add={"primary_key": True, "unique": True, "foreign_key": True, "check": False},
        fk_actions=False,
        transactional_ddl=False,
        indexes=False,
        max_identifier_length=127,
    )


_CLASSES = {}


def _class_for(core):
    base_cls = core.BaseDialect
    cls = _CLASSES.get(base_cls)
    if cls is not None:
        return cls
    unsupported = core.UnsupportedOperation

    class RedshiftDialect(base_cls):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "redshift"
            self.variant = None
            self.capabilities = _capabilities(core)

        # -- types -------------------------------------------------------
        def render_type(self, type_text):
            text = type_text.strip().lower()
            head = re.match(r"[a-z0-9_]*", text).group(0)
            size = re.search(r"\(\s*(\d+)\s*\)", text)
            if head in ("json", "array", "struct"):
                return "SUPER"
            if head == "geography":
                return "GEOGRAPHY"
            if head == "uuid":
                return "CHAR(36)"
            if head == "timestamp_tz":
                return "TIMESTAMPTZ"
            if head == "string":
                if size is None:
                    return "VARCHAR(%d)" % _VARCHAR_MAX
                n = int(size.group(1))
                if n > _VARCHAR_MAX:
                    raise unsupported(
                        "redshift VARCHAR length %d exceeds %d" % (n, _VARCHAR_MAX)
                    )
                return "VARCHAR(%d)" % n
            if head == "binary":
                if size is None:
                    return "VARBYTE(%d)" % _VARCHAR_MAX
                return "VARBYTE(%d)" % int(size.group(1))
            return super().render_type(type_text)

        def normalize_physical(self, text):
            normalized = super().normalize_physical(text)
            return _ALIAS_RE.sub(lambda m: _PHYSICAL_ALIASES[m.group(1)], normalized)

        def logical_type(self, physical):
            normalized = self.normalize_physical(physical)
            for pattern, build in _LOGICAL_RULES:
                match = pattern.match(normalized)
                if match:
                    return build(match)
            return super().logical_type(normalized)

        # -- renderers ---------------------------------------------------
        def identity_clause(self, column):
            return "IDENTITY(1,1)"

        def mode_suffix(self, kind, mode):
            if mode == "informational":
                return ""
            return super().mode_suffix(kind, mode)

        def alter_column_type(self, n, c, *, old=None):
            name = _get(c, "name")
            new_type = self.render_type(_get(c, "type"))
            if old is None or not (
                new_type.startswith("VARCHAR")
                and self.render_type(_get(old, "type")).startswith("VARCHAR")
            ):
                raise unsupported(
                    "redshift can only change the type of a VARCHAR column to "
                    "another VARCHAR (column %s)" % name
                )
            return [
                "ALTER TABLE %s ALTER COLUMN %s TYPE %s"
                % (self.relation(n), self.quote_identifier(name), new_type)
            ]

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
                if key not in _KNOWN_OPTIONS:
                    messages.append("unknown physical option %s" % key)
                elif key == "diststyle" and value not in _DISTSTYLES:
                    messages.append("diststyle must be one of auto, even, key, all")
                elif key == "distkey" and not isinstance(value, str):
                    messages.append("distkey must be a column name")
                elif key == "sortkey" and not (
                    isinstance(value, list)
                    and value
                    and all(isinstance(v, str) for v in value)
                ):
                    messages.append("sortkey must be a non-empty list of column names")
                elif key == "sortkey_style" and value not in _SORTKEY_STYLES:
                    messages.append("sortkey_style must be compound or interleaved")
                elif key == "backup" and not isinstance(value, bool):
                    messages.append("backup must be a boolean")
            if "distkey" in options and options.get("diststyle") not in (None, "key"):
                messages.append("distkey requires diststyle key")
            return messages

        def table_options(self, node):
            options = (_get(node, "physical") or {}).get("redshift") or {}
            text = ""
            if "diststyle" in options:
                text += " DISTSTYLE %s" % options["diststyle"].upper()
            if "distkey" in options:
                text += " DISTKEY (%s)" % self.quote_identifier(options["distkey"])
            if "sortkey" in options:
                style = options.get("sortkey_style", "compound").upper()
                cols = ", ".join(self.quote_identifier(c) for c in options["sortkey"])
                text += " %s SORTKEY (%s)" % (style, cols)
            if options.get("backup") is False:
                text += " BACKUP NO"
            return text

        # -- introspection -----------------------------------------------
        def introspection_queries(self, schemas, database=None):
            in_list = ", ".join(self.string_literal(s.lower()) for s in schemas)
            tables = (
                "SELECT t.table_schema, t.table_name, d.description AS comment "
                "FROM information_schema.tables t "
                "LEFT JOIN pg_catalog.pg_namespace ns ON ns.nspname = t.table_schema "
                "LEFT JOIN pg_catalog.pg_class cl ON cl.relnamespace = ns.oid "
                "AND cl.relname = t.table_name "
                "LEFT JOIN pg_catalog.pg_description d ON d.objoid = cl.oid "
                "AND d.objsubid = 0 "
                "WHERE t.table_type = 'BASE TABLE' "
                "AND LOWER(t.table_schema) IN (%s)" % in_list
            )
            columns = (
                "SELECT c.table_schema, c.table_name, c.column_name, c.ordinal_position, "
                "CASE WHEN c.character_maximum_length IS NOT NULL "
                "THEN c.data_type || '(' || CAST(c.character_maximum_length AS VARCHAR) || ')' "
                "WHEN c.numeric_precision IS NOT NULL AND c.numeric_scale IS NOT NULL "
                "AND c.data_type = 'numeric' "
                "THEN c.data_type || '(' || CAST(c.numeric_precision AS VARCHAR) || ',' "
                "|| CAST(c.numeric_scale AS VARCHAR) || ')' "
                "ELSE c.data_type END AS data_type, "
                "c.is_nullable, c.column_default, d.description AS comment, "
                "CASE WHEN LOWER(ad.adsrc) LIKE 'identity%%' THEN 'YES' ELSE 'NO' END "
                "AS is_identity "
                "FROM information_schema.columns c "
                "JOIN information_schema.tables t ON t.table_schema = c.table_schema "
                "AND t.table_name = c.table_name AND t.table_type = 'BASE TABLE' "
                "LEFT JOIN pg_catalog.pg_namespace ns ON ns.nspname = c.table_schema "
                "LEFT JOIN pg_catalog.pg_class cl ON cl.relnamespace = ns.oid "
                "AND cl.relname = c.table_name "
                "LEFT JOIN pg_catalog.pg_attribute att ON att.attrelid = cl.oid "
                "AND att.attname = c.column_name "
                "LEFT JOIN pg_catalog.pg_attrdef ad ON ad.adrelid = cl.oid "
                "AND ad.adnum = att.attnum "
                "LEFT JOIN pg_catalog.pg_description d ON d.objoid = cl.oid "
                "AND d.objsubid = att.attnum "
                "WHERE LOWER(c.table_schema) IN (%s)" % in_list
            )
            key_constraints = (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, "
                "tc.constraint_type, kcu.column_name, kcu.ordinal_position "
                "FROM information_schema.table_constraints tc "
                "JOIN information_schema.key_column_usage kcu "
                "ON kcu.constraint_schema = tc.constraint_schema "
                "AND kcu.constraint_name = tc.constraint_name "
                "AND kcu.table_schema = tc.table_schema "
                "AND kcu.table_name = tc.table_name "
                "WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') "
                "AND LOWER(tc.table_schema) IN (%s)" % in_list
            )
            foreign_keys = (
                "SELECT kcu.table_schema, kcu.table_name, rc.constraint_name, "
                "kcu.column_name, kcu.ordinal_position, "
                "rk.table_schema AS ref_schema, rk.table_name AS ref_table, "
                "rk.column_name AS ref_column, "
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

    _CLASSES[base_cls] = RedshiftDialect
    return RedshiftDialect


def dialect(variant=None, *, quoting=False, repo_root=None):
    if variant is not None:
        raise ValueError("redshift has no variant %r" % (variant,))
    core = _load(repo_root, _CORE_SLUG, _CORE_MODULE)
    return _class_for(core)(quoting=quoting)


def __getattr__(name):
    if name == "RedshiftDialect":
        return _class_for(_load(None, _CORE_SLUG, _CORE_MODULE))
    raise AttributeError("module %r has no attribute %r" % (__name__, name))
