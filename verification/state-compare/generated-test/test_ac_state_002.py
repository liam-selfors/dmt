# hotdocs-criterion: sha256:b1f3d70c6cd8a13a08289599659b2103b06ace53119486ad73389ab83919276b
import dataclasses
import importlib.util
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


def _load_manifest_types():
    gen = next(p for p in Path(state_compare.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _plain(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _build_manifest(mt):
    column = mt.Column(name="customer_id", type="bigint", nullable=False)
    pk = mt.KeyConstraint(name="pk_customer", columns=["customer_id"], enforcement="auto")
    node = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[column],
        primary_key=pk,
        original_file_path="models/customer.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": node},
    )


def test_ac_state_002_load_state_reads_manifest_and_raises_on_missing(tmp_path):
    mt = _load_manifest_types()
    manifest = _build_manifest(mt)

    prod = tmp_path / "prod"
    prod.mkdir()
    empty = tmp_path / "empty"
    empty.mkdir()
    mt.write_manifest(manifest, str(prod / "manifest.json"))

    loaded = state_compare.load_state(str(prod))

    if type(loaded) is type(manifest):
        assert loaded == manifest
    else:
        assert _plain(loaded) == _plain(manifest)
    assert field(loaded, "project_name") == "shop"
    assert list(field(loaded, "nodes").keys()) == ["entity.shop.customer"]

    with pytest.raises(Exception) as excinfo:
        state_compare.load_state(str(empty))
    err = excinfo.value
    assert isinstance(err, ValueError)
    assert "ManifestFormatError" in [c.__name__ for c in type(err).__mro__]