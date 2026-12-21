# hotdocs-criterion: sha256:fad0acfe250d0ecc3f85fa6cb24172f3fbc2eb229849193e11dbb53a6cc368e5
import dataclasses
import importlib.util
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


def _gen_candidates():
    starts = []
    for f in (getattr(migration_planner, "__file__", None), __file__):
        if f:
            starts.append(Path(f).resolve())
    starts.append(Path(os.getcwd()).resolve())
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p not in seen:
                seen.append(p)
    return seen


def _gen_dir():
    for p in _gen_candidates():
        if p.name == "gen" and (p / "dialect-core").is_dir():
            return p
    for p in _gen_candidates():
        if (p / "gen" / "dialect-core").is_dir():
            return p / "gen"
    raise AssertionError("cannot locate gen/dialect-core")


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    return flat if flat.is_file() else base / module_name / "__init__.py"


_DEPS = {}


def _dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    module = None
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            module = existing
    if module is None:
        module = load_module(str(path), module_name)
    _DEPS[slug] = module
    return module


def _dialect_core():
    return _dep("dialect-core")


def _manifest_types():
    return _dep("manifest-types")


def _make_dx():
    base_cls = _dialect_core().BaseDialect
    new_caps = dataclasses.replace(base_cls().capabilities, index_blocks_alter=True)

    class Dx(base_cls):
        capabilities = new_caps

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.capabilities = new_caps
            except AttributeError:
                pass

    dx = Dx()
    assert dx.capabilities.index_blocks_alter is True
    return dx


def _column(name, type_text, renamed_from=None):
    return {
        "name": name, "type": type_text, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": renamed_from,
    }


def _entity(name, columns, indexes):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": None, "unique_keys": [], "foreign_keys": [],
        "checks": [], "indexes": indexes, "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    mt = _manifest_types()
    orders = _entity(
        "orders",
        [_column("id", "integer"), _column("memo", "integer", renamed_from="note")],
        [
            {"name": "ix_note", "columns": ["memo"], "unique": False},
            {"name": "ix_new", "columns": ["id"], "unique": False},
        ],
    )
    items = _entity(
        "items",
        [_column("id", "integer"), _column("sku", "integer"), _column("qty", "integer")],
        [{"name": "ix_sku", "columns": ["sku"], "unique": False}],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": orders, "entity.shop.items": items},
    }
    return mt.manifest_from_dict(d)


def _col_row(table, name, pos):
    return {
        "table_schema": "core", "table_name": table, "column_name": name,
        "ordinal_position": pos, "data_type": "INTEGER", "is_nullable": "YES",
        "column_default": None, "comment": None, "is_identity": "NO",
    }


def _ix_row(table, name, col):
    return {
        "table_schema": "core", "table_name": table, "index_name": name,
        "is_unique": False, "column_name": col, "ordinal_position": 1,
    }


def _catalog():
    rows = {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": None},
            {"table_schema": "core", "table_name": "items", "comment": None},
        ],
        "columns": [
            _col_row("orders", "id", 1),
            _col_row("orders", "note", 2),
            _col_row("orders", "legacy", 3),
            _col_row("items", "id", 1),
            _col_row("items", "sku", 2),
        ],
        "indexes": [
            _ix_row("orders", "ix_note", "note"),
            _ix_row("orders", "ix_old", "legacy"),
            _ix_row("items", "ix_sku", "sku"),
        ],
    }
    return _dialect_core().BaseDialect().build_catalog(rows)


def _index_name(step):
    sql = field(step, "sql")
    kind = field(step, "kind")
    if kind == "drop_index":
        m = re.search(r"DROP\s+INDEX\s+(?:IF\s+EXISTS\s+)?(?:\S+\.)?([^\s.]+)\s*$", sql)
    else:
        m = re.search(r"INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?(\S+)\s+ON\s", sql)
    assert m, sql
    return m.group(1).strip('"')


def _index_cols(step):
    m = re.search(r"\(([^()]*)\)\s*$", field(step, "sql"))
    assert m, field(step, "sql")
    return [c.strip().strip('"') for c in m.group(1).split(",")]


def _steps_for(p, relation_key):
    return [s for s in field(p, "steps") if field(s, "relation_key") == relation_key]


def _run(dialect):
    return migration_planner.plan(_manifest(), _catalog(), dialect)


def _assert_items_only_add_column(p):
    items = _steps_for(p, "core.items")
    assert [field(s, "kind") for s in items] == ["add_column"], [
        (field(s, "kind"), field(s, "sql")) for s in items
    ]
    assert "qty" in field(items[0], "sql")


def test_dx_drops_and_recreates_orders_indexes_around_alters():
    p = _run(_make_dx())
    orders = _steps_for(p, "core.orders")
    shape = [(field(s, "phase"), field(s, "kind")) for s in orders]
    assert len(orders) == 6, [(field(s, "phase"), field(s, "kind"), field(s, "sql")) for s in orders]

    drops = orders[0:2]
    for s in drops:
        assert field(s, "kind") == "drop_index", shape
        assert field(s, "phase") == "drop_constraint", shape
    assert sorted(_index_name(s) for s in drops) == ["ix_note", "ix_old"]

    rename = orders[2]
    assert field(rename, "kind") == "rename_column", shape
    assert re.search(r"RENAME\s+COLUMN\s+\"?note\"?\s+TO\s+\"?memo\"?", field(rename, "sql"))

    adds = orders[3:5]
    for s in adds:
        assert field(s, "kind") == "add_index", shape
        assert field(s, "phase") == "index", shape
    by_name = {_index_name(s): s for s in adds}
    assert sorted(by_name) == ["ix_new", "ix_note"]
    assert _index_cols(by_name["ix_note"]) == ["memo"]
    assert _index_cols(by_name["ix_new"]) == ["id"]

    drop_col = orders[5]
    assert field(drop_col, "kind") == "drop_column", shape
    assert re.search(r"DROP\s+COLUMN\s+\"?legacy\"?", field(drop_col, "sql"))

    index_steps = [s for s in orders if field(s, "kind") in ("add_index", "drop_index")]
    assert len(index_steps) == 4

    _assert_items_only_add_column(p)


def test_base_dialect_index_steps_come_from_diff():
    p = _run(_dialect_core().BaseDialect())
    orders = _steps_for(p, "core.orders")
    detail = [(field(s, "phase"), field(s, "kind"), field(s, "sql")) for s in orders]

    index_steps = [s for s in orders if field(s, "kind") in ("add_index", "drop_index")]
    found = sorted((field(s, "kind"), _index_name(s), field(s, "phase")) for s in index_steps)
    assert found == sorted([
        ("drop_index", "ix_note", "drop_constraint"),
        ("add_index", "ix_note", "index"),
        ("add_index", "ix_new", "index"),
        ("drop_index", "ix_old", "drop"),
    ]), detail

    for s in index_steps:
        if field(s, "kind") == "add_index" and _index_name(s) == "ix_note":
            assert _index_cols(s) == ["memo"]
        if field(s, "kind") == "add_index" and _index_name(s) == "ix_new":
            assert _index_cols(s) == ["id"]

    kinds = [field(s, "kind") for s in orders]
    assert "rename_column" in kinds, detail
    rename_pos = kinds.index("rename_column")
    positions = {}
    for i, s in enumerate(orders):
        if field(s, "kind") in ("add_index", "drop_index"):
            positions[(field(s, "kind"), _index_name(s))] = i
    assert positions[("drop_index", "ix_note")] < rename_pos
    assert positions[("drop_index", "ix_old")] > rename_pos
    assert positions[("add_index", "ix_note")] > rename_pos
    assert positions[("add_index", "ix_new")] > rename_pos
    assert positions[("add_index", "ix_note")] < positions[("drop_index", "ix_old")]
    assert positions[("add_index", "ix_new")] < positions[("drop_index", "ix_old")]

    for s in orders[:rename_pos]:
        if field(s, "kind") == "drop_index":
            assert _index_name(s) != "ix_old", detail

    _assert_items_only_add_column(p)