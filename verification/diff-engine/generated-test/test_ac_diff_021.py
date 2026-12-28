# hotdocs-criterion: sha256:9edf515b337c519f280a879cd8fed39d7b8b6831007bbb8f592d34bc611f5c1c
"""AC-DIFF-021: a renamed entity whose physical options changed gets
exactly one rename_table followed by one rebuild_table (R-DIFF-011)."""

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


def _gen_dirs():
    dirs = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen" and p.is_dir():
            dirs.append(p)
    for p in here.parents:
        cand = p / "gen"
        if cand.is_dir() and cand not in dirs:
            dirs.append(cand)
    cwd_gen = Path(os.getcwd()).resolve() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in dirs:
        dirs.append(cwd_gen)
    return dirs


def _dependency(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        for dirname in (slug, "comp-" + slug):
            base = gen / dirname
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            if flat.is_file():
                path = flat
            elif pkg.is_file():
                path = pkg
            else:
                continue
            existing = sys.modules.get(module_name)
            if existing is not None and getattr(existing, "__file__", None):
                if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                    return existing
            return load_module(str(path), module_name)
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    raise AssertionError("dependency " + slug + " not found")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fake_dialect(dialect_core):
    caps = dataclasses.replace(
        dialect_core.BaseDialect.capabilities, dialect="duckdb"
    )

    class FakeDialect(dialect_core.BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = caps

    return FakeDialect()


def _manifest(manifest_types, nodes, project_name):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _entity(manifest_types, name, physical, renamed_from):
    return manifest_types.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name=name,
        schema="core",
        columns=[manifest_types.Column(name="id", type="integer")],
        physical=physical,
        renamed_from=renamed_from,
        original_file_path="models/orders.yml",
    )


def test_ac_diff_021_renamed_entity_physical_options_changed():
    manifest_types = _dependency("manifest-types")
    dialect_core = _dependency("dialect-core")

    desired = _entity(
        manifest_types, "orders", {"duckdb": {"sorted_by": "id"}}, "was_orders"
    )
    manifest = _manifest(manifest_types, {"entity.shop.orders": desired}, "shop")

    prev_node = _entity(
        manifest_types, "was_orders", {"duckdb": {"sorted_by": "other"}}, None
    )
    previous = _manifest(manifest_types, {"entity.shop.orders": prev_node}, "shop")

    table = manifest_types.Node(
        unique_id="table.core.was_orders",
        resource_type="table",
        name="was_orders",
        schema="core",
        columns=[manifest_types.Column(name="id", type="integer")],
        original_file_path=None,
    )
    catalog = _manifest(manifest_types, {"table.core.was_orders": table}, None)

    modes = {"entity.shop.orders": {}}

    result = diff_engine.diff(
        manifest, catalog, _fake_dialect(dialect_core), modes, previous=previous
    )

    changes = list(field(result, "changes"))
    summary = [
        (field(c, "kind"), field(c, "unique_id"), field(c, "relation_key"),
         dict(field(c, "detail")))
        for c in changes
    ]
    assert summary == [
        ("rename_table", "entity.shop.orders", "core.orders",
         {"from": "was_orders", "to": "orders"}),
        ("rebuild_table", "entity.shop.orders", "core.orders",
         {"reason": "physical options changed"}),
    ]

    assert list(field(result, "unmanaged")) == []