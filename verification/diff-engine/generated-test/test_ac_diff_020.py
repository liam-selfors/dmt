# hotdocs-criterion: sha256:c06b45b2588075b6011802e8ad15573905559da2d8b5f93fe5a541840f09b2b8
"""AC-DIFF-020: native/informational constraints are matched before test-mode ones.

Given a dialect whose capabilities have constraint_names false and
drop_constraint false, desired checks ck_t "id > 0" (test) and ck_n
"(id > 0)" (native) in that order, and a catalog holding one check
"(id > 0)", diff reports no change. The same holds for unique keys
uq_t [id] (test) and uq_n [id] (native) against one catalog unique key [id].
"""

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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    roots = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            roots.append(p)
    for start in (Path(__file__).resolve(), Path(os.getcwd()).resolve()):
        for p in [start] + list(start.parents):
            g = p / "gen"
            if g.is_dir() and g not in roots:
                roots.append(g)
    out = []
    for g in roots:
        base = g / slug
        out.append(base / (module_name + ".py"))
        out.append(base / module_name / "__init__.py")
    return out


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for path in _candidate_paths(slug):
        if path.is_file():
            return load_module(str(path), module_name)
    raise AssertionError("cannot locate dependency " + repr(slug))


def _deps():
    return _load_dependency("manifest-types"), _load_dependency("dialect-core")


def _make_dialect(dc):
    dialect = dc.BaseDialect()
    caps = dataclasses.replace(
        copy.deepcopy(dialect.capabilities),
        constraint_names=False,
        drop_constraint=False,
    )
    dialect.capabilities = caps
    assert dialect.capabilities.constraint_names is False
    assert dialect.capabilities.drop_constraint is False
    return dialect


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "ac-diff-020",
    }


def _desired(mt, checks=None, unique_keys=None):
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="integer", nullable=False)],
        checks=list(checks or []),
        unique_keys=list(unique_keys or []),
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
    )


def _catalog(mt, checks=None, unique_keys=None):
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(
                name="id",
                type="integer",
                nullable=False,
                meta={"physical_type": "INTEGER"},
            )
        ],
        checks=list(checks or []),
        unique_keys=list(unique_keys or []),
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def _changes(change_set):
    return list(field(change_set, "changes"))


def _describe(changes):
    out = []
    for c in changes:
        out.append(
            (
                field(c, "kind"),
                field(c, "constraint"),
                field(c, "detail"),
                field(c, "message"),
            )
        )
    return out


def test_checks_native_matched_before_test_no_change():
    mt, dc = _deps()
    dialect = _make_dialect(dc)
    manifest = _desired(
        mt,
        checks=[
            mt.Check(name="ck_t", expression="id > 0", enforcement="test"),
            mt.Check(name="ck_n", expression="(id > 0)", enforcement="native"),
        ],
    )
    catalog = _catalog(
        mt,
        checks=[mt.Check(name="t_check_1", expression="(id > 0)", enforcement="auto")],
    )
    modes = {"entity.shop.t": {"ck_t": "test", "ck_n": "native"}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = _changes(result)
    assert changes == [], _describe(changes)


def test_unique_keys_native_matched_before_test_no_change():
    mt, dc = _deps()
    dialect = _make_dialect(dc)
    manifest = _desired(
        mt,
        unique_keys=[
            mt.KeyConstraint(name="uq_t", columns=["id"], enforcement="test"),
            mt.KeyConstraint(name="uq_n", columns=["id"], enforcement="native"),
        ],
    )
    catalog = _catalog(
        mt,
        unique_keys=[
            mt.KeyConstraint(name="t_id_key", columns=["id"], enforcement="auto")
        ],
    )
    modes = {"entity.shop.t": {"uq_t": "test", "uq_n": "native"}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = _changes(result)
    assert changes == [], _describe(changes)