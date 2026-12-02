# hotdocs-criterion: sha256:73fb0cc91b8d56bb4a7e7643395365af97e6654277e7d99502904e94af0159c1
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
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


def _build(mt, physical, a_type):
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="a", type=a_type, nullable=True),
            mt.Column(name="b", type="string", nullable=True),
        ],
        physical=physical,
        original_file_path="models/t.yml",
    )


def _manifest(mt, nodes, project_name="shop"):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="snowflake",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_physical_options_change_produces_only_rebuild_table():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    class FakeSnowflakeDialect(dc.BaseDialect):
        pass

    dialect = FakeSnowflakeDialect()
    dialect.name = "snowflake"
    dialect.variant = None

    desired_node = _build(
        mt,
        {"snowflake": {"cluster_by": ["b"]}, "bigquery": {"x": 1}},
        "bigint",
    )
    previous_node = _build(mt, {"snowflake": {"cluster_by": ["a"]}}, "integer")

    catalog_node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(
                name="a",
                type="integer",
                nullable=True,
                meta={"physical_type": "INTEGER"},
            ),
            mt.Column(
                name="b",
                type="string",
                nullable=True,
                meta={"physical_type": "VARCHAR"},
            ),
        ],
        physical={},
        original_file_path=None,
    )

    manifest = _manifest(mt, {"entity.shop.t": desired_node})
    previous = _manifest(mt, {"entity.shop.t": previous_node})
    catalog = _manifest(mt, {"table.core.t": catalog_node}, project_name=None)

    modes = {"entity.shop.t": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)

    changes = field(result, "changes")
    for_t = [
        c
        for c in changes
        if field(c, "relation_key") == "core.t"
        or field(c, "unique_id") == "entity.shop.t"
    ]
    assert len(for_t) == 1, for_t
    change = for_t[0]
    assert field(change, "kind") == "rebuild_table"
    assert field(change, "classification") == "destructive"
    detail = field(change, "detail")
    assert field(detail, "reason") == "physical options changed"