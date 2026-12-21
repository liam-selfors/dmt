# hotdocs-criterion: sha256:5879392c4fdff4b7f574a91573a79f87a700b61eb0d60a16622edf9a787b692f
import importlib.util
import os
import sys
from pathlib import Path

import integrity_tests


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
        p for p in Path(integrity_tests.__file__).resolve().parents if p.name == "gen"
    )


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


def _entity(mt, name):
    uid = "entity.shop." + name
    fk = mt.ForeignKey(
        name="fk_" + name + "_x",
        columns=["x"],
        ref_unique_id="entity.shop.p",
        referenced_columns=["id"],
        enforcement="test",
    )
    return mt.Node(
        unique_id=uid,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[mt.Column(name="x", type="bigint", nullable=True)],
        primary_key=None,
        foreign_keys=[fk],
        original_file_path="models/" + name + ".yml",
    )


def test_ac_itest_002_names_order_and_sql():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    parent = mt.Node(
        unique_id="entity.shop.p",
        resource_type="entity",
        package="shop",
        name="p",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[mt.Column(name="id", type="bigint", nullable=True)],
        primary_key=None,
        original_file_path="models/p.yml",
    )
    node_b = _entity(mt, "b")
    node_a = _entity(mt, "a")

    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.b": node_b,
            "entity.shop.a": node_a,
            "entity.shop.p": parent,
        },
    )
    modes = {
        "entity.shop.b": {"fk_b_x": "test"},
        "entity.shop.a": {"fk_a_x": "test"},
        "entity.shop.p": {},
    }

    dialect = dc.BaseDialect()
    tests = integrity_tests.build_tests(manifest, modes, dialect)

    names = [field(t, "name") for t in tests]
    assert names == ["foreign_key__a__fk_a_x", "foreign_key__b__fk_b_x"]

    reference = dc.BaseDialect().bind(manifest)
    expected = {
        "foreign_key__a__fk_a_x": reference.integrity_query(
            node_a, "foreign_key", node_a.foreign_keys[0]
        ),
        "foreign_key__b__fk_b_x": reference.integrity_query(
            node_b, "foreign_key", node_b.foreign_keys[0]
        ),
    }
    for t in tests:
        assert field(t, "sql") == expected[field(t, "name")]
        assert field(t, "kind") == "foreign_key"