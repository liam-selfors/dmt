# hotdocs-criterion: sha256:c435b3c2da5004d42ab38fa4ef20e2ebc56f6ef9eea44349e549737be1f27ad7
import importlib.util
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
    return next(p for p in Path(integrity_tests.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _build_manifest(mt):
    def entity(name, columns, fks):
        return mt.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            database=None,
            schema="core",
            source_name=None,
            description="",
            subject_area=None,
            tags=[],
            owner=None,
            meta={},
            columns=columns,
            primary_key=None,
            unique_keys=[],
            foreign_keys=fks,
            checks=[],
            indexes=[],
            physical={},
            grants=[],
            renamed_from=None,
            original_file_path="models/" + name + ".yml",
        )

    def col(name):
        return mt.Column(name=name, type="bigint", nullable=True)

    def fk(name):
        return mt.ForeignKey(
            name=name,
            columns=["x_id"],
            ref_unique_id="entity.shop.x",
            referenced_columns=["x_id"],
            on_delete="no_action",
            on_update="no_action",
            cardinality="many_to_one",
            optional=False,
            enforcement="test",
        )

    x = entity("x", [col("x_id")], [])
    b = entity("b", [col("id"), col("x_id")], [fk("fk_b_x")])
    a = entity("a", [col("id"), col("x_id")], [fk("fk_a_x")])

    nodes = {}
    # Deliberately insert b before a so ordering must come from unique id.
    nodes["entity.shop.b"] = b
    nodes["entity.shop.x"] = x
    nodes["entity.shop.a"] = a

    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )
    return manifest, a, b


def test_ac_itest_002_fk_test_names_order_and_sql():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    manifest, a, b = _build_manifest(mt)
    modes = {
        "entity.shop.b": {"fk_b_x": "test"},
        "entity.shop.a": {"fk_a_x": "test"},
        "entity.shop.x": {},
    }

    tests = integrity_tests.build_tests(manifest, modes, dc.BaseDialect())

    names = [field(t, "name") for t in tests]
    assert names == ["foreign_key__a__fk_a_x", "foreign_key__b__fk_b_x"]

    expected_dialect = dc.BaseDialect().bind(manifest)
    expected = {
        "foreign_key__a__fk_a_x": expected_dialect.integrity_query(a, "foreign_key", a.foreign_keys[0]),
        "foreign_key__b__fk_b_x": expected_dialect.integrity_query(b, "foreign_key", b.foreign_keys[0]),
    }
    for t in tests:
        assert field(t, "sql") == expected[field(t, "name")]