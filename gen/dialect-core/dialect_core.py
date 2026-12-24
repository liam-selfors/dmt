"""dialect-core: the capability matrix, enforcement resolution and the ANSI base dialect.

Pure: every function returns SQL text or data; nothing is executed.
"""
import copy
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Dependency loading (glossary "Dependency loading")
# ---------------------------------------------------------------------------

def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return here
        here = parent


def _load(slug, module_name):
    base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(module_name)
    if existing is not None and os.path.realpath(
        getattr(existing, "__file__", None) or ""
    ) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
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


def _lst(value):
    return list(value) if value else []


def _names(items):
    return [nm for nm in (_get(i, "name") for i in items) if nm is not None]


_KINDS = ("primary_key", "unique", "foreign_key", "check")


# ---------------------------------------------------------------------------
# Errors and data classes
# ---------------------------------------------------------------------------

class EnforcementError(ValueError):
    """A constraint cannot be enforced as requested."""


class UnsupportedOperation(ValueError):
    """The dialect cannot render the requested operation."""


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: dict = field(default_factory=lambda: {k: ["native"] for k in _KINDS})
    defaults: dict = field(default_factory=lambda: {k: "native" for k in _KINDS})
    inline: dict = field(default_factory=lambda: {k: True for k in _KINDS})
    alter_add: dict = field(default_factory=lambda: {k: True for k in _KINDS})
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


@dataclass
class ResolvedEnforcement:
    modes: dict = field(default_factory=dict)
    kinds: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Module functions
# ---------------------------------------------------------------------------

def sql_string(value):
    return "'" + value.replace("'", "''") + "'"


def _render_value(v, literal):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, int):
        return str(v)
    return literal(v)


def accepted_value_checks(node, *, literal=sql_string, quote=None):
    q = quote if quote is not None else (lambda s: s)
    entity = _get(node, "name")
    out = []
    for c in _lst(_get(node, "columns")):
        values = _get(c, "accepted_values")
        if values is None:
            continue
        col = _get(c, "name")
        rendered = ", ".join(_render_value(v, literal) for v in values)
        out.append(_mt.Check(
            name=f"ck_{entity}_{col}_values",
            expression=f"{q(col)} IN ({rendered})",
            enforcement="auto",
        ))
    return out


def resolve_enforcement(node, capabilities, *, strict=False):
    modes = _get(capabilities, "modes")
    defaults = _get(capabilities, "defaults")
    dialect = _get(capabilities, "dialect")
    pk = _get(node, "primary_key")
    constraints = [("primary_key", k) for k in [pk] if k is not None]
    constraints += [("unique", k) for k in _lst(_get(node, "unique_keys"))]
    constraints += [("foreign_key", k) for k in _lst(_get(node, "foreign_keys"))]
    constraints += [("check", k) for k in _lst(_get(node, "checks"))]
    constraints += [("check", k) for k in accepted_value_checks(node)]
    result = ResolvedEnforcement()
    for kind, k in constraints:
        name = _get(k, "name")
        requested = _get(k, "enforcement")
        if requested == "auto":
            mode = defaults[kind]
        elif requested in ("native", "informational"):
            mode = requested
            if requested not in modes[kind]:
                result.errors.append(
                    f"{name}: {requested} enforcement of {kind} is not supported on {dialect}"
                )
                mode = "test"
        else:
            mode = "test"
        if strict and mode == "test":
            result.errors.append(
                f"{name}: {kind} can only be enforced by dmt test on {dialect} (strict_constraints)"
            )
        result.modes[name] = mode
        result.kinds[name] = kind
    return result


# ---------------------------------------------------------------------------
# align_names (R-DCORE-016)
# ---------------------------------------------------------------------------

def _respell(name, candidates, stored, fold):
    if name is None or name in candidates:
        return name
    low = name.lower()
    matches = [c for c in dict.fromkeys(candidates) if c.lower() == low]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ValueError(
            f"{name}: matches several catalog names: {', '.join(matches)}"
        )
    return fold(name) if name in stored else name


def align_names(manifest, catalog, dialect):
    fold = dialect.fold_identifier
    tables = {}
    index_names = {}
    every = []
    for cn in (_get(catalog, "nodes") or {}).values():
        schema = _get(cn, "schema")
        tname = _get(cn, "name")
        tables[(schema, tname)] = cn
        idx = _names(_lst(_get(cn, "indexes")))
        index_names.setdefault(schema, []).extend(idx)
        every += [schema, tname]
        every += _names(_lst(_get(cn, "columns")))
        every += _names([_get(cn, "primary_key")] + _lst(_get(cn, "unique_keys")))
        every += _names(_lst(_get(cn, "checks")))
        every += _names(_lst(_get(cn, "foreign_keys")))
        every += idx
    stored = {s for s in every if s is not None and fold(s) != s}
    if dialect.quoting or not stored:
        return manifest, dialect

    def fix(name, candidates):
        return _respell(name, candidates, stored, fold)

    out = copy.deepcopy(manifest)
    out_nodes = _get(out, "nodes")
    schemas = [s for (s, _) in tables if s is not None]
    for n in out_nodes.values():
        n.schema = fix(n.schema, schemas)
        tnames = [t for (s, t) in tables if s == n.schema and t is not None]
        n.name = fix(n.name, tnames)
        n.renamed_from = fix(n.renamed_from, tnames)

    for n in out_nodes.values():
        cn = tables.get((n.schema, n.name))
        cols = _names(_lst(_get(cn, "columns")))
        keys = _names([_get(cn, "primary_key")] + _lst(_get(cn, "unique_keys")))
        checks = _names(_lst(_get(cn, "checks")))
        fks = _names(_lst(_get(cn, "foreign_keys")))
        idx = index_names.get(n.schema, [])
        for c in _lst(n.columns):
            c.name = fix(c.name, cols)
            c.renamed_from = fix(c.renamed_from, cols)
        for k in [k for k in [n.primary_key] + _lst(n.unique_keys) if k is not None]:
            k.name = fix(k.name, keys)
            k.columns = [fix(x, cols) for x in _lst(k.columns)]
        for ck in _lst(n.checks):
            ck.name = fix(ck.name, checks)
        for fk in _lst(n.foreign_keys):
            fk.name = fix(fk.name, fks)
            fk.columns = [fix(x, cols) for x in _lst(fk.columns)]
            ref = out_nodes.get(fk.ref_unique_id)
            rcn = tables.get((_get(ref, "schema"), _get(ref, "name")))
            rcols = _names(_lst(_get(rcn, "columns")))
            fk.referenced_columns = [fix(x, rcols) for x in _lst(fk.referenced_columns)]
        for ix in _lst(n.indexes):
            ix.name = fix(ix.name, idx)
            ix.columns = [fix(x, cols) for x in _lst(ix.columns)]
    return out, dialect.with_stored_names(stored)


# ---------------------------------------------------------------------------
# BaseDialect
# ---------------------------------------------------------------------------

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CAST = re.compile(r"::[A-Za-z0-9_ ]+(?:\([^()]*\))?\s*$")
_PORTABLE = frozenset({"current_timestamp", "current_date", "true", "false"})


def _enclosed(s):
    if not (s.startswith("(") and s.endswith(")")):
        return False
    depth = 0
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i == len(s) - 1
    return False


def _truth(v):
    if isinstance(v, bool):
        return v
    return str(v).upper() == "YES"


def _validated(v):
    return v is None or _truth(v)


def _action(v):
    return "no_action" if v is None else str(v).lower().replace(" ", "_")


def _pos(r):
    return int(r.get("ordinal_position"))


class BaseDialect:
    name = "ansi"
    variant = None
    capabilities = Capabilities()
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}
    RESERVED = frozenset("""
        SELECT FROM WHERE TABLE ORDER GROUP USER COLUMN CONSTRAINT PRIMARY
        FOREIGN KEY REFERENCES CHECK DEFAULT INDEX CREATE DROP ALTER INSERT
        UPDATE DELETE JOIN UNION ALL AND OR NOT NULL AS ON IN IS BY TO WITH
        VALUES INTO DESC ASC CASE WHEN THEN ELSE END DISTINCT HAVING LIMIT
        GRANT UNIQUE FOR FULL INNER LEFT RIGHT OUTER CROSS BETWEEN LIKE EXISTS
        CAST TRUE FALSE INTERSECT EXCEPT NATURAL USING FETCH OFFSET
        CURRENT_DATE CURRENT_TIMESTAMP CURRENT_USER
    """.split())

    _TYPE_NAMES = {
        "string": "VARCHAR",
        "char": "CHAR",
        "smallint": "SMALLINT",
        "integer": "INTEGER",
        "bigint": "BIGINT",
        "float32": "REAL",
        "float64": "DOUBLE PRECISION",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "time": "TIME",
        "timestamp": "TIMESTAMP",
        "timestamp_tz": "TIMESTAMP WITH TIME ZONE",
        "binary": "VARBINARY",
        "json": "JSON",
        "uuid": "UUID",
    }
    _UNSUPPORTED_TYPES = ("geography", "array", "struct")
    _DEFAULT_KEYWORDS = {
        "current_timestamp": "CURRENT_TIMESTAMP",
        "current_date": "CURRENT_DATE",
        "true": "TRUE",
        "false": "FALSE",
    }
    _PHYSICAL_BUILTINS = {
        "DOUBLE PRECISION": "float64",
        "TIMESTAMP WITH TIME ZONE": "timestamp_tz",
    }

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self._manifest = None

    # -- binding ----------------------------------------------------------

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def _cap(self, name):
        return _get(self.capabilities, name)

    def _ref_relation(self, k):
        uid = _get(k, "ref_unique_id")
        manifest = getattr(self, "_manifest", None)
        node = None if manifest is None else (_get(manifest, "nodes") or {}).get(uid)
        if node is None:
            raise ValueError(
                f"foreign key target {uid} is not in the bound manifest"
            )
        return self.relation(node)

    # -- hooks ------------------------------------------------------------

    def quote_identifier(self, name):
        if (not self.quoting and _IDENT.fullmatch(name)
                and name.upper() not in self.RESERVED):
            return name
        close = self.quote_close
        return self.quote_open + name.replace(close, close + close) + close

    def fold_identifier(self, name):
        return name

    def with_stored_names(self, names):
        dup = copy.copy(self)
        stored = frozenset(names)
        prev = self.quote_identifier

        def quote_identifier(name):
            if name in stored:
                close = dup.quote_close
                return dup.quote_open + name.replace(close, close + close) + close
            return prev(name)

        dup.quote_identifier = quote_identifier
        return dup

    def relation(self, node):
        q = self.quote_identifier
        database = _get(node, "database")
        prefix = q(database) + "." if database else ""
        return f"{prefix}{q(_get(node, 'schema'))}.{q(_get(node, 'name'))}"

    def render_type(self, type_text):
        t = _ts.parse_type(type_text)
        tname = _get(t, "name")
        if tname in self._UNSUPPORTED_TYPES:
            raise UnsupportedOperation(
                f"type {type_text} is not supported on {self.name}"
            )
        if tname == "decimal":
            return f"DECIMAL({_get(t, 'precision')},{_get(t, 'scale')})"
        base = self._TYPE_NAMES[tname]
        length = _get(t, "length")
        return base if length is None else f"{base}({length})"

    def normalize_physical(self, text):
        s = re.sub(r"\s+", " ", str(text).strip().upper())
        return re.sub(r"\s*([(),])\s*", r"\1", s)

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        text = self._PHYSICAL_BUILTINS.get(p, p)
        for pattern, logical in self.physical_aliases.items():
            m = re.search(pattern, p)
            if m:
                text = p[:m.start()] + m.expand(logical) + p[m.end():]
                break
        return _ts.format_type(_ts.parse_type(text.lower()))

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        s = str(text)
        return self._DEFAULT_KEYWORDS.get(s.lower(), s)

    def normalize_default(self, raw):
        if raw is None:
            return None
        s = str(raw).strip()
        if _enclosed(s):
            s = s[1:-1].strip()
        s = _CAST.sub("", s).strip()
        low = s.lower()
        return low if low in _PORTABLE else s

    def identity_clause(self, column):
        return "GENERATED BY DEFAULT AS IDENTITY"

    def mode_suffix(self, kind, mode):
        return " NOT ENFORCED" if mode == "informational" else ""

    def table_options(self, node):
        return ""

    def validate_physical(self, options):
        return [f"unknown physical option {k}" for k in (options or {})]

    # -- renderers --------------------------------------------------------

    def _cols(self, names):
        return ", ".join(self.quote_identifier(c) for c in _lst(names))

    def create_schema(self, schema, database=None):
        q = self.quote_identifier
        prefix = q(database) + "." if database else ""
        return [f"CREATE SCHEMA IF NOT EXISTS {prefix}{q(schema)}"]

    def _default_text(self, c):
        default = _get(c, "default")
        return default if _get(c, "default_sql") else self.render_default(default)

    def column_definition(self, c):
        parts = [self.quote_identifier(_get(c, "name")), self.render_type(_get(c, "type"))]
        if _get(c, "identity"):
            parts.append(self.identity_clause(c))
        if _get(c, "default") is not None:
            parts.append(f"DEFAULT {self._default_text(c)}")
        if not _get(c, "nullable"):
            parts.append("NOT NULL")
        return " ".join(parts)

    def constraint_body(self, kind, k, mode="native"):
        cols = self._cols(_get(k, "columns"))
        if kind == "primary_key":
            return f"PRIMARY KEY ({cols})"
        if kind == "unique":
            return f"UNIQUE ({cols})"
        if kind == "check":
            return f"CHECK ({_get(k, 'expression')})"
        ref = self._ref_relation(k)
        body = f"FOREIGN KEY ({cols}) REFERENCES {ref} ({self._cols(_get(k, 'referenced_columns'))})"
        if self._cap("fk_actions") and mode == "native":
            for label, field_name in (("ON DELETE", "on_delete"), ("ON UPDATE", "on_update")):
                action = _get(k, field_name)
                if action != "no_action":
                    body += f" {label} {action.upper().replace('_', ' ')}"
        return body

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        q = self.quote_identifier
        columns = _lst(_get(n, "columns"))
        items = [self.column_definition(c) for c in columns]
        pk = _get(n, "primary_key")
        constraints = [("primary_key", k) for k in [pk] if k is not None]
        constraints += [("unique", k) for k in _lst(_get(n, "unique_keys"))]
        constraints += [("check", k) for k in
                        _lst(_get(n, "checks")) + list(self.accepted_value_checks(n))]
        if foreign_keys:
            constraints += [("foreign_key", k) for k in _lst(_get(n, "foreign_keys"))]
        inline = self._cap("inline")
        after = []
        for kind, k in constraints:
            name = _get(k, "name")
            m = modes.get(name)
            if m not in ("native", "informational"):
                continue
            if inline[kind]:
                items.append(
                    f"CONSTRAINT {q(name)} {self.constraint_body(kind, k, m)}"
                    f"{self.mode_suffix(kind, m)}"
                )
            else:
                after.extend(self.add_constraint(n, kind, k, m))
        body = ",\n".join("  " + item for item in items)
        out = [f"CREATE TABLE {self.relation(n)} (\n{body}\n){self.table_options(n)}"]
        out += after
        out += self.comment_table(n)
        for c in columns:
            out += self.comment_column(n, c)
        if indexes:
            for i in _lst(_get(n, "indexes")):
                out += self.create_index(n, i)
        return out

    def drop_table(self, n):
        return [f"DROP TABLE {self.relation(n)}"]

    def rename_table(self, n, new_name):
        if not self._cap("rename_table"):
            raise UnsupportedOperation(f"{self.name} cannot rename a table")
        return [f"ALTER TABLE {self.relation(n)} RENAME TO {self.quote_identifier(new_name)}"]

    def add_column(self, n, c):
        return [f"ALTER TABLE {self.relation(n)} ADD COLUMN {self.column_definition(c)}"]

    def drop_column(self, n, name):
        return [f"ALTER TABLE {self.relation(n)} DROP COLUMN {self.quote_identifier(name)}"]

    def rename_column(self, n, old, new):
        if not self._cap("rename_column"):
            raise UnsupportedOperation(f"{self.name} cannot rename a column")
        q = self.quote_identifier
        return [f"ALTER TABLE {self.relation(n)} RENAME COLUMN {q(old)} TO {q(new)}"]

    def alter_column_type(self, n, c, *, old=None):
        if not self._cap("alter_type"):
            raise UnsupportedOperation(f"{self.name} cannot change a column's type")
        return [
            f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
            f"{self.quote_identifier(_get(c, 'name'))} SET DATA TYPE "
            f"{self.render_type(_get(c, 'type'))}"
        ]

    def alter_column_nullable(self, n, c):
        action = "DROP NOT NULL" if _get(c, "nullable") else "SET NOT NULL"
        return [
            f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
            f"{self.quote_identifier(_get(c, 'name'))} {action}"
        ]

    def alter_column_default(self, n, c):
        if _get(c, "default") is None:
            action = "DROP DEFAULT"
        else:
            action = f"SET DEFAULT {self._default_text(c)}"
        return [
            f"ALTER TABLE {self.relation(n)} ALTER COLUMN "
            f"{self.quote_identifier(_get(c, 'name'))} {action}"
        ]

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        if not self._cap("alter_add")[kind]:
            raise UnsupportedOperation(
                f"{self.name} cannot add a {kind} constraint to an existing table"
            )
        sql = (
            f"ALTER TABLE {self.relation(n)} ADD CONSTRAINT "
            f"{self.quote_identifier(_get(k, 'name'))} "
            f"{self.constraint_body(kind, k, m)}{self.mode_suffix(kind, m)}"
        )
        if not_valid:
            sql += " NOT VALID"
        return [sql]

    def validate_constraint(self, n, kind, name):
        return [f"ALTER TABLE {self.relation(n)} VALIDATE CONSTRAINT {self.quote_identifier(name)}"]

    def drop_constraint(self, n, kind, name):
        if not self._cap("drop_constraint"):
            raise UnsupportedOperation(f"{self.name} cannot drop a constraint")
        return [f"ALTER TABLE {self.relation(n)} DROP CONSTRAINT {self.quote_identifier(name)}"]

    def add_constraint_warning(self, n, kind, k, m):
        return None

    def create_index(self, n, i):
        if not self._cap("indexes"):
            return []
        unique = "UNIQUE " if _get(i, "unique") else ""
        return [
            f"CREATE {unique}INDEX {self.quote_identifier(_get(i, 'name'))} "
            f"ON {self.relation(n)} ({self._cols(_get(i, 'columns'))})"
        ]

    def drop_index(self, n, name):
        if not self._cap("indexes"):
            return []
        q = self.quote_identifier
        return [f"DROP INDEX {q(_get(n, 'schema'))}.{q(name)}"]

    def comment_table(self, n):
        description = _get(n, "description")
        if not self._cap("comments") or not description:
            return []
        return [f"COMMENT ON TABLE {self.relation(n)} IS {self.string_literal(description)}"]

    def comment_column(self, n, c):
        description = _get(c, "description")
        if not self._cap("comments") or not description:
            return []
        return [
            f"COMMENT ON COLUMN {self.relation(n)}.{self.quote_identifier(_get(c, 'name'))} "
            f"IS {self.string_literal(description)}"
        ]

    def _privilege(self, g):
        priv = str(_get(g, "privilege"))
        return "ALL PRIVILEGES" if priv.lower() == "all" else priv.upper()

    def grant(self, n, g):
        if not self._cap("grants"):
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [f"GRANT {priv} ON TABLE {rel} TO {self.quote_identifier(r)}"
                for r in _lst(_get(g, "to"))]

    def revoke(self, n, g):
        if not self._cap("grants"):
            return []
        priv = self._privilege(g)
        rel = self.relation(n)
        return [f"REVOKE {priv} ON TABLE {rel} FROM {self.quote_identifier(r)}"
                for r in _lst(_get(g, "to"))]

    def rebuild_table(self, old, new, modes):
        q = self.quote_identifier
        tmp = copy.copy(new)
        tmp.name = f"{_get(new, 'name')}__dmt_new"
        columns = []
        for c in _lst(_get(new, "columns")):
            cc = copy.copy(c)
            cc.accepted_values = None
            columns.append(cc)
        tmp.columns = columns
        tmp.checks = _lst(_get(new, "checks")) + list(self.accepted_value_checks(new))
        out = self.create_table(tmp, modes, foreign_keys=False, indexes=False)
        old_names = {_get(c, "name") for c in _lst(_get(old, "columns"))}
        shared = ", ".join(q(_get(c, "name")) for c in _lst(_get(new, "columns"))
                           if _get(c, "name") in old_names)
        tmp_rel = self.relation(tmp)
        out.append(f"INSERT INTO {tmp_rel} ({shared}) SELECT {shared} FROM {self.relation(old)}")
        out += self.drop_table(old)
        out.append(f"ALTER TABLE {tmp_rel} RENAME TO {q(_get(new, 'name'))}")
        for i in _lst(_get(new, "indexes")):
            out += self.create_index(new, i)
        return out

    # -- introspection ----------------------------------------------------

    def introspection_queries(self, schemas, database=None):
        isch = (self.quote_identifier(database) + "." if database else "") + "information_schema"
        in_list = ", ".join(self.string_literal(str(s).upper()) for s in schemas)

        def where(alias):
            return f"UPPER({alias}.table_schema) IN ({in_list})"

        return {
            "tables": (
                f"SELECT t.table_schema, t.table_name, CAST(NULL AS VARCHAR(1)) AS comment "
                f"FROM {isch}.tables t WHERE {where('t')} AND t.table_type = 'BASE TABLE'"
            ),
            "columns": (
                "SELECT c.table_schema, c.table_name, c.column_name, c.ordinal_position, "
                "CASE WHEN c.character_maximum_length IS NOT NULL "
                "THEN c.data_type || '(' || CAST(c.character_maximum_length AS VARCHAR(20)) || ')' "
                "WHEN c.data_type IN ('NUMERIC', 'DECIMAL') AND c.numeric_precision IS NOT NULL "
                "THEN c.data_type || '(' || CAST(c.numeric_precision AS VARCHAR(20)) || ',' "
                "|| CAST(c.numeric_scale AS VARCHAR(20)) || ')' "
                "ELSE c.data_type END AS data_type, "
                "c.is_nullable, c.column_default, CAST(NULL AS VARCHAR(1)) AS comment, c.is_identity "
                f"FROM {isch}.columns c WHERE {where('c')}"
            ),
            "key_constraints": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, tc.constraint_type, "
                "kcu.column_name, kcu.ordinal_position "
                f"FROM {isch}.table_constraints tc JOIN {isch}.key_column_usage kcu "
                "ON kcu.constraint_schema = tc.constraint_schema "
                "AND kcu.constraint_name = tc.constraint_name "
                "AND kcu.table_schema = tc.table_schema AND kcu.table_name = tc.table_name "
                f"WHERE tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') AND {where('tc')}"
            ),
            "foreign_keys": (
                "SELECT kcu.table_schema, kcu.table_name, kcu.constraint_name, kcu.column_name, "
                "kcu.ordinal_position, pk.table_schema AS ref_schema, pk.table_name AS ref_table, "
                "pk.column_name AS ref_column, rc.delete_rule AS on_delete, "
                "rc.update_rule AS on_update "
                f"FROM {isch}.referential_constraints rc "
                f"JOIN {isch}.key_column_usage kcu "
                "ON kcu.constraint_schema = rc.constraint_schema "
                "AND kcu.constraint_name = rc.constraint_name "
                f"JOIN {isch}.key_column_usage pk "
                "ON pk.constraint_schema = rc.unique_constraint_schema "
                "AND pk.constraint_name = rc.unique_constraint_name "
                "AND pk.ordinal_position = kcu.position_in_unique_constraint "
                f"WHERE {where('kcu')}"
            ),
            "checks": (
                "SELECT tc.table_schema, tc.table_name, tc.constraint_name, cc.check_clause "
                f"FROM {isch}.table_constraints tc JOIN {isch}.check_constraints cc "
                "ON cc.constraint_schema = tc.constraint_schema "
                "AND cc.constraint_name = tc.constraint_name "
                f"WHERE tc.constraint_type = 'CHECK' AND {where('tc')}"
            ),
            "indexes": (
                "SELECT CAST(NULL AS VARCHAR(1)) AS table_schema, "
                "CAST(NULL AS VARCHAR(1)) AS table_name, "
                "CAST(NULL AS VARCHAR(1)) AS index_name, "
                "CAST(NULL AS BOOLEAN) AS is_unique, "
                "CAST(NULL AS VARCHAR(1)) AS column_name, "
                "CAST(NULL AS INTEGER) AS ordinal_position "
                f"FROM {isch}.tables t WHERE 1 = 0"
            ),
        }

    def build_catalog(self, rows):
        def get(name):
            return rows.get(name) or []

        def tkey(r):
            return (r.get("table_schema"), r.get("table_name"))

        nodes = {}
        by_table = {}
        unvalidated = {}
        for r in get("tables"):
            node = _mt.Node(
                resource_type="table",
                name=r.get("table_name"),
                schema=r.get("table_schema"),
                description=r.get("comment") or "",
            )
            node.unique_id = "table." + _mt.relation_key(node)
            nodes[node.unique_id] = node
            by_table[tkey(r)] = node
            unvalidated[tkey(r)] = ([], [])

        col_groups = {}
        for r in get("columns"):
            col_groups.setdefault(tkey(r), []).append(r)
        for key, group in col_groups.items():
            if key not in by_table:
                continue
            for r in sorted(group, key=_pos):
                data_type = r.get("data_type")
                physical = self.normalize_physical(data_type)
                try:
                    logical = self.logical_type(data_type)
                except ValueError:
                    logical = physical
                raw = r.get("column_default")
                by_table[key].columns.append(_mt.Column(
                    name=r.get("column_name"),
                    type=logical,
                    nullable=_truth(r.get("is_nullable")),
                    default=self.normalize_default(raw),
                    identity=_truth(r.get("is_identity")),
                    description=r.get("comment") or "",
                    meta={"physical_type": physical},
                    default_printed=None if raw is None else str(raw).strip(),
                ))

        key_groups = {}
        for r in get("key_constraints"):
            gk = tkey(r) + (r.get("constraint_name"), r.get("constraint_id"))
            key_groups.setdefault(gk, []).append(r)
        for gk, group in key_groups.items():
            node = by_table.get(gk[:2])
            if node is None:
                continue
            ordered = sorted(group, key=_pos)
            kc = _mt.KeyConstraint(
                name=gk[2], columns=[r.get("column_name") for r in ordered]
            )
            if ordered[0].get("constraint_type") == "PRIMARY KEY":
                node.primary_key = kc
            else:
                node.unique_keys.append(kc)

        fk_groups = {}
        for r in get("foreign_keys"):
            gk = tkey(r) + (r.get("constraint_name"), r.get("constraint_id"))
            fk_groups.setdefault(gk, []).append(r)
        for gk, group in fk_groups.items():
            node = by_table.get(gk[:2])
            if node is None:
                continue
            ordered = sorted(group, key=_pos)
            first = ordered[0]
            ref = _mt.Node(schema=first.get("ref_schema"), name=first.get("ref_table"))
            node.foreign_keys.append(_mt.ForeignKey(
                name=gk[2],
                columns=[r.get("column_name") for r in ordered],
                ref_unique_id="table." + _mt.relation_key(ref),
                referenced_columns=[r.get("ref_column") for r in ordered],
                on_delete=_action(first.get("on_delete")),
                on_update=_action(first.get("on_update")),
            ))
            if not all(_validated(r.get("is_validated")) for r in group):
                unvalidated[gk[:2]][0].append(gk[2])

        for r in get("checks"):
            node = by_table.get(tkey(r))
            if node is None:
                continue
            node.checks.append(_mt.Check(
                name=r.get("constraint_name"), expression=r.get("check_clause")
            ))
            if not _validated(r.get("is_validated")):
                unvalidated[tkey(r)][1].append(r.get("constraint_name"))

        ix_groups = {}
        for r in get("indexes"):
            ix_groups.setdefault(tkey(r) + (r.get("index_name"),), []).append(r)
        for gk, group in ix_groups.items():
            node = by_table.get(gk[:2])
            if node is None:
                continue
            ordered = sorted(group, key=_pos)
            node.indexes.append(_mt.Index(
                name=gk[2],
                columns=[r.get("column_name") for r in ordered],
                unique=_truth(ordered[0].get("is_unique")),
            ))

        for key, (fks, cks) in unvalidated.items():
            if fks or cks:
                by_table[key].meta["unvalidated_constraints"] = sorted(fks) + sorted(cks)

        return _mt.Manifest(metadata=_mt.new_metadata(), project_name=None, nodes=nodes)

    # -- integrity tests --------------------------------------------------

    def integrity_query(self, n, kind, k):
        q = self.quote_identifier
        rel = self.relation(n)
        if kind == "not_null":
            return f"SELECT * FROM {rel} WHERE {q(_get(k, 'name'))} IS NULL"
        if kind == "check":
            return f"SELECT * FROM {rel} WHERE NOT ({_get(k, 'expression')})"
        cols = [q(c) for c in _lst(_get(k, "columns"))]
        col_list = ", ".join(cols)
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
        if kind == "foreign_key":
            ref = self._ref_relation(k)
            rcols = [q(c) for c in _lst(_get(k, "referenced_columns"))]
            join = " AND ".join(f"p.{rc} = c.{cc}" for rc, cc in zip(rcols, cols))
            return (
                f"SELECT {col_list} FROM {rel} c WHERE {not_null} AND NOT EXISTS "
                f"(SELECT 1 FROM {ref} p WHERE {join})"
            )
        sql = (
            f"SELECT {col_list}, COUNT(*) AS dmt_count FROM {rel} WHERE {not_null} "
            f"GROUP BY {col_list} HAVING COUNT(*) > 1"
        )
        if kind == "primary_key":
            any_null = " OR ".join(f"{c} IS NULL" for c in cols)
            sql += f" UNION ALL SELECT {col_list}, 1 FROM {rel} WHERE {any_null}"
        return sql

    def accepted_value_checks(self, n):
        return accepted_value_checks(
            n, literal=self.string_literal, quote=self.quote_identifier
        )

    def count_query(self, sql):
        return f"SELECT COUNT(*) AS dmt_count FROM ({sql}) dmt_c"

    def limit_query(self, sql, n):
        return f"SELECT * FROM ({sql}) dmt_s LIMIT {n}"
