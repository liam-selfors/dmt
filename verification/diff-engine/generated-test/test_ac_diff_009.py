# hotdocs-criterion: sha256:e2a03c3af7fc298bab5c7feaef04dc03c48a3d4e71daeb77849de8ea5363af95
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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    here = Path(diff_engine.__file__).resolve()
    candidates = []
    for p in here.parents:
        if p.name == "gen":
            candidates.append(p / slug)
        candidates.append(p / "gen" / slug)
    candidates.append(Path.cwd() / "gen" / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("cannot locate dependency " + repr(slug))


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _deps():
    return _load_dep("manifest-types"), _load_dep("dialect-core")


def _columns(mt, catalog):
    cols = []
    for n in ("a", "b", "c", "z"):
        meta = {"physical_type": "INTEGER"} if catalog else {}
        cols.append(mt.Column(name=n, type="integer", nullable=True, meta=meta))
    return cols


def _manifest(mt):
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
        nodes={"entity.shop.orders": node},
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
        nodes={"table.core.orders": node},
    )


def _dialect(dc, indexes):
    d = dc.BaseDialect()
    # instance-level copy so shared capabilities are never mutated
    d.capabilities = dataclasses.replace(d.capabilities, indexes=indexes)
    return d


def _index_changes(cs):
    return [
        c for c in field(cs, "changes")
        if field(c, "kind") in ("add_index", "drop_index")
    ]


def test_indexes_matched_case_insensitively_when_supported():
    mt, dc = _deps()
    cs = diff_engine.diff(
        _manifest(mt), _catalog(mt), _dialect(dc, True), {"entity.shop.orders": {}}
    )
    changes = _index_changes(cs)
    adds = [c for c in changes if field(c, "kind") == "add_index"]
    drops = [c for c in changes if field(c, "kind") == "drop_index"]

    assert len(adds) == 1, changes
    assert len(drops) == 2, changes

    drop_names = sorted(field(c, "detail")["name"].lower() for c in drops)
    assert drop_names == ["ix_b", "ix_z"]

    add = adds[0]
    assert field(add, "unique_id") == "entity.shop.orders"
    assert field(add, "classification") == "safe"
    assert field(add, "detail") == {}
    for c in drops:
        assert field(c, "classification") == "safe"

    # nothing for ix_a
    assert "ix_a" not in (field(add, "message") or "").lower()


def test_indexes_not_compared_when_unsupported():
    mt, dc = _deps()
    cs = diff_engine.diff(
        _manifest(mt), _catalog(mt), _dialect(dc, False), {"entity.shop.orders": {}}
    )
    assert _index_changes(cs) == []