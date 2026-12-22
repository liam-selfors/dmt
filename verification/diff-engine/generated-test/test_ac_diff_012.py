# hotdocs-criterion: sha256:13d26ada165a7cdf7fbe44f5a8a1d42f5f6dd943155124663cd2d7ead51f22c3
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


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _manifest_types():
    return _load_dependency("manifest-types")


def _dialect_core():
    return _load_dependency("dialect-core")


def _build_inputs():
    mt = _manifest_types()

    entity_a = mt.Node(
        unique_id="entity.shop.a",
        resource_type="entity",
        package="shop",
        name="a",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=True),
            mt.Column(name="z", type="bigint", nullable=True),
        ],
        checks=[mt.Check(name="ck_a_pos", expression="id >= 0", enforcement="auto")],
        original_file_path="models/a.yml",
    )
    entity_b = mt.Node(
        unique_id="entity.shop.b",
        resource_type="entity",
        package="shop",
        name="b",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=True)],
        original_file_path="models/b.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.a": entity_a, "entity.shop.b": entity_b},
    )

    table_a = mt.Node(
        unique_id="table.core.a",
        resource_type="table",
        package=None,
        name="a",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=True,
                      meta={"physical_type": "BIGINT"}),
            mt.Column(name="a", type="bigint", nullable=True,
                      meta={"physical_type": "BIGINT"}),
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.a": table_a},
    )

    modes = {
        "entity.shop.a": {"ck_a_pos": "native"},
        "entity.shop.b": {},
    }
    return manifest, catalog, modes


def test_ac_diff_012_changes_sorted_and_messages_name_relation():
    manifest, catalog, modes = _build_inputs()
    dialect = _dialect_core().BaseDialect()

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    observed = [(field(c, "relation_key"), field(c, "kind")) for c in changes]
    assert observed == [
        ("core.a", "add_column"),
        ("core.a", "drop_column"),
        ("core.a", "add_constraint"),
        ("core.b", "create_table"),
    ], observed

    add_col, drop_col, add_con, create = changes
    assert field(add_col, "column") == "z"
    assert field(drop_col, "column") == "a"
    assert field(add_con, "constraint") == "ck_a_pos"

    for change in changes:
        message = field(change, "message")
        assert isinstance(message, str)
        assert field(change, "relation_key") in message, message

    assert "z" in field(add_col, "message")
    assert "ck_a_pos" in field(add_con, "message")