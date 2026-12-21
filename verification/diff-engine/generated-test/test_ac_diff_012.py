# hotdocs-criterion: sha256:406f6457ea739fa1e87da83e88c7b17fcde0ce33b078c81958da7ed996d206d0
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


def _load_dep(slug):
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


def _build():
    mt = _load_dep("manifest-types")

    def col(name, type_text, physical=None):
        meta = {"physical_type": physical} if physical else {}
        return mt.Column(name=name, type=type_text, nullable=True, meta=meta)

    a_entity = mt.Node(
        unique_id="entity.shop.a",
        resource_type="entity",
        package="shop",
        name="a",
        schema="core",
        columns=[col("id", "bigint"), col("z", "integer")],
        checks=[mt.Check(name="ck_a_z", expression="z >= 0", enforcement="auto")],
        original_file_path="models/a.yml",
    )
    b_entity = mt.Node(
        unique_id="entity.shop.b",
        resource_type="entity",
        package="shop",
        name="b",
        schema="core",
        columns=[col("id", "bigint")],
        original_file_path="models/b.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.a": a_entity, "entity.shop.b": b_entity},
    )

    a_table = mt.Node(
        unique_id="table.core.a",
        resource_type="table",
        package=None,
        name="a",
        schema="core",
        columns=[col("id", "bigint", "BIGINT"), col("a", "integer", "INTEGER")],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.a": a_table},
    )
    modes = {"entity.shop.a": {"ck_a_z": "native"}, "entity.shop.b": {}}
    return manifest, catalog, modes


def test_ac_diff_012_changes_sorted_and_messages_name_relation():
    dc = _load_dep("dialect-core")
    dialect = dc.BaseDialect()
    manifest, catalog, modes = _build()

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    observed = [(field(c, "relation_key"), field(c, "kind")) for c in changes]
    assert observed == [
        ("core.a", "add_column"),
        ("core.a", "drop_column"),
        ("core.a", "add_constraint"),
        ("core.b", "create_table"),
    ], observed

    assert field(changes[0], "column") == "z"
    assert field(changes[1], "column") == "a"
    assert field(changes[2], "constraint") == "ck_a_z"

    for c in changes:
        message = field(c, "message")
        assert isinstance(message, str)
        assert field(c, "relation_key") in message, message

    assert "z" in field(changes[0], "message")
    assert "ck_a_z" in field(changes[2], "message")