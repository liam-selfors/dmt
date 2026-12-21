# hotdocs-criterion: sha256:2c0343ae27b361bb51b0c5d4c0f1839dab5c1f94b5653d0c74c80459e01f723c
"""AC-DIFF-020: native/informational constraints are matched before test-mode
ones, whatever their declared order (R-DIFF-006), on a dialect without
constraint names or DROP CONSTRAINT."""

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
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            if (p / "gen").is_dir() and (p / "gen") not in seen:
                seen.append(p / "gen")
    except Exception:
        pass
    cwd = Path.cwd().resolve()
    for p in [cwd] + list(cwd.parents):
        if (p / "gen").is_dir() and (p / "gen") not in seen:
            seen.append(p / "gen")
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
        return existing
    path = _dep_path(slug)
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


def _mt():
    return _load_dep("manifest-types")


def _dc():
    return _load_dep("dialect-core")


def _dialect():
    d = _dc().BaseDialect()
    d.capabilities = dataclasses.replace(
        d.capabilities, constraint_names=False, drop_constraint=False
    )
    return d


def _entity(mt, checks=None, unique_keys=None):
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[mt.Column(name="id", type="integer", nullable=False, default=None)],
        primary_key=None,
        unique_keys=unique_keys or [],
        checks=checks or [],
        original_file_path="models/t.yml",
    )


def _table(mt, checks=None, unique_keys=None):
    return mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(
                name="id",
                type="integer",
                nullable=False,
                default=None,
                meta={"physical_type": "INTEGER"},
            )
        ],
        primary_key=None,
        unique_keys=unique_keys or [],
        checks=checks or [],
        original_file_path=None,
    )


def _manifest(mt, node, project_name):
    return mt.Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def _describe(changes):
    return [
        (field(c, "kind"), field(c, "constraint"), field(c, "detail"))
        for c in changes
    ]


def test_checks_native_matched_before_test_no_change():
    mt = _mt()
    desired = _manifest(
        mt,
        _entity(
            mt,
            checks=[
                mt.Check(name="ck_t", expression="id > 0", enforcement="test"),
                mt.Check(name="ck_n", expression="(id > 0)", enforcement="native"),
            ],
        ),
        "shop",
    )
    catalog = _manifest(
        mt,
        _table(
            mt,
            checks=[
                mt.Check(name="sys_c0012345", expression="(id > 0)", enforcement="auto")
            ],
        ),
        None,
    )
    modes = {"entity.shop.t": {"ck_t": "test", "ck_n": "native"}}
    result = diff_engine.diff(desired, catalog, _dialect(), modes)
    changes = list(field(result, "changes"))
    assert changes == [], _describe(changes)


def test_unique_keys_native_matched_before_test_no_change():
    mt = _mt()
    desired = _manifest(
        mt,
        _entity(
            mt,
            unique_keys=[
                mt.KeyConstraint(name="uq_t", columns=["id"], enforcement="test"),
                mt.KeyConstraint(name="uq_n", columns=["id"], enforcement="native"),
            ],
        ),
        "shop",
    )
    catalog = _manifest(
        mt,
        _table(
            mt,
            unique_keys=[
                mt.KeyConstraint(name="sys_c0067890", columns=["id"], enforcement="auto")
            ],
        ),
        None,
    )
    modes = {"entity.shop.t": {"uq_t": "test", "uq_n": "native"}}
    result = diff_engine.diff(desired, catalog, _dialect(), modes)
    changes = list(field(result, "changes"))
    assert changes == [], _describe(changes)