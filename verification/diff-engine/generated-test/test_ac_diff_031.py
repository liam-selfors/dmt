# hotdocs-criterion: sha256:c9ab5afd85fe69ec7ce3fcd2ac09805b69b84c91d93dc7d74127fc701e395cf2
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
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _columns(mt):
    return [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="label", type="string", nullable=True),
    ]


def test_ac_diff_031_postgres_index_options_rebuild():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    dialect = dc.BaseDialect()
    assert dialect.capabilities.indexes is True

    catalog_node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=_columns(mt),
        indexes=[
            mt.Index(name="ix_a", columns=["label"], unique=False,
                     postgres={"method": "gin", "opclass": ["gin_trgm_ops"]}),
            mt.Index(name="ix_b", columns=["id"], unique=False, postgres=None),
            mt.Index(name="ix_c", columns=["label"], unique=False,
                     postgres={"method": "btree", "opclass": [None]}),
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": catalog_node},
    )

    desired_node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=_columns(mt),
        indexes=[
            mt.Index(name="ix_a", columns=["label"], unique=False,
                     postgres={"method": "GIN", "opclass": ["gin_trgm_ops"]}),
            mt.Index(name="ix_b", columns=["id"], unique=False,
                     postgres={"method": "btree", "opclass": [None]}),
            mt.Index(name="ix_c", columns=["label"], unique=False,
                     postgres={"method": "gist", "opclass": ["gist_trgm_ops"]}),
        ],
        original_file_path="models/t.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": desired_node},
    )

    modes = {"entity.shop.t": {}}
    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = field(result, "changes")
    index_changes = [c for c in changes
                     if field(c, "kind") in ("add_index", "drop_index")]

    kinds = sorted(field(c, "kind") for c in index_changes)
    assert kinds == ["add_index", "drop_index"], [
        (field(c, "kind"), field(c, "detail"), field(c, "message")) for c in index_changes
    ]

    drop = next(c for c in index_changes if field(c, "kind") == "drop_index")
    add = next(c for c in index_changes if field(c, "kind") == "add_index")

    drop_detail = field(drop, "detail")
    assert drop_detail["name"] == "ix_c"

    add_constraint = field(add, "constraint")
    add_message = field(add, "message") or ""
    assert add_constraint == "ix_c" or "ix_c" in add_message
    for other in ("ix_a", "ix_b"):
        assert other not in add_message
        assert add_constraint != other

    add_detail = field(add, "detail")
    assert add_detail.get("rebuild") == "index"