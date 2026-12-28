# hotdocs-criterion: sha256:aab75024424389913a59d7bf57589da0d11e574b2fb640f17ae4510258c6da94
import dataclasses
import importlib.util
import os
import re
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gens():
    seen = []
    starts = []
    mp_file = getattr(migration_planner, "__file__", None)
    if mp_file:
        starts.append(Path(mp_file).resolve())
    starts.append(Path(os.getcwd()).resolve() / "x")
    starts.append(Path(__file__).resolve())
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


_DEPS = {}


def _dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None:
        _DEPS[slug] = existing
        return existing
    for gen in _candidate_gens():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        for path in (flat, pkg):
            if path.is_file():
                mod = load_module(str(path), module_name)
                _DEPS[slug] = mod
                return mod
    raise RuntimeError("cannot locate dependency " + slug)


def _types():
    mt = _dep("manifest-types")
    return mt, mt.Manifest, mt.Node, mt.Column, mt.Index


def _base_dialect_cls():
    return _dep("dialect-core").BaseDialect


def make_dx():
    BaseDialect = _base_dialect_cls()

    class Dx(BaseDialect):
        name = "dx"
        variant = None

    d = Dx()
    base_caps = getattr(BaseDialect, "capabilities", None)
    if base_caps is None or not dataclasses.is_dataclass(base_caps):
        base_caps = BaseDialect().capabilities
    d.name = "dx"
    d.variant = None
    d.capabilities = dataclasses.replace(base_caps, dialect="dx", index_blocks_alter=True)
    return d


def make_base():
    return _base_dialect_cls()()


def _node(unique_id, resource_type, package, name, columns, indexes, original_file_path):
    _, _, Node, _, _ = _types()
    return Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=indexes,
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def _cat_col(name):
    _, _, _, Column, _ = _types()
    return Column(name=name, type="integer", nullable=True, default=None,
                  meta={"physical_type": "INTEGER"})


def _col(name, renamed_from=None):
    _, _, _, Column, _ = _types()
    return Column(name=name, type="integer", nullable=True, default=None,
                  renamed_from=renamed_from)


def _ix(name, cols):
    _, _, _, _, Index = _types()
    return Index(name=name, columns=list(cols), unique=False)


def build_catalog():
    mt, Manifest, _, _, _ = _types()
    orders = _node(
        "table.core.orders", "table", None, "orders",
        [_cat_col("id"), _cat_col("note"), _cat_col("legacy")],
        [_ix("ix_note", ["note"]), _ix("ix_old", ["legacy"])],
        None,
    )
    items = _node(
        "table.core.items", "table", None, "items",
        [_cat_col("id"), _cat_col("sku")],
        [_ix("ix_sku", ["sku"])],
        None,
    )
    return Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={orders.unique_id: orders, items.unique_id: items},
    )


def build_manifest():
    mt, Manifest, _, _, _ = _types()
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders",
        [_col("id"), _col("memo", renamed_from="note")],
        [_ix("ix_note", ["memo"]), _ix("ix_new", ["id"])],
        "models/orders.yml",
    )
    items = _node(
        "entity.shop.items", "entity", "shop", "items",
        [_col("id"), _col("sku"), _col("qty")],
        [_ix("ix_sku", ["sku"])],
        "models/items.yml",
    )
    return Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={orders.unique_id: orders, items.unique_id: items},
    )


def _steps_for(p, unique_id):
    return [s for s in field(p, "steps") if field(s, "unique_id") == unique_id]


def _names(sql, name):
    return re.search(r"\b" + re.escape(name) + r"\b", sql) is not None


def _index_steps(steps):
    return [s for s in steps if field(s, "kind") in ("add_index", "drop_index")]


def _describe(steps):
    return [(field(s, "kind"), field(s, "phase"), field(s, "sql")) for s in steps]


def test_dx_drops_and_recreates_orders_indexes():
    p = migration_planner.plan(build_manifest(), build_catalog(), make_dx())
    orders = _steps_for(p, "entity.shop.orders")
    kinds = [field(s, "kind") for s in orders]
    assert kinds == ["drop_index", "drop_index", "rename_column",
                     "add_index", "add_index", "drop_column"], _describe(orders)

    d1, d2, ren, a1, a2, dropcol = orders

    assert field(d1, "phase") == "drop_constraint"
    assert _names(field(d1, "sql"), "ix_note")
    assert field(d1, "description") == "drop index ix_note on core.orders"
    assert field(d2, "phase") == "drop_constraint"
    assert _names(field(d2, "sql"), "ix_old")
    assert field(d2, "description") == "drop index ix_old on core.orders"
    for s in (d1, d2):
        assert field(s, "classification") == "safe"
        assert field(s, "relation_key") == "core.orders"
        assert list(field(s, "reasons")) == []

    assert field(ren, "phase") == "rename"
    assert _names(field(ren, "sql"), "note") and _names(field(ren, "sql"), "memo")

    assert field(a1, "phase") == "index"
    assert _names(field(a1, "sql"), "ix_note")
    assert re.search(r"\(\s*memo\s*\)", field(a1, "sql")), field(a1, "sql")
    assert field(a1, "description") == "create index ix_note on core.orders"
    assert field(a2, "phase") == "index"
    assert _names(field(a2, "sql"), "ix_new")
    assert field(a2, "description") == "create index ix_new on core.orders"
    for s in (a1, a2):
        assert field(s, "classification") == "safe"
        assert field(s, "relation_key") == "core.orders"
        assert list(field(s, "reasons")) == []

    assert field(dropcol, "phase") == "drop"
    assert _names(field(dropcol, "sql"), "legacy")

    items = _steps_for(p, "entity.shop.items")
    assert [field(s, "kind") for s in items] == ["add_column"], _describe(items)
    assert _names(field(items[0], "sql"), "qty")


def test_base_dialect_uses_diff_index_changes():
    p = migration_planner.plan(build_manifest(), build_catalog(), make_base())
    all_steps = list(field(p, "steps"))
    orders = _steps_for(p, "entity.shop.orders")
    idx = _index_steps(orders)

    def find(kind, name):
        return [s for s in idx if field(s, "kind") == kind and _names(field(s, "sql"), name)]

    drop_note = find("drop_index", "ix_note")
    add_note = find("add_index", "ix_note")
    add_new = find("add_index", "ix_new")
    drop_old = find("drop_index", "ix_old")
    assert len(drop_note) == 1, _describe(idx)
    assert len(add_note) == 1, _describe(idx)
    assert len(add_new) == 1, _describe(idx)
    assert len(drop_old) == 1, _describe(idx)
    assert len(idx) == 4, _describe(idx)

    assert field(drop_note[0], "phase") == "drop_constraint"
    assert field(add_note[0], "phase") == "index"
    assert re.search(r"\(\s*memo\s*\)", field(add_note[0], "sql")), field(add_note[0], "sql")
    assert field(add_new[0], "phase") == "index"
    assert field(drop_old[0], "phase") == "drop"

    pos = {id(s): i for i, s in enumerate(all_steps)}
    assert pos[id(drop_note[0])] < pos[id(add_note[0])] < pos[id(drop_old[0])]
    assert pos[id(add_new[0])] < pos[id(drop_old[0])]

    renames = [s for s in orders if field(s, "kind") == "rename_column"]
    assert len(renames) == 1, _describe(orders)
    rename_pos = pos[id(renames[0])]
    for s in all_steps[:rename_pos]:
        assert not (field(s, "kind") == "drop_index" and _names(field(s, "sql"), "ix_old")), \
            _describe(all_steps)
    assert pos[id(drop_old[0])] > rename_pos