# hotdocs-criterion: sha256:6a680eb4d040a22d3326914fabd4d015e4fa0a1d9071e3ed4e0cceb75625c647
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    seen = []
    starts = [Path(diff_engine.__file__).resolve(), Path(__file__).resolve(), Path.cwd().resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir():
                if p not in seen:
                    seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None:
            return existing
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


def _deps():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    return mt, dc


def _columns(mt, catalog):
    cols = []
    for name in ["a", "b", "c", "z"]:
        meta = {"physical_type": "INTEGER"} if catalog else {}
        cols.append(mt.Column(name=name, type="integer", nullable=True, meta=meta))
    return cols


def _desired(mt):
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=_columns(mt, False),
        indexes=[
            mt.Index(name="ix_a", columns=["a"], unique=False),
            mt.Index(name="ix_b", columns=["b"], unique=False),
        ],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def _catalog(mt):
    node = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        columns=_columns(mt, True),
        indexes=[
            mt.Index(name="IX_A", columns=["a"], unique=False),
            mt.Index(name="ix_b", columns=["c"], unique=False),
            mt.Index(name="ix_z", columns=["z"], unique=False),
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def _dialect(dc, indexes):
    d = dc.BaseDialect(quoting=False)
    caps = dataclasses.replace(d.capabilities, indexes=indexes)
    try:
        d.capabilities = caps
        if d.capabilities.indexes == indexes:
            return d
    except Exception:
        pass
    sub = type("IndexCapDialect", (dc.BaseDialect,), {"capabilities": caps})
    d = sub(quoting=False)
    assert d.capabilities.indexes == indexes
    return d


def _index_changes(changeset):
    return [c for c in field(changeset, "changes")
            if field(c, "kind") in ("add_index", "drop_index")]


def _modes():
    return {"entity.shop.orders": {}}


def test_indexes_compared_when_capability_true():
    mt, dc = _deps()
    cs = diff_engine.diff(_desired(mt), _catalog(mt), _dialect(dc, True), _modes())
    changes = _index_changes(cs)

    adds = [c for c in changes if field(c, "kind") == "add_index"]
    drops = [c for c in changes if field(c, "kind") == "drop_index"]

    assert len(adds) == 1, changes
    add = adds[0]
    add_text = (str(field(add, "constraint") or "") + " " + str(field(add, "message") or "")).lower()
    assert "ix_b" in add_text, add
    assert "ix_a" not in add_text, add
    assert field(add, "classification") == "safe"

    assert len(drops) == 2, changes
    drop_names = sorted(str(field(field(c, "detail"), "name")).lower() for c in drops)
    assert drop_names == ["ix_b", "ix_z"], drops
    for c in drops:
        assert field(c, "classification") == "safe"

    for c in changes:
        detail = field(c, "detail") or {}
        name = detail.get("name") if isinstance(detail, dict) else getattr(detail, "name", None)
        assert str(name or "").lower() != "ix_a", c


def test_no_index_changes_when_capability_false():
    mt, dc = _deps()
    cs = diff_engine.diff(_desired(mt), _catalog(mt), _dialect(dc, False), _modes())
    assert _index_changes(cs) == []