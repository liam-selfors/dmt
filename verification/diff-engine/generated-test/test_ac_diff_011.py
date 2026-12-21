# hotdocs-criterion: sha256:e5459cb6d14023cb9fae919641e16b1a986f5d721f4b39e23bdb6055225b47b5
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


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), module_name)


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def test_ac_diff_011_physical_options_change_rebuilds_only():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    class SnowflakeFakeDialect(dc.BaseDialect):
        pass

    dialect = SnowflakeFakeDialect()
    # Isolated capabilities so shared defaults are never changed.
    dialect.capabilities = copy.deepcopy(dialect.capabilities)
    dialect.name = "snowflake"
    dialect.variant = None

    uid = "entity.shop.t"

    def entity(physical, b_type):
        return mt.Node(
            unique_id=uid,
            resource_type="entity",
            package="shop",
            name="t",
            database=None,
            schema="core",
            columns=[
                mt.Column(name="a", type="integer"),
                mt.Column(name="b", type=b_type),
            ],
            physical=physical,
            original_file_path="models/t.yml",
        )

    def project(node):
        return mt.Manifest(
            metadata=_metadata(),
            project_name="shop",
            target_name="dev",
            adapter_type="snowflake",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={uid: node},
        )

    previous = project(entity({"snowflake": {"cluster_by": ["a"]}}, "integer"))
    desired = project(
        entity({"snowflake": {"cluster_by": ["b"]}, "bigquery": {"x": 1}}, "string(20)")
    )

    catalog_node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="a", type="integer", meta={"physical_type": "INTEGER"}),
            mt.Column(name="b", type="integer", meta={"physical_type": "INTEGER"}),
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="snowflake",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": catalog_node},
    )

    result = diff_engine.diff(desired, catalog, dialect, {uid: {}}, previous=previous)
    changes = field(result, "changes")

    for_t = [
        c for c in changes
        if field(c, "relation_key") == "core.t" or field(c, "unique_id") == uid
    ]
    assert len(for_t) == 1, [(field(c, "kind"), field(c, "message")) for c in for_t]
    change = for_t[0]
    assert field(change, "kind") == "rebuild_table"
    assert field(change, "classification") == "destructive"
    detail = field(change, "detail")
    assert detail["reason"] == "physical options changed"