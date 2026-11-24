# hotdocs-criterion: sha256:e73991001e281ef4ba613fc83e10987a45e44cbe92d7aae4af75d4d08a7c8834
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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _build_manifest(mt):
    def entity(name, fks):
        return mt.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            database=None,
            schema="core",
            source_name=None,
            description="",
            columns=[
                mt.Column(name="id", type="bigint"),
                mt.Column(name="x_id", type="bigint"),
            ],
            primary_key=None,
            unique_keys=[],
            foreign_keys=fks,
            checks=[],
            indexes=[],
            physical={},
            grants=[],
            original_file_path="models/" + name + ".yml",
        )

    def fk(owner):
        return mt.ForeignKey(
            name="fk_" + owner + "_x",
            columns=["x_id"],
            ref_unique_id="entity.shop.x",
            referenced_columns=["x_id"],
            on_delete="no_action",
            on_update="no_action",
            cardinality="many_to_one",
            optional=False,
            enforcement="test",
        )

    node_b = entity("b", [fk("b")])
    node_a = entity("a", [fk("a")])
    node_x = mt.Node(
        unique_id="entity.shop.x",
        resource_type="entity",
        package="shop",
        name="x",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[mt.Column(name="x_id", type="bigint")],
        primary_key=None,
        original_file_path="models/x.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.b": node_b,
            "entity.shop.a": node_a,
            "entity.shop.x": node_x,
        },
    )
    return manifest, node_a, node_b


def test_ac_itest_002_names_and_sql_ordered_by_unique_id():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    manifest, node_a, node_b = _build_manifest(mt)
    modes = {
        "entity.shop.b": {"fk_b_x": "test"},
        "entity.shop.a": {"fk_a_x": "test"},
        "entity.shop.x": {},
    }

    dialect = dc.BaseDialect()
    tests = integrity_tests.build_tests(manifest, modes, dialect)

    names = [field(t, "name") for t in tests]
    assert names == ["foreign_key__a__fk_a_x", "foreign_key__b__fk_b_x"]

    expected_dialect = dc.BaseDialect().bind(manifest)
    expected_a = expected_dialect.integrity_query(
        node_a, "foreign_key", node_a.foreign_keys[0]
    )
    expected_b = expected_dialect.integrity_query(
        node_b, "foreign_key", node_b.foreign_keys[0]
    )

    assert field(tests[0], "sql") == expected_a
    assert field(tests[1], "sql") == expected_b

    assert field(tests[0], "unique_id") == "entity.shop.a"
    assert field(tests[1], "unique_id") == "entity.shop.b"
    assert field(tests[0], "kind") == "foreign_key"
    assert field(tests[1], "kind") == "foreign_key"
    assert field(tests[0], "constraint") == "fk_a_x"
    assert field(tests[1], "constraint") == "fk_b_x"