# hotdocs-criterion: sha256:8cec983eaad00b291d70bc79e3d60798ceb4951965394e6bf926fcbd2e6e3e12
import copy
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
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        chain = [start] + list(start.parents)
        for p in chain:
            if p.name == "gen" and p.is_dir() and p not in seen:
                seen.append(p)
        for p in chain:
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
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
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.isfile(existing.__file__):
            return existing
    path = _dep_path(slug)
    assert path is not None, "cannot locate dependency " + slug
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


UID = "entity.shop.t"
CK = "ck_t_status_values"
MODES = {UID: {CK: "native"}}


def _entity(mt, accepted):
    return mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[mt.Column(name="status", type="string", accepted_values=list(accepted))],
        checks=[],
        original_file_path="models/t.yml",
    )


def _manifest(mt, accepted):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: _entity(mt, accepted)},
    )


def _catalog(mt, checks):
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[mt.Column(name="status", type="string")],
        checks=[mt.Check(name=n, expression=e) for n, e in checks],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def _dialect(dc, constraint_names):
    d = dc.BaseDialect()
    d.capabilities = dataclasses.replace(d.capabilities, constraint_names=constraint_names)
    return d


def _check_changes(cs):
    out = []
    for c in field(cs, "changes"):
        kind = field(c, "kind")
        if kind in ("add_constraint", "drop_constraint"):
            ck = field(c, "constraint_kind")
            if ck not in (None, "check"):
                continue
            name = field(c, "constraint")
            if not name:
                detail = field(c, "detail") or {}
                name = detail.get("name")
            out.append((kind, name))
    return out


def test_ac_diff_013_check_matching():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    manifest = _manifest(mt, ["a", "b"])

    rendered = _dialect(dc, True).accepted_value_checks(manifest.nodes[UID])
    assert [(field(c, "name"), field(c, "expression")) for c in rendered] == [
        (CK, "status IN ('a', 'b')")
    ]

    first = diff_engine.diff(
        manifest,
        _catalog(mt, [(CK, "(status IN ('a', 'b'))")]),
        _dialect(dc, True),
        MODES,
        previous=copy.deepcopy(manifest),
    )
    assert _check_changes(first) == []

    second = diff_engine.diff(
        manifest,
        _catalog(mt, [("t_status_check", "(status IN ('a', 'b'))")]),
        _dialect(dc, False),
        MODES,
        previous=copy.deepcopy(manifest),
    )
    assert _check_changes(second) == []

    third = diff_engine.diff(
        manifest,
        _catalog(mt, [(CK, "(status IN ('a'))")]),
        _dialect(dc, True),
        MODES,
        previous=_manifest(mt, ["a"]),
    )
    assert _check_changes(third) == [
        ("drop_constraint", CK),
        ("add_constraint", CK),
    ]

    empty = diff_engine.diff(
        manifest,
        _catalog(mt, []),
        _dialect(dc, True),
        MODES,
        previous=copy.deepcopy(manifest),
    )
    assert _check_changes(empty) == [("add_constraint", CK)]