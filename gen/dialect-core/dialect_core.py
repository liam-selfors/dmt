"""Dialect core: capability matrix, enforcement resolution and the ANSI base dialect."""

import copy
import dataclasses
import importlib.util
import re
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    here = Path(__file__).resolve().parent
    for d in (here, *here.parents):
        if d.name == "gen":
            return d.parent
    raise ImportError("no directory named gen above " + str(here))


def _load(slug, modname):
    base = _tool_root() / "gen" / slug
    path = base / (modname + ".py")
    package = not path.is_file()
    if package:
        path = base / modname / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and Path(existing_file).resolve() == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, str(path),
        submodule_search_locations=[str(path.parent)] if package else None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


_mt = _load("manifest-types", "manifest_types")
_ts = _load("type-system", "type_system")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _list(obj, name):
    value = _get(obj, name)
    return list(value) if value is not None else []


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def _yes(value):
    return value is True or (isinstance(value, str) and value.strip().upper() == "YES")


def _no(value):
    return value is False or (isinstance(value, str) and value.strip().upper() == "NO")


_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_MODEL_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")
_STRING_LITERAL = re.compile(r"'(?:[^']|'')*'", re.S)
_CAST = re.compile(r"(.+)::[A-Za-z0-9_ ]+(?:\([^()]*\))?", re.S)
_PORTABLE_KEYWORDS = ("CURRENT_TIMESTAMP", "CURRENT_DATE", "TRUE", "FALSE")
_RENDER_DEFAULTS = {"current_timestamp": "CURRENT_TIMESTAMP",
                    "current_date": "CURRENT_DATE",
                    "true": "TRUE", "false": "FALSE"}
_SIMPLE_TYPES = {"smallint": "SMALLINT", "integer": "INTEGER", "bigint": "BIGINT",
                 "float32": "REAL", "float64": "DOUBLE PRECISION",
                 "boolean": "BOOLEAN", "date": "DATE", "time": "TIME",
                 "timestamp": "TIMESTAMP",
                 "timestamp_tz": "TIMESTAMP WITH TIME ZONE",
                 "json": "JSON", "uuid": "UUID"}
_LENGTH_TYPES = {"string": "VARCHAR", "char": "CHAR", "binary": "VARBINARY"}
_UNMODELLED_KINDS = ("table", "column", "default", "primary_key", "unique",
                     "foreign_key", "check", "index")


def _is_model_name(s):
    return isinstance(s, str) and len(s) <= 128 and _MODEL_NAME.fullmatch(s) is not None


def _encloses(s):
    if not (s.startswith("(") and s.endswith(")")):
        return False
    depth = 0
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i < len(s) - 1:
                return False
    return True


def _node_constraints(node, value_checks, foreign_keys=True):
    out = []
    pk = _get(node, "primary_key")
    if pk is not None:
        out.append(("primary_key", pk))
    out.extend(("unique", k) for k in _list(node, "unique_keys"))
    out.extend(("check", k) for k in _list(node, "checks"))
    out.extend(("check", k) for k in value_checks)
    if foreign_keys:
        out.extend(("foreign_key", k) for k in _list(node, "foreign_keys"))
    return out


def _first_listed(columns, listed):
    for c in columns:
        if c in listed:
            return c
    return None


def _uses(c):
    return "it uses the column " + str(c) + ", which can't be modelled"


# ---------------------------------------------------------------------------
# Data types and errors
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


def _kinds(value):
    return lambda: {"primary_key": copy.copy(value), "unique": copy.copy(value),
                    "foreign_key": copy.copy(value), "check": copy.copy(value)}


@dataclasses.dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: dict = dataclasses.field(default_factory=_kinds(["native"]))
    defaults: dict = dataclasses.field(default_factory=_kinds("native"))
    inline: dict = dataclasses.field(default_factory=_kinds(True))
    alter_add: dict = dataclasses.field(default_factory=_kinds(True))
    fk_actions: bool = True
    transactional_ddl: bool = True
    indexes: bool = True
    identity: bool = True
    comments: bool = True
    grants: bool = True
    rename_column: bool = True
    rename_table: bool = True
    alter_type: bool = True
    constraint_names: bool = True
    drop_constraint: bool = True
    index_blocks_alter: bool = False
    not_valid: bool = False
    max_identifier_length: int = 63


@dataclasses.dataclass
class ResolvedEnforcement:
    modes: dict = dataclasses.field(default_factory=dict)
    kinds: dict = dataclasses.field(default_factory=dict)
    errors: list = dataclasses.field(default_factory=list)


# ---------------------------------------------------------------------------
# Module functions
# ---------------------------------------------------------------------------

def sql_string(value):
    return "'" + value.replace("'", "''") + "'"


def accepted_value_checks(node, *, literal=sql_string, quote=None):
    checks = []
    entity = _get(node, "name")
    for col in _list(node, "columns"):
        values = _get(col, "accepted_values")
        if values is None:
            continue
        name = _get(col, "name")
        rendered = []
        for v in values:
            if isinstance(v, bool):
                rendered.append("TRUE" if v else "FALSE")
            elif isinstance(v, str):
                rendered.append(literal(v))
            elif isinstance(v, float):
                rendered.append(repr(v))
            else:
                rendered.append(str(v))
        column = quote(name) if quote is not None else name
        checks.append(_mt.Check(
            name="ck_" + str(entity) + "_" + str(name) + "_values",
            expression=column + " IN (" + ", ".join(rendered) + ")",
            enforcement="auto"))
    return checks


def resolve_enforcement(node, capabilities, *, strict=False):
    result = ResolvedEnforcement()
    dialect = capabilities.dialect
    for kind, k in _node_constraints(node, accepted_value_checks(node)):
        name = _get(k, "name")
        requested = _get(k, "enforcement", "auto")
        if requested == "auto":
            mode = capabilities.defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in capabilities.modes[kind]:
            mode = requested
        else:
            result.errors.append(
                f"{name}: {requested} enforcement of {kind} is not supported on {dialect}")
            mode = "test"
        if strict and mode == "test":
            result.errors.append(
                f"{name}: {kind} can only be enforced by dmt test on {dialect} (strict_constraints)")
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


def _respell(name, candidates, stored, dialect):
    if name is None or name in candidates:
        return name
    low = name.lower()
    hits = list(dict.fromkeys(c for c in candidates
                              if isinstance(c, str) and c.lower() == low))
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise ValueError(f"{name} matches more than one name in the database: "
                         + ", ".join(hits))
    if name in stored:
        return dialect.fold_identifier(name)
    return name


def _names(objs):
    return [_get(o, "name") for o in objs]


def _key_list(node):
    pk = _get(node, "primary_key")
    keys = [pk] if pk is not None else []
    return keys + _list(node, "unique_keys")


def _renamed_node(node):
    other = copy.copy(node)
    _set(other, "name", _get(node, "renamed_from"))
    return other


def align_names(manifest, catalog, dialect):
    if _get(dialect, "quoting"):
        return manifest, dialect
    cat_nodes = list((_get(catalog, "nodes") or {}).values())
    found = []
    for cn in cat_nodes:
        found += [_get(cn, "schema"), _get(cn, "name")]
        found += _names(_list(cn, "columns"))
        found += _names(_key_list(cn))
        found += _names(_list(cn, "checks"))
        found += _names(_list(cn, "foreign_keys"))
        found += _names(_list(cn, "indexes"))
    stored = {s for s in found if isinstance(s, str) and dialect.fold_identifier(s) != s}
    if not stored:
        return manifest, dialect

    clashes = {}
    for cn in cat_nodes:
        group = (_get(cn, "meta") or {}).get("case_clash")
        if group:
            clashes[_mt.relation_key(cn)] = group
    desired = _get(manifest, "nodes") or {}
    for n in desired.values():
        if _get(n, "resource_type") != "entity":
            continue
        keys = [_mt.relation_key(n)]
        if _get(n, "renamed_from") is not None:
            keys.append(_mt.relation_key(_renamed_node(n)))
        for fk in _list(n, "foreign_keys"):
            target = desired.get(_get(fk, "ref_unique_id"))
            if target is not None:
                keys.append(_mt.relation_key(target))
        for key in keys:
            if key in clashes:
                raise ValueError("tables " + ", ".join(clashes[key])
                                 + " differ only in case; dmt can't manage them")

    def match(name, candidates):
        return _respell(name, candidates, stored, dialect)

    cat_schemas = list(dict.fromkeys(_get(cn, "schema") for cn in cat_nodes))
    cat_tables = {}
    cat_indexes = {}
    for cn in cat_nodes:
        schema = _get(cn, "schema")
        cat_indexes.setdefault(schema, []).extend(_names(_list(cn, "indexes")))
        if not (_get(cn, "meta") or {}).get("case_clash"):
            cat_tables.setdefault(schema, {})[_get(cn, "name")] = cn

    result = copy.deepcopy(manifest)
    nodes = _get(result, "nodes") or {}
    actual = {}
    for uid, n in nodes.items():
        schema = match(_get(n, "schema"), cat_schemas)
        _set(n, "schema", schema)
        tables = cat_tables.get(schema, {})
        name = match(_get(n, "name"), list(tables))
        _set(n, "name", name)
        renamed = _get(n, "renamed_from")
        if renamed is not None:
            renamed = match(renamed, list(tables))
            _set(n, "renamed_from", renamed)
        actual[uid] = tables.get(name) or tables.get(renamed)

    for uid, n in nodes.items():
        ct = actual[uid]
        cat_cols = _names(_list(ct, "columns"))
        for c in _list(n, "columns"):
            _set(c, "name", match(_get(c, "name"), cat_cols))
            if _get(c, "renamed_from") is not None:
                _set(c, "renamed_from", match(_get(c, "renamed_from"), cat_cols))
        cat_keys = _names(_key_list(ct))
        for k in _key_list(n):
            _set(k, "name", match(_get(k, "name"), cat_keys))
            _set(k, "columns", [match(c, cat_cols) for c in _list(k, "columns")])
        cat_checks = _names(_list(ct, "checks"))
        for k in _list(n, "checks"):
            _set(k, "name", match(_get(k, "name"), cat_checks))
        cat_fks = _names(_list(ct, "foreign_keys"))
        for fk in _list(n, "foreign_keys"):
            ref_cols = _names(_list(actual.get(_get(fk, "ref_unique_id")), "columns"))
            _set(fk, "name", match(_get(fk, "name"), cat_fks))
            _set(fk, "columns", [match(c, cat_cols) for c in _list(fk, "columns")])
            _set(fk, "referenced_columns",
                 [match(c, ref_cols) for c in _list(fk, "referenced_columns")])
        schema_indexes = cat_indexes.get(_get(n, "schema"), [])
        for i in _list(n, "indexes"):
            _set(i, "name", match(_get(i, "name"), schema_indexes))
            _set(i, "columns", [match(c, cat_cols) for c in _list(i, "columns")])

    return result, dialect.with_stored_names(stored)


# ---------------------------------------------------------------------------
# The ANSI base dialect
# ---------------------------------------------------------------------------

class BaseDialect:
    name = "ansi"
    variant = None
    capabilities = Capabilities()
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}
    RESERVED = frozenset("""
        SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY FOREIGN
        KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT UPDATE DELETE
        JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH VALUES INTO DESC ASC
        CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT GRANT UNIQUE
    """.split())
    _stored_names = frozenset()
    _manifest = None

    def __init__(self, *, quoting=False):
        self.quoting = quoting

    # -- binding ------------------------------------------------------------

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _ref_relation(self, fk):
        uid = _get(fk, "ref_unique_id")
        target = (_get(self._manifest, "nodes") or {}).get(uid)
        if target is None:
            raise ValueError(f"foreign key target {uid} is not in the bound manifest")
        return self.relation(target)

    # -- hooks --------------------------------------------------------------

    def quote_identifier(self, name):
        if (not self.quoting and name not in self._stored_names
                and _IDENT.fullmatch(name) and name.upper() not in self.RESERVED):
            return name
        return (self.quote_open + name.replace(self.quote_close, self.quote_close * 2)
                + self.quote_close)

    def fold_identifier(self, name):
        return name

    def stored_name(self, name):
        if self.quote_identifier(name) != name:
            return name
        return self.fold_identifier(name)

    def with_stored_names(self, names):
        other = copy.copy(self)
        other._stored_names = frozenset(self._stored_names) | frozenset(names)
        return other

    def relation(self, node):
        parts = [_get(node, "schema"), _get(node, "name")]
        database = _get(node, "database")
        if database:
            parts.insert(0, database)
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        t = _ts.parse_type(type_text)
        name = _get(t, "name")
        if name in _SIMPLE_TYPES:
            return _SIMPLE_TYPES[name]
        if name in _LENGTH_TYPES:
            length = _get(t, "length")
            base = _LENGTH_TYPES[name]
            return base if length is None else f"{base}({length})"
        if name == "decimal":
            return f"DECIMAL({_get(t, 'precision')},{_get(t, 'scale')})"
        raise UnsupportedOperation(f"type {type_text} is not supported on {self.name}")

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", text.strip()).upper()
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        text = None
        for pattern, logical in self.physical_aliases.items():
            m = re.fullmatch(pattern, p)
            if m:
                text = m.expand(logical)
                break
        if text is None:
            text = {"DOUBLE PRECISION": "float64",
                    "TIMESTAMP WITH TIME ZONE": "timestamp_tz"}.get(p, p.lower())
        return _ts.format_type(_ts.parse_type(text))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        return _RENDER_DEFAULTS.get(text, text)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if _encloses(s):
            s = s[1:-1].strip()
        m = _CAST.fullmatch(s)
        if m:
            s = m.group(1).strip()
        if s.upper() in _PORTABLE_KEYWORDS:
            s = s.lower()
        return s

    def identity_clause(self, column):
        return "GENERATED BY DEFAULT AS IDENTITY"

    def mode_suffix(self, kind, mode):
        return " NOT ENFORCED" if mode == "informational" else ""

    def table_options(self, node):
        return ""

    def validate_physical(self, options):
        return [f"unknown physical option {k}" for k in (options or {})]

    # -- renderers ----------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in names)

    def _default_text(self, c):
        default = _get(c, "default")
        if _get(c, "default_sql", False):
            return f"{default}"
        return f"{self.render_default(default)}"

    def create_schema(self, schema, database=None):
        target = self.quote_identifier(schema)
        if database is not None:
            target = self.quote_identifier(database) + "." + target
        return [f"CREATE SCHEMA IF NOT EXISTS {target}"]

    def column_definition(self, c):
        sql = self.quote_identifier(_get(c, "name")) + " " + self.render_type(_get(c, "type"))
        if _get(c, "identity"):
            sql += " " + self.identity_clause(c)
        if _get(c, "default") is not None:
            sql += " DEFAULT " + self._default_text(c)
        if not _get(c, "nullable", True):
            sql += " NOT NULL"
        return sql

    def constraint_body(self, kind, k, mode="native"):
        cols = self._cols(_list(k, "columns"))
        if kind == "primary_key":
            return f"PRIMARY KEY ({cols})"
        if kind == "unique":
            return f"UNIQUE ({cols})"
        if kind == "check":
            return f"CHECK ({_get(k, 'expression')})"
        ref = self._ref_relation(k)
        sql = f"FOREIGN KEY ({cols}) REFERENCES {ref} ({self._cols(_list(k, 'referenced_columns'))})"
        if self.capabilities.fk_actions and mode == "native":
            for label, field in (("DELETE", "on_delete"), ("UPDATE", "on_update")):
                action = _get(k, field) or "no_action"
                if action != "no_action":
                    sql += f" ON {label} " + action.replace("_", " ").upper()
        return sql

    def _constraint_item(self, kind, k, mode):
        return ("CONSTRAINT " + self.quote_identifier(_get(k, "name")) + " "
                + self.constraint_body(kind, k, mode) + self.mode_suffix(kind, mode))

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        caps = self.capabilities
        items = [self.column_definition(c) for c in _list(n, "columns")]
        after = []
        for kind, k in _node_constraints(n, self.accepted_value_checks(n), foreign_keys):
            mode = modes.get(_get(k, "name"))
            if mode not in ("native", "informational"):
                continue
            if caps.inline[kind]:
                items.append(self._constraint_item(kind, k, mode))
            else:
                after.extend(self.add_constraint(n, kind, k, mode))
        stmt = ("CREATE TABLE " + self.relation(n) + " (\n"
                + ",\n".join("  " + i for i in items) + "\n)" + self.table_options(n))
        out = [stmt] + after + self.comment_table(n)
        for c in _list(n, "columns"):
            out.extend(self.comment_column(n, c))
        if indexes:
            for i in _list(n, "indexes"):
                out.extend(self.create_index(n, i))
        return out

    def drop_table(self, n):
        return [f"DROP TABLE {self.relation(n)}"]

    def rename_table(self, n, new_name):
        if not self.capabilities.rename_table:
            raise UnsupportedOperation(f"{self.name} cannot rename a table")
        return [f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"]

    def add_column(self, n, c):
        return [f"ALTER TABLE {self.relation(n)} ADD COLUMN {self.column_definition(c)}"]

    def drop_column(self, n, name):
        return [f"ALTER TABLE {self.relation(n)} DROP COLUMN {self.quote_identifier(name)}"]

    def rename_column(self, n, old, new):
        if not self.capabilities.rename_column:
            raise UnsupportedOperation(f"{self.name} cannot rename a column")
        return [f"ALTER TABLE {self.relation(n)} RENAME COLUMN "
                f"{self.quote_identifier(old)} TO {self.quote_identifier(new)}"]

    def alter_column_type(self, n, c, *, old=None):
        if not self.capabilities.alter_type:
            raise UnsupportedOperation(f"{self.name} cannot change a column's type")
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} SET DATA TYPE "
                f"{self.render_type(_get(c, 'type'))}"]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _get(c, "nullable", True) else "SET NOT NULL"
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} {action}"]

    def alter_column_default(self, n, c):
        if _get(c, "default") is None:
            action = "DROP DEFAULT"
        else:
            action = "SET DEFAULT " + self._default_text(c)
        return [f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
                f"{self.quote_identifier(_get(c, 'name'))} {action}"]

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        if not self.capabilities.alter_add[kind]:
            raise UnsupportedOperation(
                f"{self.name} cannot add a {kind} constraint to an existing table")
        sql = f"ALTER TABLE {self.relation(n)} ADD " + self._constraint_item(kind, k, m)
        if not_valid:
            sql += " NOT VALID"
        return [sql]

    def validate_constraint(self, n, kind, name):
        return [f"ALTER TABLE {self.relation(n)} VALIDATE CONSTRAINT {self.quote_identifier(name)}"]

    def drop_constraint(self, n, kind, name):
        if not self.capabilities.drop_constraint:
            raise UnsupportedOperation(f"{self.name} cannot drop a constraint")
        return [f"ALTER TABLE {self.relation(n)} DROP CONSTRAINT {self.quote_identifier(name)}"]

    def add_constraint_warning(self, n, kind, k, m):
        return None

    def create_index(self, n, i):
        if not self.capabilities.indexes:
            return []
        unique = "UNIQUE " if _get(i, "unique") else ""
        return [f"CREATE {unique}INDEX {self.quote_identifier(_get(i, 'name'))} ON "
                f"{self.relation(n)} ({self._cols(_list(i, 'columns'))})"]

    def drop_index(self, n, name):
        if not self.capabilities.indexes:
            return []
        return [f"DROP INDEX {self.quote_identifier(_get(n, 'schema'))}."
                f"{self.quote_identifier(name)}"]

    def comment_table(self, n):
        description = _get(n, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(description)}"]

    def comment_column(self, n, c):
        description = _get(c, "description")
        if not self.capabilities.comments or not description:
            return []
        return [f"COMMENT ON COLUMN {self.relation(n)}.{self.quote_identifier(_get(c, 'name'))}"
                f" IS {self.string_literal(description)}"]

    def _privilege(self, g):
        privilege = str(_get(g, "privilege"))
        return "ALL PRIVILEGES" if privilege.lower() == "all" else privilege.upper()

    def grant(self, n, g):
        if not self.capabilities.grants:
            return []
        return [f"GRANT {self._privilege(g)} ON TABLE {self.relation(n)} TO "
                f"{self.quote_identifier(role)}" for role in _list(g, "to")]

    def revoke(self, n, g):
        if not self.capabilities.grants:
            return []
        return [f"REVOKE {self._privilege(g)} ON TABLE {self.relation(n)} FROM "
                f"{self.quote_identifier(role)}" for role in _list(g, "to")]

    def rebuild_table(self, old, new, modes):
        name = _get(new, "name")
        tmp = copy.copy(new)
        _set(tmp, "name", name + "__dmt_new")
        columns = []
        for c in _list(new, "columns"):
            c2 = copy.copy(c)
            _set(c2, "accepted_values", None)
            columns.append(c2)
        _set(tmp, "columns", columns)
        _set(tmp, "checks", _list(new, "checks") + self.accepted_value_checks(new))
        out = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        old_names = set(_names(_list(old, "columns")))
        shared = self._cols([c for c in _names(_list(new, "columns")) if c in old_names])
        tmp_rel = self.relation(tmp)
        out.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} FROM {self.relation(old)}")
        out.extend(self.drop_table(old))
        out.append(f"ALTER TABLE {tmp_rel} RENAME TO {self.quote_identifier(name)}")
        for i in _list(new, "indexes"):
            out.extend(self.create_index(new, i))
        return out

    # -- introspection ------------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        isch = "information_schema"
        if database is not None:
            isch = self.quote_identifier(database) + "." + isch
        lits = ", ".join(self.string_literal(s.lower()) for s in schemas)

        def where(alias):
            return f"LOWER({alias}table_schema) IN ({lits})"

        data_type = (
            "CASE WHEN character_maximum_length IS NOT NULL THEN data_type || '(' || "
            "CAST(character_maximum_length AS VARCHAR) || ')' "
            "WHEN UPPER(data_type) IN ('DECIMAL', 'NUMERIC') AND numeric_precision IS NOT NULL "
            "THEN data_type || '(' || CAST(numeric_precision AS VARCHAR) || ',' || "
            "CAST(numeric_scale AS VARCHAR) || ')' ELSE data_type END AS data_type")
        return {
            "tables": (
                "SELECT table_schema, table_name, CAST(NULL AS VARCHAR) AS comment "
                f"FROM {isch}.tables WHERE table_type = 'BASE TABLE' AND {where('')} "
                "ORDER BY table_schema, table_name"),
            "columns": (
                f"SELECT table_schema, table_name, column_name, ordinal_position, {data_type}, "
                "is_nullable, column_default, CAST(NULL AS VARCHAR) AS comment, is_identity "
                f"FROM {isch}.columns WHERE {where('')} "
                "ORDER BY table_schema, table_name, ordinal_position"),
            "key_constraints": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, tc.constraint_type, "
                "kcu.column_name, kcu.ordinal_position "
                f"FROM {isch}.table_constraints tc JOIN {isch}.key_column_usage kcu "
                "ON kcu.constraint_schema = tc.constraint_schema "
                "AND kcu.constraint_name = tc.constraint_name "
                "AND kcu.table_schema = tc.table_schema AND kcu.table_name = tc.table_name "
                f"WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') AND {where('tc.')} "
                "ORDER BY tc.table_schema, tc.table_name, tc.constraint_name, kcu.ordinal_position"),
            "foreign_keys": (
                "SELECT kcu.table_schema, kcu.table_name, rc.constraint_name, kcu.column_name, "
                "kcu.ordinal_position, ref.table_schema AS ref_schema, "
                "ref.table_name AS ref_table, ref.column_name AS ref_column, "
                "rc.delete_rule AS on_delete, rc.update_rule AS on_update "
                f"FROM {isch}.referential_constraints rc "
                f"JOIN {isch}.key_column_usage kcu "
                "ON kcu.constraint_schema = rc.constraint_schema "
                "AND kcu.constraint_name = rc.constraint_name "
                f"JOIN {isch}.key_column_usage ref "
                "ON ref.constraint_schema = rc.unique_constraint_schema "
                "AND ref.constraint_name = rc.unique_constraint_name "
                "AND ref.ordinal_position = kcu.position_in_unique_constraint "
                f"WHERE {where('kcu.')} "
                "ORDER BY kcu.table_schema, kcu.table_name, rc.constraint_name, kcu.ordinal_position"),
            "checks": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
                f"FROM {isch}.table_constraints tc JOIN {isch}.check_constraints cc "
                "ON cc.constraint_schema = tc.constraint_schema "
                "AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = 'CHECK' AND {where('tc.')} "
                "ORDER BY tc.table_schema, tc.table_name, tc.constraint_name"),
            "indexes": (
                "SELECT CAST(NULL AS VARCHAR) AS table_schema, CAST(NULL AS VARCHAR) AS table_name, "
                "CAST(NULL AS VARCHAR) AS index_name, CAST(NULL AS BOOLEAN) AS is_unique, "
                "CAST(NULL AS VARCHAR) AS column_name, CAST(NULL AS INTEGER) AS ordinal_position "
                f"FROM {isch}.tables WHERE 1 = 0"),
        }

    def _clash_part(self, s):
        if self.fold_identifier(s) == s:
            return s
        return '"' + s.replace('"', '""') + '"'

    def _catalog_column(self, r):
        data_type = r.get("data_type")
        physical = self.normalize_physical(data_type)
        meta = {"physical_type": physical}
        labels = r.get("enum_labels")
        accepted = None
        if labels:
            ctype = "string"
            accepted = list(labels)
            meta["enum_type"] = data_type.strip()
        else:
            try:
                ctype = self.logical_type(data_type)
            except Exception:
                ctype = physical
        identity = _yes(r.get("is_identity"))
        raw = r.get("column_default")
        generated = r.get("generated")
        if generated is not None:
            default = None
            printed = None
            meta["generated"] = str(generated).strip()
        else:
            default = None if identity else self.normalize_default(raw)
            printed = None if raw is None else str(raw).strip()
        return _mt.Column(name=r.get("column_name"), type=ctype,
                          nullable=_yes(r.get("is_nullable")), default=default,
                          identity=identity, description=r.get("comment") or "",
                          accepted_values=accepted, meta=meta, default_printed=printed)

    def _column_reason(self, col, r, kept):
        name = _get(col, "name")
        if not _is_model_name(name):
            return "its name can't be used in a model"
        for other in kept:
            if other.lower() == name.lower():
                return "its name differs only in case from " + other
        if r.get("generated") is not None:
            return "a generated column can't be modelled yet"
        if not r.get("enum_labels"):
            data_type = r.get("data_type")
            try:
                logical = self.logical_type(data_type)
                _ts.parse_type(logical)
                self.render_type(logical)
            except Exception:
                return "type " + str(data_type).strip() + " can't be modelled yet"
        return None

    def build_catalog(self, rows):
        def rkey(schema, name):
            return _mt.relation_key(_mt.Node(schema=schema, name=name))

        def by_order(r):
            return r.get("ordinal_position")

        tables = rows.get("tables") or []
        spellings = {}
        for r in tables:
            spelled = (r.get("table_schema"), r.get("table_name"))
            group = spellings.setdefault(rkey(*spelled), [])
            if spelled not in group:
                group.append(spelled)

        nodes = {}
        by_spelling = {}
        by_key = {}
        for r in tables:
            schema, name = r.get("table_schema"), r.get("table_name")
            key = rkey(schema, name)
            group = spellings[key]
            clash = len(group) > 1
            uid = f"table.{schema}.{name}" if clash else "table." + key
            node = _mt.Node(unique_id=uid, resource_type="table", name=name, schema=schema,
                            description=r.get("comment") or "")
            if clash:
                node.meta["case_clash"] = sorted(
                    self._clash_part(s) + "." + self._clash_part(t) for s, t in group)
            else:
                by_key[key] = node
            nodes[uid] = node
            by_spelling[(schema, name)] = node

        def find(r):
            schema, name = r.get("table_schema"), r.get("table_name")
            return by_spelling.get((schema, name)) or by_key.get(rkey(schema, name))

        # columns
        col_rows = {}
        for r in rows.get("columns") or []:
            node = find(r)
            if node is not None:
                col_rows.setdefault(node.unique_id, []).append(r)
        col_info = {}
        for uid, rs in col_rows.items():
            for r in sorted(rs, key=by_order):
                col = self._catalog_column(r)
                nodes[uid].columns.append(col)
                col_info.setdefault(uid, []).append((col, r))

        # keys
        groups = {}
        for r in rows.get("key_constraints") or []:
            node = find(r)
            if node is not None:
                groups.setdefault((node.unique_id, r.get("constraint_name"),
                                   r.get("constraint_id")), []).append(r)
        for (uid, name, _cid), rs in groups.items():
            rs = sorted(rs, key=by_order)
            key = _mt.KeyConstraint(name=name, columns=[x.get("column_name") for x in rs])
            if str(rs[0].get("constraint_type")).upper() == "PRIMARY KEY":
                nodes[uid].primary_key = key
            else:
                nodes[uid].unique_keys.append(key)

        unvalidated_fks = {}
        unvalidated_checks = {}

        # foreign keys
        groups = {}
        for r in rows.get("foreign_keys") or []:
            node = find(r)
            if node is not None:
                groups.setdefault((node.unique_id, r.get("constraint_name"),
                                   r.get("constraint_id")), []).append(r)
        fk_info = {}
        for (uid, name, _cid), rs in groups.items():
            rs = sorted(rs, key=by_order)
            first = rs[0]
            fk = _mt.ForeignKey(
                name=name, columns=[x.get("column_name") for x in rs],
                ref_unique_id="table." + rkey(first.get("ref_schema"), first.get("ref_table")),
                referenced_columns=[x.get("ref_column") for x in rs],
                on_delete=(first.get("on_delete") or "no action").strip().lower().replace(" ", "_"),
                on_update=(first.get("on_update") or "no action").strip().lower().replace(" ", "_"))
            nodes[uid].foreign_keys.append(fk)
            fk_info.setdefault(uid, []).append((fk, first))
            if any(_no(x.get("is_validated")) for x in rs):
                unvalidated_fks.setdefault(uid, []).append(name)

        # checks
        check_info = {}
        for r in rows.get("checks") or []:
            node = find(r)
            if node is None:
                continue
            check = _mt.Check(name=r.get("constraint_name"), expression=r.get("check_clause"))
            node.checks.append(check)
            check_info.setdefault(node.unique_id, []).append((check, r))
            if _no(r.get("is_validated")):
                unvalidated_checks.setdefault(node.unique_id, []).append(check.name)

        # indexes
        groups = {}
        for r in rows.get("indexes") or []:
            node = find(r)
            if node is not None:
                groups.setdefault((node.unique_id, r.get("index_name")), []).append(r)
        index_info = {}
        for (uid, name), rs in groups.items():
            rs = sorted(rs, key=by_order)
            method = rs[0].get("method")
            opclasses = [x.get("opclass") for x in rs]
            postgres = None
            if (method is not None and method != "btree") or any(o is not None for o in opclasses):
                postgres = {"method": method, "opclass": opclasses}
            index = _mt.Index(name=name, columns=[x.get("column_name") for x in rs],
                              unique=_yes(rs[0].get("is_unique")), postgres=postgres)
            index_info.setdefault(uid, []).append((index, rs))

        for uid, node in nodes.items():
            names = sorted(unvalidated_fks.get(uid, [])) + sorted(unvalidated_checks.get(uid, []))
            if names:
                node.meta["unvalidated_constraints"] = names

        self._record_unmodelled(nodes, by_key, col_info, fk_info, check_info, index_info, rkey)

        platform = None
        if any(k in rows for k in ("extensions", "opclasses", "schemas")):
            platform = {"postgres": {
                "extensions": [{"name": r.get("name"), "schema": r.get("schema")}
                               for r in rows.get("extensions") or []],
                "opclasses": [{"name": r.get("name"), "schema": r.get("schema"),
                               "method": r.get("method"), "is_visible": r.get("is_visible")}
                              for r in rows.get("opclasses") or []],
                "schemas": [r.get("schema_name") for r in rows.get("schemas") or []],
            }}
        views = rows.get("views")
        if views:
            if platform is None:
                platform = {}
            platform["views"] = [{"schema": r.get("table_schema"), "name": r.get("table_name"),
                                  "kind": r.get("kind")} for r in views]

        return _mt.Manifest(project_name=None, nodes=nodes, platform=platform)

    def _record_unmodelled(self, nodes, by_key, col_info, fk_info, check_info, index_info, rkey):
        entries = {}
        listed_cols = {}
        table_listed = {}
        good_keys = {}

        for uid, node in nodes.items():
            e = {kind: [] for kind in _UNMODELLED_KINDS}
            entries[uid] = e
            kept = []
            listed = []
            for col, r in col_info.get(uid, []):
                reason = self._column_reason(col, r, kept)
                if reason is not None:
                    e["column"].append({"kind": "column", "name": col.name, "reason": reason})
                    listed.append(col.name)
                else:
                    kept.append(col.name)
            lset = set(listed)
            listed_cols[uid] = lset

            reason = None
            if not _is_model_name(node.schema):
                reason = "its schema's name can't be written in a model file"
            elif not _is_model_name(node.name):
                reason = "its name can't be used in a model"
            elif not kept:
                reason = "none of its columns can be modelled"
            table_listed[uid] = reason is not None
            if reason is not None:
                e["table"].append({"kind": "table", "name": node.name, "reason": reason})

            for col, _r in col_info.get(uid, []):
                if col.name in lset or col.default_printed is None:
                    continue
                if isinstance(col.default, str) and _STRING_LITERAL.fullmatch(col.default):
                    continue
                if any("\\" in s or "\n" in s or "\r" in s
                       for s in _STRING_LITERAL.findall(col.default_printed)):
                    e["default"].append({
                        "kind": "default", "name": col.name,
                        "reason": "its SQL has a string with a backslash or a line break"})

            good = []
            keys = ([("primary_key", node.primary_key)] if node.primary_key is not None else [])
            keys += [("unique", k) for k in node.unique_keys]
            for kind, k in keys:
                c = _first_listed(k.columns, lset)
                if c is not None:
                    e[kind].append({"kind": kind, "name": k.name, "reason": _uses(c)})
                else:
                    good.append([str(x).lower() for x in k.columns])
            good_keys[uid] = good

            for check, r in check_info.get(uid, []):
                if not _is_model_name(check.name):
                    reason = "its name can't be used in a model"
                else:
                    c = _first_listed(r.get("columns") or [], lset)
                    reason = _uses(c) if c is not None else None
                if reason is not None:
                    e["check"].append({"kind": "check", "name": check.name, "reason": reason})

            col_names = {c.name for c in node.columns}
            for index, rs in index_info.get(uid, []):
                text = rs[0].get("unmodelled")
                if text is not None:
                    reason = text
                elif any(c is None or c not in col_names for c in index.columns):
                    reason = "an expression or partial index can't be modelled yet"
                elif not _is_model_name(index.name):
                    reason = "its name can't be used in a model"
                else:
                    c = _first_listed(index.columns, lset)
                    reason = _uses(c) if c is not None else None
                if reason is not None:
                    e["index"].append({"kind": "index", "name": index.name, "reason": reason})
                else:
                    node.indexes.append(index)

        for uid, node in nodes.items():
            lset = listed_cols[uid]
            for fk, r in fk_info.get(uid, []):
                reason = None
                c = _first_listed(fk.columns, lset)
                schema, table = r.get("ref_schema"), r.get("ref_table")
                target = by_key.get(rkey(schema, table))
                if c is not None:
                    reason = _uses(c)
                elif target is None or table_listed[target.unique_id]:
                    reason = (f"the table it references, {schema}.{table}, isn't in the "
                              "imported schemas or can't be modelled")
                elif [str(x).lower() for x in fk.referenced_columns] not in good_keys[target.unique_id]:
                    reason = (f"{schema}.{table} has no primary or unique key on ("
                              + ", ".join(str(x) for x in fk.referenced_columns) + ")")
                else:
                    children = {col.name: col for col in node.columns}
                    parents = {col.name.lower(): col for col in target.columns}
                    for cc, rc in zip(fk.columns, fk.referenced_columns):
                        child = children.get(cc)
                        parent = parents.get(str(rc).lower())
                        if child is None or parent is None:
                            continue
                        if not _ts.fk_compatible(_ts.parse_type(child.type),
                                                 _ts.parse_type(parent.type)):
                            reason = f"type {child.type} can't reference type {parent.type}"
                            break
                if reason is not None:
                    entries[uid]["foreign_key"].append(
                        {"kind": "foreign_key", "name": fk.name, "reason": reason})

        for uid, node in nodes.items():
            listed = [x for kind in _UNMODELLED_KINDS for x in entries[uid][kind]]
            if listed:
                node.meta["unmodelled"] = listed

    # -- integrity tests ----------------------------------------------------

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        if kind in ("primary_key", "unique"):
            cols = [self.quote_identifier(c) for c in _list(k, "columns")]
            col_list = ", ".join(cols)
            not_null = " AND ".join(c + " IS NOT NULL" for c in cols)
            sql = (f"SELECT {col_list}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
                   f"GROUP BY {col_list} HAVING COUNT(*) > 1")
            if kind == "primary_key":
                any_null = " OR ".join(c + " IS NULL" for c in cols)
                sql += f" UNION ALL SELECT {col_list}, 1 FROM {rel} WHERE {any_null}"
            return sql
        if kind == "foreign_key":
            cols = [self.quote_identifier(c) for c in _list(k, "columns")]
            refs = [self.quote_identifier(c) for c in _list(k, "referenced_columns")]
            not_null = " AND ".join(c + " IS NOT NULL" for c in cols)
            join = " AND ".join(f"p.{rc} = c.{cc}" for cc, rc in zip(cols, refs))
            return (f"SELECT {', '.join(cols)} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                    f"(SELECT 1 FROM {self._ref_relation(k)} p WHERE {join})")
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_get(k, 'expression')})"
        return f"SELECT * FROM {rel} WHERE {self.quote_identifier(_get(k, 'name'))} IS NULL"

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal, quote=self.quote_identifier)

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
