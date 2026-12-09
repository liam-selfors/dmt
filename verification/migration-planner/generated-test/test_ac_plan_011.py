# hotdocs-criterion: sha256:56e0377188bcbc1bfc3f0d787677fe2118e04425b0fbf11482f3cff0302b8cb6
"""AC-PLAN-011: index_blocks_alter drops and re-creates a table's indexes
around blocked alterations (R-PLAN-010)."""

import dataclasses
import importlib.util
import inspect
import os
import re
import sys
from pathlib import Path

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dirs():
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve() / "x")
    found = []
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in found:
                found.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in found:
                found.append(cand)
    return found


_CACHE = {}


def _load_dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _CACHE[slug] = existing
        return existing
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            mod = load_module(str(path), module_name)
            _CACHE[slug] = mod
            return mod
    raise AssertionError("cannot locate dependency " + slug)


def _base_dialect_cls():
    return _load_dep("dialect-core").BaseDialect


def _dx_cls():
    if "Dx" in _CACHE:
        return _CACHE["Dx"]
    BaseDialect = _base_dialect_cls()

    class Dx(BaseDialect):
        """BaseDialect with index_blocks_alter true, every other capability equal."""

        @property
        def capabilities(self):
            cached = self.__dict__.get("_dx_caps")
            if cached is None:
                base_caps = self.__dict__.get("_dx_base_caps")
                if base_caps is None:
                    base_caps = BaseDialect().capabilities
                cached = dataclasses.replace(base_caps, index_blocks_alter=True)
                self.__dict__["_dx_caps"] = cached
            return cached

        @capabilities.setter
        def capabilities(self, value):
            self.__dict__["_dx_base_caps"] = value
            self.__dict__.pop("_dx_caps", None)

    _CACHE["Dx"] = Dx
    return Dx


def _column(name, type_, physical=None, renamed_from=None):
    meta = {"physical_type": physical} if physical is not None else {}
    return {
        "name": name, "type": type_, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": meta,
        "renamed_from": renamed_from,
    }


def _index(name, columns):
    return {"name": name, "columns": list(columns), "unique": False}


def _node(unique_id, resource_type, package, name, columns, indexes, path):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": columns, "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": [], "indexes": indexes, "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": path,
    }


def _manifest(project_name, nodes):
    mt = _load_dep("manifest-types")
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name, "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _desired():
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders",
        [_column("id", "integer"),
         _column("memo", "string", renamed_from="note")],
        [_index("ix_note", ["memo"]), _index("ix_new", ["id"])],
        "models/orders.yml",
    )
    items = _node(
        "entity.shop.items", "entity", "shop", "items",
        [_column("id", "integer"), _column("sku", "string"),
         _column("qty", "integer")],
        [_index("ix_sku", ["sku"])],
        "models/items.yml",
    )
    return _manifest("shop", [orders, items])


def _catalog():
    orders = _node(
        "table.core.orders", "table", None, "orders",
        [_column("id", "integer", "INTEGER"),
         _column("note", "string", "VARCHAR"),
         _column("legacy", "string", "VARCHAR")],
        [_index("ix_note", ["note"]), _index("ix_old", ["legacy"])],
        None,
    )
    items = _node(
        "table.core.items", "table", None, "items",
        [_column("id", "integer", "INTEGER"),
         _column("sku", "string", "VARCHAR")],
        [_index("ix_sku", ["sku"])],
        None,
    )
    return _manifest(None, [orders, items])


def _run_plan(dialect):
    kwargs = {}
    try:
        params = inspect.signature(migration_planner.plan).parameters
    except (TypeError, ValueError):
        params = {}
    if "allow_destructive" in params:
        kwargs["allow_destructive"] = True
    return migration_planner.plan(_desired(), _catalog(), dialect, **kwargs)


_CREATE_INDEX = re.compile(
    r"^\s*CREATE\s+(?:UNIQUE\s+)?INDEX\s+\"?([A-Za-z0-9_]+)\"?\s+ON\s+.*\((.*)\)\s*$",
    re.IGNORECASE | re.DOTALL,
)
_DROP_INDEX = re.compile(
    r"^\s*DROP\s+INDEX\s+(?:IF\s+EXISTS\s+)?(?:\"?[A-Za-z0-9_]+\"?\.)*\"?([A-Za-z0-9_]+)\"?",
    re.IGNORECASE,
)


def _classify(step):
    """(op, name, cols, phase) of a step, from its SQL."""
    sql = field(step, "sql")
    phase = field(step, "phase")
    m = _CREATE_INDEX.match(sql)
    if m:
        cols = [c.strip().strip('"') for c in m.group(2).split(",")]
        return ("create_index", m.group(1), cols, phase)
    m = _DROP_INDEX.match(sql)
    if m:
        return ("drop_index", m.group(1), None, phase)
    up = sql.upper()
    if "RENAME COLUMN" in up:
        return ("rename_column", None, None, phase)
    if "DROP COLUMN" in up:
        return ("drop_column", None, None, phase)
    if "ADD COLUMN" in up:
        return ("add_column", None, None, phase)
    return (field(step, "kind"), None, None, phase)


def _table_steps(p, relation_key):
    steps = [s for s in field(p, "steps") if field(s, "relation_key") == relation_key]
    steps.sort(key=lambda s: field(s, "index"))
    return steps


def test_index_blocks_alter_drops_and_recreates_indexes():
    p = _run_plan(_dx_cls()())
    orders = [_classify(s) for s in _table_steps(p, "core.orders")]
    shape = [(op, phase) for op, _n, _c, phase in orders]
    assert shape == [
        ("drop_index", "drop_constraint"),
        ("drop_index", "drop_constraint"),
        ("rename_column", "rename"),
        ("create_index", "index"),
        ("create_index", "index"),
        ("drop_column", "drop"),
    ], orders

    drops = sorted(n for op, n, _c, _p in orders if op == "drop_index")
    assert drops == ["ix_note", "ix_old"], orders

    creates = {n: c for op, n, c, _p in orders if op == "create_index"}
    assert sorted(creates) == ["ix_new", "ix_note"], orders
    assert creates["ix_note"] == ["memo"], orders
    assert creates["ix_new"] == ["id"], orders

    drop_col_sql = [field(s, "sql") for s in _table_steps(p, "core.orders")
                    if _classify(s)[0] == "drop_column"]
    assert len(drop_col_sql) == 1 and "legacy" in drop_col_sql[0]

    items = [_classify(s) for s in _table_steps(p, "core.items")]
    assert [op for op, _n, _c, _p in items] == ["add_column"], items
    items_sql = [field(s, "sql") for s in _table_steps(p, "core.items")]
    assert "qty" in items_sql[0]


def test_base_dialect_index_steps_come_from_diff():
    p = _run_plan(_base_dialect_cls()())
    orders = [_classify(s) for s in _table_steps(p, "core.orders")]
    index_steps = [(op, n, c, ph) for op, n, c, ph in orders
                   if op in ("drop_index", "create_index")]

    drops = [(n, ph) for op, n, _c, ph in index_steps if op == "drop_index"]
    assert sorted(drops) == [("ix_note", "drop_constraint"), ("ix_old", "drop")], orders

    creates = {n: (c, ph) for op, n, c, ph in index_steps if op == "create_index"}
    assert sorted(creates) == ["ix_new", "ix_note"], orders
    assert creates["ix_note"] == (["memo"], "index"), orders
    assert creates["ix_new"] == (["id"], "index"), orders
    assert len(index_steps) == 4, orders

    ops = [op for op, _n, _c, _p in orders]
    assert "rename_column" in ops, orders
    rename_pos = ops.index("rename_column")
    pos = {(op, n): i for i, (op, n, _c, _p) in enumerate(orders)
           if op in ("drop_index", "create_index")}
    assert pos[("drop_index", "ix_note")] < rename_pos
    assert pos[("drop_index", "ix_old")] > rename_pos
    assert pos[("create_index", "ix_note")] > rename_pos
    assert pos[("create_index", "ix_new")] > rename_pos
    assert pos[("drop_index", "ix_old")] > pos[("create_index", "ix_note")]
    assert pos[("drop_index", "ix_old")] > pos[("create_index", "ix_new")]