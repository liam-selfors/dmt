# hotdocs-criterion: sha256:401bf63c7dc08f05b5560bee75a34d557aae41b1681adf14c56284376da8379f
"""AC-DIFF-009: indexes are matched by name case-insensitively and compared
only when the dialect's capabilities.indexes is true."""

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


def _gen_candidates():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in seen:
                seen.append(cand)
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in seen:
        seen.append(cwd_gen)
    return seen


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("cannot locate dependency " + slug)


_CACHE = {}


def _dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _CACHE[slug] = existing
        return existing
    path = _dependency_path(slug)
    module = load_module(str(path), module_name)
    _CACHE[slug] = module
    return module


def _dialect(indexes):
    dialect_core = _dep("dialect-core")
    dialect = dialect_core.BaseDialect()
    dialect.capabilities = dataclasses.replace(dialect.capabilities, indexes=indexes)
    return dialect


def _columns(mt, with_meta):
    cols = []
    for name in ["a", "b", "c", "z"]:
        meta = {"physical_type": "INTEGER"} if with_meta else {}
        cols.append(mt.Column(name=name, type="integer", nullable=True, meta=meta))
    return cols


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def _desired(mt):
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=_columns(mt, False),
        indexes=[
            mt.Index(name="ix_a", columns=["a"], unique=False),
            mt.Index(name="ix_b", columns=["b"], unique=False),
        ],
        original_file_path="models/orders.yml",
    )
    return _manifest(mt, "shop", [node])


def _catalog(mt):
    node = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=_columns(mt, True),
        indexes=[
            mt.Index(name="IX_A", columns=["a"], unique=False),
            mt.Index(name="ix_b", columns=["c"], unique=False),
            mt.Index(name="ix_z", columns=["z"], unique=False),
        ],
        original_file_path=None,
    )
    return _manifest(mt, None, [node])


def _run(indexes):
    mt = _dep("manifest-types")
    result = diff_engine.diff(
        _desired(mt),
        _catalog(mt),
        _dialect(indexes),
        {"entity.shop.orders": {}},
    )
    return list(field(result, "changes"))


def _index_changes(changes):
    return [c for c in changes if field(c, "kind") in ("add_index", "drop_index")]


def _detail_name(change):
    detail = field(change, "detail")
    return str(field(detail, "name")).lower()


def test_indexes_compared_case_insensitively_when_supported():
    changes = _index_changes(_run(True))

    adds = [c for c in changes if field(c, "kind") == "add_index"]
    drops = [c for c in changes if field(c, "kind") == "drop_index"]

    # Exactly one add_index: ix_b (columns changed). ix_a matches IX_A.
    assert len(adds) == 1, changes
    assert field(adds[0], "unique_id") == "entity.shop.orders"
    assert field(adds[0], "classification") == "safe"
    msg = str(field(adds[0], "message")).lower()
    assert "ix_b" in msg, msg
    assert "ix_a" not in msg, msg

    # drop_index ix_b and ix_z, nothing for ix_a / IX_A.
    assert len(drops) == 2, changes
    drop_names = sorted(_detail_name(c) for c in drops)
    assert drop_names == ["ix_b", "ix_z"]
    for c in drops:
        assert field(c, "classification") == "safe"


def test_no_index_changes_when_indexes_unsupported():
    changes = _index_changes(_run(False))
    assert changes == []