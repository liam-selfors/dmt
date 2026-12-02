# hotdocs-criterion: sha256:3eb4a7a9233e0684bde575d43fe2c78c874191c09a5ce2068fccd1b0c44b159e
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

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
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    except Exception:
        pass
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in dirs:
        dirs.append(cwd_gen)
    return dirs


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        flat = gen / slug / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = gen / slug / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None or (existing_file and Path(existing_file).resolve() == path.resolve()):
            return existing
    if path is None:
        pytest.fail("cannot locate dependency " + slug)
    return load_module(str(path), module_name)


UID = "entity.p.t"
CK = "ck_t_status_values"
MODES = {UID: {CK: "native"}}


def metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "x",
    }


def entity(mt, accepted):
    return mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema="core",
        columns=[mt.Column(name="status", type="string", accepted_values=list(accepted))],
        checks=[],
        original_file_path="models/t.yml",
    )


def project_manifest(mt, accepted):
    return mt.Manifest(
        metadata=metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: entity(mt, accepted)},
    )


def catalog(mt, checks):
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=[mt.Column(name="status", type="string", meta={"physical_type": "VARCHAR"})],
        checks=[mt.Check(name=n, expression=e) for n, e in checks],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def make_dialect(dc, constraint_names):
    d = dc.BaseDialect()
    d.capabilities = dataclasses.replace(d.capabilities, constraint_names=constraint_names)
    return d


def constraint_changes(cs):
    return [
        c for c in field(cs, "changes")
        if field(c, "kind") in ("add_constraint", "drop_constraint")
    ]


def test_ac_diff_013_check_matching():
    mt = load_dep("manifest-types")
    dc = load_dep("dialect-core")

    manifest = project_manifest(mt, ["a", "b"])
    d_named = make_dialect(dc, True)
    d_unnamed = make_dialect(dc, False)

    # Precondition: real dialect-core accepted_value_checks rendering
    avc = d_named.accepted_value_checks(manifest.nodes[UID])
    assert len(avc) == 1
    assert field(avc[0], "name") == CK
    assert field(avc[0], "expression") == "status IN ('a', 'b')"

    # First: names kept, catalog holds same check (parenthesized)
    cs1 = diff_engine.diff(
        manifest,
        catalog(mt, [(CK, "(status IN ('a', 'b'))")]),
        d_named,
        MODES,
        previous=project_manifest(mt, ["a", "b"]),
    )
    assert constraint_changes(cs1) == []

    # Second: names not kept, catalog check has platform-generated name
    cs2 = diff_engine.diff(
        manifest,
        catalog(mt, [("t_status_check", "(status IN ('a', 'b'))")]),
        d_unnamed,
        MODES,
        previous=project_manifest(mt, ["a", "b"]),
    )
    assert constraint_changes(cs2) == []

    # Third: same name, expression changed
    cs3 = diff_engine.diff(
        manifest,
        catalog(mt, [(CK, "(status IN ('a'))")]),
        d_named,
        MODES,
        previous=project_manifest(mt, ["a"]),
    )
    changes3 = constraint_changes(cs3)
    assert [field(c, "kind") for c in changes3] == ["drop_constraint", "add_constraint"]
    assert all(field(c, "constraint") == CK for c in changes3)
    all3 = list(field(cs3, "changes"))
    idx_drop = next(i for i, c in enumerate(all3) if c is changes3[0])
    idx_add = next(i for i, c in enumerate(all3) if c is changes3[1])
    assert idx_drop < idx_add

    # Empty catalog check list: exactly one add_constraint for the check
    cs4 = diff_engine.diff(
        manifest,
        catalog(mt, []),
        d_named,
        MODES,
        previous=project_manifest(mt, ["a", "b"]),
    )
    adds = [c for c in field(cs4, "changes") if field(c, "kind") == "add_constraint"]
    assert len(adds) == 1
    assert field(adds[0], "constraint") == CK
    assert not [c for c in field(cs4, "changes") if field(c, "kind") == "drop_constraint"]