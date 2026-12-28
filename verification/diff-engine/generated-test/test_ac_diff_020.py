# hotdocs-criterion: sha256:e050e4f9cdfec67f9267722c867393201bef36290a4c7664d19a1e843df546b4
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


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = (_gen_dir() / slug).resolve()
    # Reuse a module already loaded from this dependency's directory.
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        try:
            rp = Path(os.path.realpath(f))
        except Exception:
            continue
        if rp.parent == base and rp.name == module_name + ".py":
            return mod
        if rp.parent == base / module_name and rp.name == "__init__.py":
            return mod
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return load_module(str(path), module_name)


_CACHE = {}


def _mods():
    if not _CACHE:
        _CACHE["mt"] = _dep("manifest-types")
        _CACHE["dc"] = _dep("dialect-core")
    return _CACHE["mt"], _CACHE["dc"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_dialect():
    mt, dc = _mods()

    class FakeDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = dataclasses.replace(
                dc.BaseDialect.capabilities,
                dialect="duckdb",
                constraint_names=False,
                drop_constraint=False,
            )

    return FakeDialect()


def _column():
    mt, _ = _mods()
    return mt.Column(name="id", type="integer")


def _entity(checks=None, unique_keys=None):
    mt, _ = _mods()
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[_column()],
        checks=checks or [],
        unique_keys=unique_keys or [],
        original_file_path="models/t.yml",
    )


def _table(checks=None, unique_keys=None):
    mt, _ = _mods()
    return mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[_column()],
        checks=checks or [],
        unique_keys=unique_keys or [],
        original_file_path=None,
    )


def _manifest(node, project_name):
    mt, _ = _mods()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def test_checks_native_matched_before_test_no_change():
    mt, _ = _mods()
    desired = _entity(checks=[
        mt.Check(name="ck_t", expression="id > 0"),
        mt.Check(name="ck_n", expression="(id > 0)"),
    ])
    catalog_table = _table(checks=[
        mt.Check(name="ck_sys_00001", expression="(id > 0)"),
    ])
    modes = {"entity.shop.t": {"ck_t": "test", "ck_n": "native"}}
    result = diff_engine.diff(
        _manifest(desired, "shop"), _manifest(catalog_table, None), _make_dialect(), modes
    )
    assert list(field(result, "changes")) == []


def test_unique_keys_native_matched_before_test_no_change():
    mt, _ = _mods()
    desired = _entity(unique_keys=[
        mt.KeyConstraint(name="uq_t", columns=["id"]),
        mt.KeyConstraint(name="uq_n", columns=["id"]),
    ])
    catalog_table = _table(unique_keys=[
        mt.KeyConstraint(name="uq_sys_00001", columns=["id"]),
    ])
    modes = {"entity.shop.t": {"uq_t": "test", "uq_n": "native"}}
    result = diff_engine.diff(
        _manifest(desired, "shop"), _manifest(catalog_table, None), _make_dialect(), modes
    )
    assert list(field(result, "changes")) == []