import state_compare

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = Path(state_compare.__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            return parent.parent
    raise RuntimeError("could not locate tool root above state_compare")


def _load_manifest_types():
    base = _tool_root() / "gen" / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    path = flat if flat.exists() else pkg
    module_name = "manifest_types"
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _plain(value):
    """Normalize dataclass instances / dicts / lists to plain Python data."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _build_manifest(mt):
    column = mt.Column(
        name="order_id",
        type="bigint",
        nullable=False,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    pk = mt.KeyConstraint(name="pk_orders", columns=["order_id"], enforcement="auto")
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="Orders",
        subject_area=None,
        tags=["core"],
        owner=None,
        meta={},
        columns=[column],
        primary_key=pk,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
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


def test_load_state_returns_written_manifest_and_raises_on_empty_dir(tmp_path):
    mt = _load_manifest_types()

    prod = tmp_path / "prod"
    prod.mkdir()
    empty = tmp_path / "empty"
    empty.mkdir()

    manifest = _build_manifest(mt)
    mt.write_manifest(manifest, str(prod / "manifest.json"))
    assert (prod / "manifest.json").is_file()

    loaded = state_compare.load_state(str(prod))

    # Compare structurally: the component may load manifest-types under a
    # different module key, so class identity can differ.
    assert _plain(loaded) == _plain(manifest)
    assert field(loaded, "project_name") == "shop"
    assert list(_plain(field(loaded, "nodes")).keys()) == ["entity.shop.orders"]

    with pytest.raises(ValueError) as excinfo:
        state_compare.load_state(str(empty))
    exc_type_names = [cls.__name__ for cls in type(excinfo.value).__mro__]
    assert "ManifestFormatError" in exc_type_names
    assert os.listdir(str(empty)) == []