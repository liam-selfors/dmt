# hotdocs-criterion: sha256:3bfcef12127c0e4126907425974f7909d232010edfea05ab9c0e36780c653510
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import fastapi_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(fastapi_exporter.__file__).resolve().parents if p.name == "gen"
    )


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


def _api_dict():
    return {
        "title": "shop",
        "user": None,
        "max_body_bytes": 1048576,
        "missing": {},
        "shapes": [],
        "endpoints": [],
    }


def _manifest(manifest_types, adapter_type, api):
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": adapter_type,
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }
    if api is not None:
        d["api"] = api
    return manifest_types.manifest_from_dict(d)


def _dialect():
    dialect_core = _load_dependency("dialect-core")
    return dialect_core.BaseDialect()


def test_ac_fexp_002_no_api_section_raises_export_error():
    manifest_types = _load_dependency("manifest-types")
    manifest = _manifest(manifest_types, "duckdb", None)
    with pytest.raises(fastapi_exporter.ExportError) as exc:
        fastapi_exporter.export(manifest, _dialect())
    assert str(exc.value) == "the project has no api section"
    assert isinstance(exc.value, ValueError)


def test_ac_fexp_002_unsupported_adapter_type_raises_export_error():
    manifest_types = _load_dependency("manifest-types")
    manifest = _manifest(manifest_types, "snowflake", _api_dict())
    with pytest.raises(fastapi_exporter.ExportError) as exc:
        fastapi_exporter.export(manifest, _dialect())
    assert str(exc.value) == (
        "a FastAPI app can be exported for duckdb and postgres targets, not snowflake"
    )
    assert isinstance(exc.value, ValueError)