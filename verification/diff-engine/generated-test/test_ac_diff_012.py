# hotdocs-criterion: sha256:22348b864effa263caa07460fe4fa76b3abb18dc7bc98fba4955938d537b76ef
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
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _build():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    def col(name, nullable=True, catalog=False):
        meta = {"physical_type": "BIGINT"} if catalog else {}
        return mt.Column(name=name, type="bigint", nullable=nullable, meta=meta)

    entity_a = mt.Node(
        unique_id="entity.shop.a", resource_type="entity", package="shop",
        name="a", schema="core",
        columns=[col("id", nullable=False), col("z")],
        checks=[mt.Check(name="ck_a_id", expression="id >= 0", enforcement="auto")],
        original_file_path="models/a.yml",
    )
    entity_b = mt.Node(
        unique_id="entity.shop.b", resource_type="entity", package="shop",
        name="b", schema="core",
        columns=[col("id", nullable=False)],
        original_file_path="models/b.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(), project_name="shop", target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.a": entity_a, "entity.shop.b": entity_b},
    )

    table_a = mt.Node(
        unique_id="table.core.a", resource_type="table", package=None,
        name="a", schema="core",
        columns=[col("id", nullable=False, catalog=True), col("a", catalog=True)],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(), project_name=None, target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.a": table_a},
    )

    dialect = dc.BaseDialect()
    modes = {}
    for uid, node in manifest.nodes.items():
        resolved = dc.resolve_enforcement(node, dialect.capabilities)
        modes[uid] = dict(field(resolved, "modes"))
    return manifest, catalog, dialect, modes


def test_ac_diff_012_changes_sorted_and_messages_name_relation():
    manifest, catalog, dialect, modes = _build()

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

    for c in changes:
        rk = field(c, "relation_key")
        msg = field(c, "message")
        assert isinstance(msg, str)
        assert rk in msg, (rk, msg)