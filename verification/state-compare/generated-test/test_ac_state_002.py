# hotdocs-criterion: sha256:8546fd4859f0c9fb96547dad435e4673779b390e7bf6550bdb1716dbd131a245
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import state_compare


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types_path():
    gen = next(
        p for p in Path(state_compare.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    if flat.is_file():
        return flat
    return base / "manifest_types" / "__init__.py"


def _manifest_types():
    path = _manifest_types_path().resolve()
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "manifest_types")


def _build_manifest(mt):
    column_id = mt.Column(name="order_id", type="bigint", nullable=False)
    column_amount = mt.Column(name="amount", type="decimal(18,2)")
    pk = mt.KeyConstraint(name="pk_orders", columns=["order_id"], enforcement="auto")
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[column_id, column_amount],
        primary_key=pk,
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="prod",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": node},
    )


def test_ac_state_002_load_state_reads_manifest_and_raises_on_missing(tmp_path):
    mt = _manifest_types()

    prod = tmp_path / "prod"
    prod.mkdir()
    empty = tmp_path / "empty"
    empty.mkdir()

    written = _build_manifest(mt)
    mt.write_manifest(written, str(prod / "manifest.json"))

    loaded = state_compare.load_state(str(prod))

    assert loaded == written
    assert mt.manifest_to_dict(loaded) == mt.manifest_to_dict(written)
    assert field(loaded, "project_name") == "shop"
    assert "entity.shop.orders" in field(loaded, "nodes")

    with pytest.raises(mt.ManifestFormatError):
        state_compare.load_state(str(empty))