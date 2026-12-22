# hotdocs-criterion: sha256:5a4e2df42b5bbbb84bf2d38ecdba4027ff283156eb40fbbbfe6280a56422b920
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


def find_gen():
    candidates = []
    for start in (Path(diff_engine.__file__).resolve(), Path(__file__).resolve(), Path(os.getcwd()).resolve() / "x"):
        for p in start.parents:
            if p.name == "gen":
                candidates.append(p)
            candidates.append(p / "gen")
    for c in candidates:
        if (c / "manifest-types").is_dir() and (c / "dialect-core").is_dir():
            return c
    raise AssertionError("could not locate the gen directory holding manifest-types and dialect-core")


def dep_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    return module_name, (flat if flat.is_file() else base / module_name / "__init__.py")


def load_dependency(gen, slug):
    module_name, path = dep_path(gen, slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def make_dialect(dc):
    class FakeSnowflakeDialect(dc.BaseDialect):
        name = "snowflake"
        variant = None

    d = FakeSnowflakeDialect()
    try:
        d.name = "snowflake"
    except AttributeError:
        pass
    try:
        d.variant = None
    except AttributeError:
        pass
    return d


def entity_node(mt, b_type, physical):
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="a", type="integer", nullable=True),
            mt.Column(name="b", type=b_type, nullable=True),
        ],
        physical=physical,
        original_file_path="models/t.yml",
    )


def catalog_node(mt):
    return mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="a", type="integer", nullable=True,
                      meta={"physical_type": "INTEGER"}),
            mt.Column(name="b", type="integer", nullable=True,
                      meta={"physical_type": "INTEGER"}),
        ],
        physical={},
        original_file_path=None,
    )


def make_manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="snowflake",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def test_physical_options_change_rebuilds_table_only():
    gen = find_gen()
    mt = load_dependency(gen, "manifest-types")
    dc = load_dependency(gen, "dialect-core")

    previous = make_manifest(
        mt, "shop",
        [entity_node(mt, "integer", {"snowflake": {"cluster_by": ["a"]}})],
    )
    desired = make_manifest(
        mt, "shop",
        [entity_node(mt, "bigint", {"snowflake": {"cluster_by": ["b"]}, "bigquery": {"x": 1}})],
    )
    catalog = make_manifest(mt, None, [catalog_node(mt)])

    result = diff_engine.diff(
        desired,
        catalog,
        make_dialect(dc),
        {"entity.shop.t": {}},
        previous=previous,
        repo_root=str(gen.parent),
    )

    changes = [
        c for c in field(result, "changes")
        if field(c, "unique_id") == "entity.shop.t"
        or field(c, "relation_key") == "core.t"
    ]
    assert len(changes) == 1, [
        (field(c, "kind"), field(c, "unique_id")) for c in changes
    ]
    change = changes[0]
    assert field(change, "kind") == "rebuild_table"
    assert field(change, "unique_id") == "entity.shop.t"
    assert field(change, "classification") == "destructive"
    detail = field(change, "detail")
    assert field(detail, "reason") == "physical options changed"