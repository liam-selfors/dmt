# hotdocs-criterion: sha256:d77bf744609737f6c87bbb0596cb5f8ca9cee79534b287d0646b76655c5ecaf8
"""AC-DIFF-009: indexes are matched by name case-insensitively; missing ones
are added, extra ones dropped, and a name match with different columns gives
both; indexes are compared only when capabilities.indexes is true."""

import dataclasses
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


def _module_file(slug, gen):
    module_name = slug.replace("-", "_")
    base = Path(gen) / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _candidate_gens():
    seen = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            seen.append(p)
        if (p / "gen").is_dir():
            seen.append(p / "gen")
    cwd = Path(os.getcwd()).resolve()
    for p in [cwd] + list(cwd.parents):
        if p.name == "gen":
            seen.append(p)
        if (p / "gen").is_dir():
            seen.append(p / "gen")
    here_test = Path(__file__).resolve()
    for p in here_test.parents:
        if (p / "gen").is_dir():
            seen.append(p / "gen")
    out = []
    for g in seen:
        if g not in out:
            out.append(g)
    return out


def _find_gen():
    for g in _candidate_gens():
        if _module_file("manifest-types", g) and _module_file("dialect-core", g):
            return g
    return None


def _load_dep(slug, gen):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _module_file(slug, gen) if gen is not None else None
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if path is None:
            return existing
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


_STATE = {}


def _deps():
    if not _STATE:
        gen = _find_gen()
        _STATE["gen"] = gen
        _STATE["repo_root"] = str(gen.parent) if gen is not None else None
        _STATE["mt"] = _load_dep("manifest-types", gen)
        _STATE["dc"] = _load_dep("dialect-core", gen)
    return _STATE


def _desired(mt):
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[mt.Column(name=n, type="integer") for n in ("a", "b", "c", "z")],
        indexes=[
            mt.Index(name="ix_a", columns=["a"]),
            mt.Index(name="ix_b", columns=["b"]),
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
        schema="core",
        columns=[
            mt.Column(name=n, type="integer", meta={"physical_type": "INTEGER"})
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
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.orders": node},
    )


def _dialect(dc, indexes):
    d = dc.BaseDialect()
    caps = dataclasses.replace(d.capabilities, indexes=indexes)
    try:
        d.capabilities = caps
        if d.capabilities.indexes == indexes:
            return d
    except AttributeError:
        pass
    sub = type("IndexDialect", (dc.BaseDialect,), {"capabilities": property(lambda self: caps)})
    return sub()


KNOWN = ("ix_a", "ix_b", "ix_z")


def _index_name(change):
    detail = field(change, "detail") or {}
    name = detail.get("name") if isinstance(detail, dict) else getattr(detail, "name", None)
    if name:
        return str(name).lower()
    constraint = field(change, "constraint")
    if constraint:
        return str(constraint).lower()
    message = str(field(change, "message") or "").lower()
    found = [k for k in KNOWN if k in message]
    assert len(found) == 1, "cannot identify index name in change: " + repr(change)
    return found[0]


def _index_changes(cs):
    return [
        c for c in field(cs, "changes")
        if field(c, "kind") in ("add_index", "drop_index")
    ]


def _run(indexes):
    s = _deps()
    mt, dc = s["mt"], s["dc"]
    return diff_engine.diff(
        _desired(mt), _catalog(mt), _dialect(dc, indexes),
        {"entity.shop.orders": {}}, repo_root=s["repo_root"],
    )


def test_ac_diff_009_indexes_compared_when_capable():
    cs = _run(True)
    changes = _index_changes(cs)
    got = sorted((field(c, "kind"), _index_name(c)) for c in changes)
    assert got == [
        ("add_index", "ix_b"),
        ("drop_index", "ix_b"),
        ("drop_index", "ix_z"),
    ], got
    for c in changes:
        assert field(c, "classification") == "safe"
        assert _index_name(c) != "ix_a"


def test_ac_diff_009_indexes_ignored_when_not_capable():
    cs = _run(False)
    assert _index_changes(cs) == []