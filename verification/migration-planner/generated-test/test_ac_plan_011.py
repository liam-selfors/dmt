# hotdocs-criterion: sha256:06ff5d9209b5898e252fcfd8f9de5cf6303174f7955dae5ae310692ae22451e0
import copy
import dataclasses
import importlib.util
import os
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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    here = Path(migration_planner.__file__).resolve()
    bases = []
    for p in here.parents:
        if p.name == "gen":
            bases.append(p / slug)
        bases.append(p / "gen" / slug)
    out = []
    for base in bases:
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            out.append(flat)
        elif pkg.is_file():
            out.append(pkg)
    return out


def load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    paths = _candidate_paths(slug)
    assert paths, "cannot locate dependency " + slug
    return load_module(str(paths[0]), module_name)


_DEPS = {}


def deps():
    if not _DEPS:
        _DEPS["dialect_core"] = load_dep("dialect-core")
        _DEPS["manifest_types"] = load_dep("manifest-types")
    return _DEPS["dialect_core"], _DEPS["manifest_types"]


PHYS = {"integer": "INTEGER", "string": "VARCHAR"}


def make_dx():
    dialect_core, _ = deps()
    base_cls = dialect_core.BaseDialect

    class Dx(base_cls):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            caps = base_cls().capabilities
            try:
                new_caps = dataclasses.replace(caps, index_blocks_alter=True)
            except TypeError:
                new_caps = copy.deepcopy(caps)
                if isinstance(new_caps, dict):
                    new_caps["index_blocks_alter"] = True
                else:
                    new_caps.index_blocks_alter = True
            self.capabilities = new_caps

    return Dx()


def build_inputs():
    _, mt = deps()
    Manifest, Node, Column, Index = mt.Manifest, mt.Node, mt.Column, mt.Index

    def col(name, type_, catalog=False, renamed_from=None):
        meta = {"physical_type": PHYS[type_]} if catalog else {}
        return Column(name=name, type=type_, nullable=True, default=None, identity=False,
                      description="", meta=meta, renamed_from=renamed_from)

    def entity(name, columns, indexes):
        return Node(unique_id="entity.shop." + name, resource_type="entity", package="shop",
                    name=name, database=None, schema="core", source_name=None,
                    description="", columns=columns, indexes=indexes, renamed_from=None,
                    original_file_path="models/" + name + ".yml")

    def table(name, columns, indexes):
        return Node(unique_id="table.core." + name, resource_type="table", package=None,
                    name=name, database=None, schema="core", source_name=None,
                    description="", columns=columns, indexes=indexes, renamed_from=None,
                    original_file_path=None)

    def manifest(project_name, nodes):
        return Manifest(metadata=mt.new_metadata(), project_name=project_name,
                        target_name="dev", adapter_type="duckdb",
                        defaults={"enforcement": "auto", "strict_constraints": False},
                        nodes={n.unique_id: n for n in nodes})

    orders = entity(
        "orders",
        [col("id", "integer"), col("memo", "string", renamed_from="note")],
        [Index(name="ix_note", columns=["memo"], unique=False),
         Index(name="ix_new", columns=["id"], unique=False)],
    )
    items = entity(
        "items",
        [col("id", "integer"), col("sku", "string"), col("qty", "integer")],
        [Index(name="ix_sku", columns=["sku"], unique=False)],
    )
    c_orders = table(
        "orders",
        [col("id", "integer", catalog=True), col("note", "string", catalog=True),
         col("legacy", "string", catalog=True)],
        [Index(name="ix_note", columns=["note"], unique=False),
         Index(name="ix_old", columns=["legacy"], unique=False)],
    )
    c_items = table(
        "items",
        [col("id", "integer", catalog=True), col("sku", "string", catalog=True)],
        [Index(name="ix_sku", columns=["sku"], unique=False)],
    )
    return manifest("shop", [orders, items]), manifest(None, [c_orders, c_items])


def _steps_for(p, relation_key):
    return [s for s in field(p, "steps") if field(s, "relation_key") == relation_key]


INDEX_NAMES = ["ix_note", "ix_old", "ix_new", "ix_sku"]


def _names(step):
    sql = field(step, "sql")
    return [c for c in INDEX_NAMES if c in sql]


def test_index_blocks_alter_drops_and_recreates_orders_indexes():
    manifest, catalog = build_inputs()
    p = migration_planner.plan(manifest, catalog, make_dx())
    orders = _steps_for(p, "core.orders")
    shape = [(field(s, "phase"), field(s, "kind")) for s in orders]
    assert shape == [
        ("drop_constraint", "drop_index"),
        ("drop_constraint", "drop_index"),
        ("rename", "rename_column"),
        ("index", "add_index"),
        ("index", "add_index"),
        ("drop", "drop_column"),
    ], shape

    drops = [_names(s) for s in orders[0:2]]
    assert drops == [["ix_note"], ["ix_old"]], drops

    rename_sql = field(orders[2], "sql")
    assert "note" in rename_sql and "memo" in rename_sql

    adds = [_names(s) for s in orders[3:5]]
    assert adds == [["ix_note"], ["ix_new"]], adds
    assert "memo" in field(orders[3], "sql")

    assert "legacy" in field(orders[5], "sql")

    for s in orders[0:2] + orders[3:5]:
        assert list(field(s, "reasons")) == []

    items = _steps_for(p, "core.items")
    assert [field(s, "kind") for s in items] == ["add_column"], items
    assert "qty" in field(items[0], "sql")


def test_base_dialect_takes_index_steps_from_diff():
    dialect_core, _ = deps()
    manifest, catalog = build_inputs()
    p = migration_planner.plan(manifest, catalog, dialect_core.BaseDialect())
    orders = _steps_for(p, "core.orders")
    index_steps = [s for s in orders if field(s, "kind") in ("add_index", "drop_index")]
    shape = [(field(s, "phase"), field(s, "kind"), tuple(_names(s))) for s in index_steps]
    assert len(shape) == 4, shape
    assert shape[0] == ("drop_constraint", "drop_index", ("ix_note",)), shape
    assert sorted(shape[1:3]) == sorted([
        ("index", "add_index", ("ix_note",)),
        ("index", "add_index", ("ix_new",)),
    ]), shape
    assert shape[3] == ("drop", "drop_index", ("ix_old",)), shape

    add_note = [s for s in index_steps
                if field(s, "kind") == "add_index" and _names(s) == ["ix_note"]]
    assert "memo" in field(add_note[0], "sql")

    for s in index_steps:
        assert len(list(field(s, "reasons"))) == 1

    kinds = [field(s, "kind") for s in orders]
    assert "rename_column" in kinds
    rename_pos = kinds.index("rename_column")
    for i, s in enumerate(orders):
        if field(s, "kind") == "drop_index" and _names(s) == ["ix_old"]:
            assert i > rename_pos