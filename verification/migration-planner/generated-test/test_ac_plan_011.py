# hotdocs-criterion: sha256:9f9ff3c93473596dd9d4bf35fd925bc98cabf53f239dad1b263cb4a2f13ea368
import copy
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


def _candidate_gen_dirs():
    dirs = []
    starts = []
    mp_file = getattr(migration_planner, "__file__", None)
    if mp_file:
        starts.append(Path(mp_file).resolve())
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in dirs:
                dirs.append(p)
            g = p / "gen"
            if g.is_dir() and g not in dirs:
                dirs.append(g)
    return dirs


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _dep_path(slug)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if path is None:
            return existing
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


_CACHE = {}


def deps():
    if not _CACHE:
        _CACHE["mt"] = _dep("manifest-types")
        _CACHE["dc"] = _dep("dialect-core")
    return _CACHE["mt"], _CACHE["dc"]


def make_dx():
    _, dc = deps()

    class Dx(dc.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            caps = self.capabilities
            if dataclasses.is_dataclass(caps):
                caps = dataclasses.replace(copy.deepcopy(caps), index_blocks_alter=True)
            else:
                caps = copy.deepcopy(caps)
                if isinstance(caps, dict):
                    caps["index_blocks_alter"] = True
                else:
                    caps.index_blocks_alter = True
            self.capabilities = caps

    return Dx()


PHYS = {"integer": "INTEGER", "string": "VARCHAR"}


def col(name, typ, *, nullable=True, renamed_from=None, catalog=False):
    mt, _ = deps()
    meta = {"physical_type": PHYS[typ]} if catalog else {}
    return mt.Column(name=name, type=typ, nullable=nullable, default=None,
                     identity=False, description="", classification=None,
                     tags=[], accepted_values=None, meta=meta,
                     renamed_from=renamed_from)


def idx(name, cols):
    mt, _ = deps()
    return mt.Index(name=name, columns=list(cols), unique=False)


def node(name, columns, indexes, *, catalog):
    mt, _ = deps()
    if catalog:
        uid = "table.core." + name
        rt = "table"
        pkg = None
        ofp = None
    else:
        uid = "entity.shop." + name
        rt = "entity"
        pkg = "shop"
        ofp = "models/" + name + ".yml"
    return mt.Node(unique_id=uid, resource_type=rt, package=pkg, name=name,
                   database=None, schema="core", source_name=None,
                   description="", subject_area=None, tags=[], owner=None,
                   meta={}, columns=columns, primary_key=None, unique_keys=[],
                   foreign_keys=[], checks=[], indexes=indexes, physical={},
                   grants=[], renamed_from=None, original_file_path=ofp)


def build_manifest():
    mt, _ = deps()
    orders = node("orders", [
        col("id", "integer", nullable=False),
        col("memo", "string", renamed_from="note"),
    ], [idx("ix_note", ["memo"]), idx("ix_new", ["id"])], catalog=False)
    items = node("items", [
        col("id", "integer", nullable=False),
        col("sku", "string"),
        col("qty", "integer"),
    ], [idx("ix_sku", ["sku"])], catalog=False)
    return mt.Manifest(metadata=mt.new_metadata(), project_name="shop",
                       target_name="dev", adapter_type="duckdb",
                       defaults={"enforcement": "auto", "strict_constraints": False},
                       nodes={orders.unique_id: orders, items.unique_id: items})


def build_catalog():
    mt, _ = deps()
    orders = node("orders", [
        col("id", "integer", nullable=False, catalog=True),
        col("note", "string", catalog=True),
        col("legacy", "string", catalog=True),
    ], [idx("ix_note", ["note"]), idx("ix_old", ["legacy"])], catalog=True)
    items = node("items", [
        col("id", "integer", nullable=False, catalog=True),
        col("sku", "string", catalog=True),
    ], [idx("ix_sku", ["sku"])], catalog=True)
    return mt.Manifest(metadata=mt.new_metadata(), project_name=None,
                       target_name="dev", adapter_type="duckdb",
                       defaults={"enforcement": "auto", "strict_constraints": False},
                       nodes={orders.unique_id: orders, items.unique_id: items})


def index_name(step):
    sql = field(step, "sql")
    if field(step, "kind") == "drop_index":
        m = re.search(r"DROP\s+INDEX\s+(?:IF\s+EXISTS\s+)?(?:[\w\"]+\.)*\"?(\w+)\"?", sql, re.I)
    else:
        m = re.search(r"INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?\"?(\w+)\"?\s+ON", sql, re.I)
    assert m, sql
    return m.group(1)


def index_cols(step):
    m = re.search(r"\(([^)]*)\)\s*$", field(step, "sql").strip())
    assert m, field(step, "sql")
    return [c.strip().strip('"') for c in m.group(1).split(",")]


def entity_steps(p, uid):
    return [s for s in field(p, "steps") if field(s, "unique_id") == uid]


def check_items(p):
    items = entity_steps(p, "entity.shop.items")
    assert [field(s, "kind") for s in items] == ["add_column"], [
        (field(s, "phase"), field(s, "kind")) for s in items]
    assert "qty" in field(items[0], "sql")


def test_ac_plan_011_index_blocks_alter():
    p = migration_planner.plan(build_manifest(), build_catalog(), make_dx())
    orders = entity_steps(p, "entity.shop.orders")
    got = [(field(s, "phase"), field(s, "kind")) for s in orders]
    assert got == [
        ("drop_constraint", "drop_index"),
        ("drop_constraint", "drop_index"),
        ("rename", "rename_column"),
        ("index", "add_index"),
        ("index", "add_index"),
        ("drop", "drop_column"),
    ], got
    assert index_name(orders[0]) == "ix_note"
    assert index_name(orders[1]) == "ix_old"
    assert field(orders[0], "description") == "drop index ix_note on core.orders"
    assert field(orders[1], "description") == "drop index ix_old on core.orders"
    rn = field(orders[2], "sql")
    assert "note" in rn and "memo" in rn
    assert index_name(orders[3]) == "ix_note"
    assert index_cols(orders[3]) == ["memo"]
    assert index_name(orders[4]) == "ix_new"
    assert index_cols(orders[4]) == ["id"]
    assert field(orders[3], "description") == "create index ix_note on core.orders"
    assert field(orders[4], "description") == "create index ix_new on core.orders"
    assert "legacy" in field(orders[5], "sql")
    check_items(p)


def test_ac_plan_011_base_dialect():
    _, dc = deps()
    p = migration_planner.plan(build_manifest(), build_catalog(), dc.BaseDialect())
    orders = entity_steps(p, "entity.shop.orders")
    ix = [(i, s) for i, s in enumerate(orders)
          if field(s, "kind") in ("add_index", "drop_index")]
    got = [(field(s, "phase"), field(s, "kind"), index_name(s)) for _, s in ix]
    assert sorted(got) == sorted([
        ("drop_constraint", "drop_index", "ix_note"),
        ("index", "add_index", "ix_note"),
        ("index", "add_index", "ix_new"),
        ("drop", "drop_index", "ix_old"),
    ]), got
    for _, s in ix:
        if field(s, "kind") == "add_index" and index_name(s) == "ix_note":
            assert index_cols(s) == ["memo"]
        if field(s, "kind") == "add_index" and index_name(s) == "ix_new":
            assert index_cols(s) == ["id"]
    rename_pos = [i for i, s in enumerate(orders) if field(s, "kind") == "rename_column"]
    assert len(rename_pos) == 1
    rpos = rename_pos[0]
    pos = {(field(s, "kind"), index_name(s)): i for i, s in ix}
    assert pos[("drop_index", "ix_note")] < rpos
    assert pos[("drop_index", "ix_old")] > rpos
    assert pos[("add_index", "ix_note")] > rpos
    assert pos[("add_index", "ix_new")] > rpos
    assert pos[("drop_index", "ix_old")] > pos[("add_index", "ix_note")]
    assert pos[("drop_index", "ix_old")] > pos[("add_index", "ix_new")]
    check_items(p)