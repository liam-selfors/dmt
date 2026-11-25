# hotdocs-criterion: sha256:b8b33af6375d80350dc8827e6f71c349a7b94c6a96c3467c1da96e855d65a45e
import dataclasses
import functools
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
    out = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            out.append(p)
            break
    out.append(Path.cwd() / "gen")
    out.append(here.parent.parent)
    for p in here.parents:
        out.append(p / "gen")
    return out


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
    raise RuntimeError("cannot locate dependency " + slug)


@functools.lru_cache(maxsize=None)
def _dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def mt():
    return _dep("manifest-types")


def dc():
    return _dep("dialect-core")


UID = "entity.shop.t"
CK = "ck_t_status_values"


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _entity(accepted):
    m = mt()
    return m.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[m.Column(name="status", type="string", nullable=True, accepted_values=list(accepted))],
        checks=[],
        original_file_path="models/t.yml",
    )


def _manifest(accepted):
    m = mt()
    return m.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: _entity(accepted)},
    )


def _catalog(checks):
    m = mt()
    node = m.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=[m.Column(name="status", type="string", nullable=True, meta={"physical_type": "VARCHAR"})],
        checks=[m.Check(name=n, expression=e, enforcement="auto") for n, e in checks],
        original_file_path=None,
    )
    return m.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def _dialect(constraint_names):
    d = dc().BaseDialect()
    d.capabilities = dataclasses.replace(d.capabilities, constraint_names=constraint_names)
    return d


def _modes():
    return {UID: {CK: "native"}}


def _check_changes(cs):
    out = []
    for c in field(cs, "changes"):
        kind = field(c, "kind")
        if kind in ("add_constraint", "drop_constraint"):
            name = field(c, "constraint")
            if name is None:
                detail = field(c, "detail") or {}
                name = detail.get("name") if isinstance(detail, dict) else None
            out.append((kind, name))
    return out


def test_real_accepted_value_rendering():
    rendered = _dialect(True).accepted_value_checks(_entity(["a", "b"]))
    exprs = [field(c, "expression") for c in rendered]
    names = [field(c, "name") for c in rendered]
    assert CK in names
    assert "status IN ('a', 'b')" in exprs


def test_named_match_no_changes():
    manifest = _manifest(["a", "b"])
    catalog = _catalog([(CK, "(status IN ('a', 'b'))")])
    cs = diff_engine.diff(manifest, catalog, _dialect(True), _modes(), previous=_manifest(["a", "b"]))
    assert _check_changes(cs) == []


def test_expression_match_no_changes():
    manifest = _manifest(["a", "b"])
    catalog = _catalog([("t_status_check", "(status IN ('a', 'b'))")])
    cs = diff_engine.diff(manifest, catalog, _dialect(False), _modes())
    assert _check_changes(cs) == []


def test_named_changed_expression_drop_then_add():
    manifest = _manifest(["a", "b"])
    catalog = _catalog([(CK, "(status IN ('a'))")])
    cs = diff_engine.diff(manifest, catalog, _dialect(True), _modes(), previous=_manifest(["a"]))
    assert _check_changes(cs) == [("drop_constraint", CK), ("add_constraint", CK)]


def test_empty_catalog_checks_one_add():
    manifest = _manifest(["a", "b"])
    catalog = _catalog([])
    cs = diff_engine.diff(manifest, catalog, _dialect(True), _modes(), previous=_manifest(["a", "b"]))
    changes = _check_changes(cs)
    adds = [c for c in changes if c[0] == "add_constraint"]
    assert len(adds) == 1
    assert adds[0][1] == CK