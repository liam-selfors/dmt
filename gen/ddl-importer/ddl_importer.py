"""DDL importer: parse CREATE TABLE / ALTER TABLE ADD CONSTRAINT / CREATE INDEX /
COMMENT ON statements into a dmt catalog."""

import importlib.util
import os
import sys
from dataclasses import dataclass, field
from typing import Any, List

import sqlglot
from sqlglot import exp
from sqlglot.tokens import TokenType


@dataclass
class ImportResult:
    catalog: Any = None
    warnings: List[str] = field(default_factory=list)


_SQLGLOT_READ = {"sqlserver": "tsql", "synapse": "tsql", "fabric": "tsql"}

_SERIAL = {
    exp.DataType.Type.SERIAL: "INT",
    exp.DataType.Type.BIGSERIAL: "BIGINT",
    exp.DataType.Type.SMALLSERIAL: "SMALLINT",
}

_ALTER = tuple(getattr(exp, n) for n in ("Alter", "AlterTable") if hasattr(exp, n))


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(repo_root, slug, modname):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _names(exprs):
    return [(e.this if isinstance(e, exp.Ordered) else e).name for e in exprs]


def _qualified(catalog, db, name):
    return ".".join(p for p in (catalog, db, name) if p)


def _action(value):
    return value.lower().replace(" ", "_")


def _split(text, read):
    try:
        tokens = sqlglot.Dialect.get_or_raise(read).tokenize(text)
    except Exception:
        return [text]
    chunks = []
    start = None
    end = None
    for tok in tokens:
        if tok.token_type == TokenType.SEMICOLON:
            if start is not None:
                chunks.append(text[start:end + 1])
            start = None
        else:
            if start is None:
                start = tok.start
            end = tok.end
    if start is not None:
        chunks.append(text[start:end + 1])
    return chunks


class _Importer:
    def __init__(self, mt, logical_type, read, default_schema):
        self.mt = mt
        self.logical_type = logical_type
        self.read = read
        self.default_schema = default_schema
        self.tables = {}
        self.warnings = []

    # -- keys -------------------------------------------------------------
    def key(self, catalog, db, name):
        node = self.mt.Node(
            resource_type="table",
            name=name,
            database=catalog or None,
            schema=db or self.default_schema,
        )
        return "table." + self.mt.relation_key(node)

    def lookup(self, kind, catalog, db, name):
        node = self.tables.get(self.key(catalog, db, name))
        if node is None:
            self.warnings.append(
                f"{kind} for unknown table {_qualified(catalog, db, name)}"
            )
        return node

    def logical(self, physical):
        try:
            value = self.logical_type(physical)
        except Exception:
            value = None
        return physical.lower() if value is None else str(value)

    # -- constraints ------------------------------------------------------
    def set_pk(self, node, name, cols):
        node.primary_key = self.mt.KeyConstraint(
            name=name or f"pk_{node.name}", columns=cols
        )
        for col in node.columns:
            if col.name in cols:
                col.nullable = False

    def add_unique(self, node, name, cols):
        node.unique_keys.append(
            self.mt.KeyConstraint(
                name=name or f"uq_{node.name}_{'_'.join(cols)}", columns=cols
            )
        )

    def add_check(self, node, name, check):
        node.checks.append(
            self.mt.Check(
                name=name or f"ck_{node.name}_{len(node.checks) + 1}",
                expression=check.this.sql(dialect=self.read),
            )
        )

    def add_fk(self, node, name, cols, reference, fk_expr):
        ref = reference.this
        ref_cols = []
        if isinstance(ref, exp.Schema):
            ref_cols = _names(ref.expressions)
            ref = ref.this
        actions = {"delete": "NO ACTION", "update": "NO ACTION"}
        for opt in reference.args.get("options") or []:
            parts = str(opt).split(None, 2)
            if len(parts) == 3 and parts[0].upper() == "ON":
                actions[parts[1].lower()] = parts[2]
        if fk_expr is not None:
            for kind in ("delete", "update"):
                if fk_expr.args.get(kind):
                    actions[kind] = fk_expr.args[kind]
        node.foreign_keys.append(
            self.mt.ForeignKey(
                name=name or f"fk_{node.name}_{ref.name}",
                columns=cols,
                ref_unique_id=self.key(ref.catalog, ref.db, ref.name),
                referenced_columns=ref_cols,
                on_delete=_action(actions["delete"]),
                on_update=_action(actions["update"]),
            )
        )

    def constraint(self, node, c, name):
        if isinstance(c, exp.PrimaryKey):
            self.set_pk(node, name, _names(c.expressions))
        elif isinstance(c, exp.UniqueColumnConstraint):
            cols = _names(c.this.expressions) if isinstance(c.this, exp.Schema) else []
            self.add_unique(node, name, cols)
        elif isinstance(c, exp.ForeignKey):
            self.add_fk(node, name, _names(c.expressions), c.args.get("reference"), c)
        elif isinstance(c, exp.CheckColumnConstraint):
            self.add_check(node, name, c)

    # -- statements -------------------------------------------------------
    def column(self, node, cdef):
        dtype = cdef.args.get("kind")
        identity = False
        if dtype.this in _SERIAL:
            dtype = exp.DataType.build(_SERIAL[dtype.this])
            identity = True
        physical = dtype.sql(dialect=self.read)
        col = self.mt.Column(
            name=cdef.name,
            type=self.logical(physical),
            identity=identity,
            meta={"physical_type": physical},
        )
        node.columns.append(col)
        for cc in cdef.args.get("constraints") or []:
            kind = cc.args.get("kind")
            cname = cc.name or None
            if isinstance(kind, exp.NotNullColumnConstraint):
                col.nullable = bool(kind.args.get("allow_null"))
            elif isinstance(kind, exp.PrimaryKeyColumnConstraint):
                self.set_pk(node, cname, [col.name])
            elif isinstance(kind, exp.UniqueColumnConstraint):
                self.add_unique(node, cname, [col.name])
            elif isinstance(kind, exp.Reference):
                self.add_fk(node, cname, [col.name], kind, None)
            elif isinstance(kind, exp.DefaultColumnConstraint):
                col.default = kind.this.sql(dialect=self.read)
            elif isinstance(
                kind,
                (exp.GeneratedAsIdentityColumnConstraint, exp.AutoIncrementColumnConstraint),
            ):
                col.identity = True
            elif isinstance(kind, exp.CheckColumnConstraint):
                self.add_check(node, cname, kind)

    def create_table(self, create):
        target = create.this
        items = []
        if isinstance(target, exp.Schema):
            items = target.expressions
            target = target.this
        uid = self.key(target.catalog, target.db, target.name)
        node = self.mt.Node(
            unique_id=uid,
            resource_type="table",
            name=target.name,
            database=target.catalog or None,
            schema=target.db or self.default_schema,
        )
        for item in items:
            if isinstance(item, exp.ColumnDef):
                self.column(node, item)
            elif isinstance(item, exp.Constraint):
                for inner in item.expressions:
                    self.constraint(node, inner, item.name)
            else:
                self.constraint(node, item, None)
        self.tables[uid] = node

    def create_index(self, create):
        index = create.this
        table = index.args.get("table")
        node = self.lookup("CREATE INDEX", table.catalog, table.db, table.name)
        if node is None:
            return
        params = index.args.get("params")
        cols = index.args.get("columns") or (params and params.args.get("columns")) or []
        node.indexes.append(
            self.mt.Index(
                name=index.name or None,
                columns=_names(cols),
                unique=bool(create.args.get("unique")),
            )
        )

    def alter(self, alter):
        table = alter.this
        node = self.lookup("ALTER TABLE", table.catalog, table.db, table.name)
        if node is None:
            return
        for action in alter.args.get("actions") or []:
            for c in action.expressions:
                if isinstance(c, exp.Constraint):
                    for inner in c.expressions:
                        self.constraint(node, inner, c.name)
                else:
                    self.constraint(node, c, None)

    def comment(self, comment, kind):
        target = comment.this
        text = comment.expression.name
        if kind == "TABLE":
            node = self.lookup("COMMENT ON TABLE", target.catalog, target.db, target.name)
            if node is not None:
                node.description = text
            return
        node = self.lookup("COMMENT ON COLUMN", target.catalog, target.db, target.table)
        if node is not None:
            for col in node.columns:
                if col.name == target.name:
                    col.description = text

    def statement(self, number, expr):
        if isinstance(expr, exp.Create):
            kind = (expr.args.get("kind") or "").upper()
            if kind == "TABLE":
                return self.create_table(expr)
            if kind == "INDEX":
                return self.create_index(expr)
            label = f"Create {kind}"
        elif isinstance(expr, _ALTER) and expr.args.get("actions") and all(
            isinstance(a, exp.AddConstraint) for a in expr.args["actions"]
        ):
            return self.alter(expr)
        elif isinstance(expr, exp.Comment) and (
            (expr.args.get("kind") or "").upper() in ("TABLE", "COLUMN")
        ):
            return self.comment(expr, expr.args["kind"].upper())
        else:
            label = type(expr).__name__
        self.warnings.append(f"statement {number}: unsupported statement {label}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def import_ddl(text, adapter_type, *, default_schema="public", repo_root=None):
    mt = _load(repo_root, "manifest-types", "manifest_types")
    dr = _load(repo_root, "dialect-registry", "dialect_registry")
    dialect = dr.get_dialect(adapter_type, repo_root=repo_root)
    read = _SQLGLOT_READ.get(adapter_type, adapter_type)

    imp = _Importer(mt, _get(dialect, "logical_type"), read, default_schema)
    for number, chunk in enumerate(_split(text, read), 1):
        try:
            expr = sqlglot.parse(chunk, read=read)[0]
        except Exception:
            imp.warnings.append(f"statement {number}: unparsable")
            continue
        if isinstance(expr, exp.Condition):
            imp.warnings.append(f"statement {number}: unparsable")
            continue
        imp.statement(number, expr)

    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        adapter_type=adapter_type,
        nodes=dict(imp.tables),
    )
    return ImportResult(catalog=catalog, warnings=imp.warnings)
