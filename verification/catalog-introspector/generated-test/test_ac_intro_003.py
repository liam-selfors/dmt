# hotdocs-criterion: sha256:74b1ce650449dcc72a8ea99d7d77471b69f8a5b3e21a7f0326116cfd42dc8340
import importlib.util
import os
import sys
from pathlib import Path

import catalog_introspector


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
        p for p in Path(catalog_introspector.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _build_catalog(mt):
    column_id = mt.Column(
        name="order_id",
        type="bigint",
        nullable=False,
        meta={"physical_type": "BIGINT"},
    )
    column_amount = mt.Column(
        name="amount",
        type="decimal(10,2)",
        nullable=True,
        description="order amount",
        meta={"physical_type": "DECIMAL(10,2)"},
    )
    pk = mt.KeyConstraint(name="pk_orders", columns=["order_id"])
    node = mt.Node(
        unique_id="table.main.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="main",
        source_name=None,
        description="",
        columns=[column_id, column_amount],
        primary_key=pk,
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.main.orders": node},
    )


def test_ac_intro_003_write_catalog_writes_catalog_json(tmp_path):
    mt = _manifest_types()
    catalog = _build_catalog(mt)
    expected = mt.manifest_to_dict(catalog)

    target = tmp_path / "target"
    target.mkdir()

    catalog_introspector.write_catalog(catalog, str(target))

    out = target / "catalog.json"
    assert out.is_file(), "catalog.json was not written to the target directory"

    read_back = mt.read_manifest(str(out))
    assert mt.manifest_to_dict(read_back) == expected

    nodes = field(read_back, "nodes")
    assert list(nodes.keys()) == ["table.main.orders"]
    assert field(read_back, "project_name") is None