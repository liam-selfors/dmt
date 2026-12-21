# hotdocs-criterion: sha256:46d9ec53d93131a279ead629237b4c34980c6eca9d8a16510dfc2b85297e8409
import dataclasses
import importlib.util
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


ENTITY_ID = "entity.shop.orders"
TABLE_ID = "table.core.orders"


def _columns(mt):
    return [
        mt.Column(name=n, type="integer", nullable=True)
        for n in ("a", "b", "c", "z")
    ]


def _build(mt):
    desired_node = mt.Node(
        unique_id=ENTITY_ID,
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=_columns(mt),
        indexes=[
            mt.Index(name="ix_a", columns=["a"]),
            mt.Index(name="ix_b", columns=["b"]),
        ],
        original_file_path="models/orders.yml",
    )
    catalog_node = mt.Node(
        unique_id=TABLE_ID,
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        columns=_columns(mt),
        indexes=[
            mt.Index(name="IX_A", columns=["a"]),
            mt.Index(name="ix_b", columns=["c"]),
            mt.Index(name="ix_z", columns=["z"]),
        ],
        original_file_path=None,
    )
    defaults = {"enforcement": "auto", "strict_constraints": False}
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults=dict(defaults),
        nodes={ENTITY_ID: desired_node},
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults=dict(defaults),
        nodes={TABLE_ID: catalog_node},
    )
    return manifest, catalog


def _dialect(dc, indexes):
    d = dc.BaseDialect()
    d.capabilities = dataclasses.replace(d.capabilities, indexes=indexes)
    return d


def _index_changes(change_set):
    return [
        c for c in field(change_set, "changes")
        if field(c, "kind") in ("add_index", "drop_index")
    ]


def test_ac_diff_009_indexes_enabled():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")
    manifest, catalog = _build(mt)
    dialect = _dialect(dc, True)

    cs = diff_engine.diff(manifest, catalog, dialect, {ENTITY_ID: {}})
    changes = _index_changes(cs)

    adds = [c for c in changes if field(c, "kind") == "add_index"]
    drops = [c for c in changes if field(c, "kind") == "drop_index"]

    assert len(adds) == 1, changes
    assert len(drops) == 2, changes

    add = adds[0]
    assert field(add, "unique_id") == ENTITY_ID
    assert field(add, "classification") == "safe"
    assert "ix_b" in (field(add, "message") or "").lower()
    assert "ix_a" not in (field(add, "message") or "").lower()

    drop_names = sorted(str(field(c, "detail")["name"]).lower() for c in drops)
    assert drop_names == ["ix_b", "ix_z"], drops
    for c in drops:
        assert field(c, "classification") == "safe"

    for c in changes:
        detail = field(c, "detail") or {}
        name = str(detail.get("name", "")).lower()
        assert name != "ix_a"


def test_ac_diff_009_indexes_disabled():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")
    manifest, catalog = _build(mt)
    dialect = _dialect(dc, False)

    cs = diff_engine.diff(manifest, catalog, dialect, {ENTITY_ID: {}})
    assert _index_changes(cs) == []