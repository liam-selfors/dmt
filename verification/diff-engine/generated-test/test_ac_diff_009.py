# hotdocs-criterion: sha256:714bf59c824d2b3285b3cff58b2dbc0693750ae5b8cf976afbc5756744048bb0
import copy
import importlib.util
import os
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


def _gen_dirs():
    dirs = []
    try:
        for p in Path(diff_engine.__file__).resolve().parents:
            if p.name == "gen" and p not in dirs:
                dirs.append(p)
    except Exception:
        pass
    for start in (Path(__file__).resolve(), Path(os.getcwd()).resolve()):
        for p in [start] + list(start.parents):
            cand = p / "gen"
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    return dirs


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise FileNotFoundError("cannot locate dependency " + slug)


def _dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


_CACHE = {}


def _mods():
    if not _CACHE:
        _CACHE["mt"] = _dep("manifest-types")
        _CACHE["dc"] = _dep("dialect-core")
    return _CACHE["mt"], _CACHE["dc"]


def _metadata(mt):
    return mt.new_metadata()


def _manifest():
    mt, _ = _mods()
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name=n, type="bigint", nullable=True)
            for n in ("a", "b", "c", "z")
        ],
        indexes=[
            mt.Index(name="ix_a", columns=["a"]),
            mt.Index(name="ix_b", columns=["b"]),
        ],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=_metadata(mt),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": node},
    )


def _catalog():
    mt, _ = _mods()
    node = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=[
            mt.Column(
                name=n, type="bigint", nullable=True,
                meta={"physical_type": "BIGINT"},
            )
            for n in ("a", "b", "c", "z")
        ],
        indexes=[
            mt.Index(name="IX_A", columns=["a"]),
            mt.Index(name="ix_b", columns=["c"]),
            mt.Index(name="ix_z", columns=["z"]),
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=_metadata(mt),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.orders": node},
    )


def _dialect(indexes):
    _, dc = _mods()
    d = dc.BaseDialect()
    caps = copy.deepcopy(d.capabilities)
    if isinstance(caps, dict):
        caps["indexes"] = indexes
    else:
        setattr(caps, "indexes", indexes)
    d.capabilities = caps
    assert field(d.capabilities, "indexes") is indexes
    return d


def _index_changes(indexes):
    cs = diff_engine.diff(
        _manifest(), _catalog(), _dialect(indexes), {"entity.shop.orders": {}}
    )
    return [
        c for c in field(cs, "changes")
        if field(c, "kind") in ("add_index", "drop_index")
    ]


def _label(change):
    detail = field(change, "detail") or {}
    parts = [
        str(field(change, "constraint") or ""),
        str(detail.get("name", "") if isinstance(detail, dict) else ""),
        str(field(change, "message") or ""),
    ]
    return " ".join(parts).lower()


def test_indexes_compared_when_capability_true():
    changes = _index_changes(True)
    adds = [c for c in changes if field(c, "kind") == "add_index"]
    drops = [c for c in changes if field(c, "kind") == "drop_index"]

    assert len(adds) == 1, changes
    assert "ix_b" in _label(adds[0])
    assert "ix_a" not in _label(adds[0])
    assert field(adds[0], "classification") == "safe"

    assert len(drops) == 2, changes
    drop_names = sorted(str(field(c, "detail")["name"]).lower() for c in drops)
    assert drop_names == ["ix_b", "ix_z"]
    for c in drops:
        assert field(c, "classification") == "safe"

    for c in changes:
        assert "ix_a" not in _label(c)


def test_indexes_not_compared_when_capability_false():
    assert _index_changes(False) == []