# hotdocs-criterion: sha256:e730b07eb31d6aedb7049fc6273856d13ae75b46f0234a2b08535adc3a0820d8
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import model_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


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


def _project(tmp_path):
    pc = _dep("project-config")
    return pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
        profile="shop",
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={"schema": "main", "enforcement": "auto",
                  "strict_constraints": False, "audit_schema": "main"},
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _target():
    pc = _dep("project-config")
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _doc(tmp_path, fk):
    mfl = _dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    path = models / "shop.yml"
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(path),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "entities": [
            {
                "name": "customer",
                "columns": [
                    {"name": "id", "type": "bigint"},
                    {"name": "email", "type": "string"},
                    {"name": "name", "type": "string"},
                ],
                "primary_key": ["id"],
                "unique_keys": [{"columns": ["email"]}],
            },
            {
                "name": "orders",
                "columns": [
                    {"name": "id", "type": "bigint"},
                    {"name": "customer_id", "type": "bigint"},
                    {"name": "customer_email", "type": "string"},
                    {"name": "customer_name", "type": "string"},
                    {"name": "a", "type": "bigint"},
                    {"name": "b", "type": "bigint"},
                ],
                "primary_key": ["id"],
                "foreign_keys": [fk],
            },
        ],
    }
    return mfl.RawDocument(ref=ref, data=data, positions={"": 1})


def _compile(tmp_path, fk):
    return model_compiler.compile_documents(
        [_doc(tmp_path, fk)], _project(tmp_path), _target()
    )


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")
            if field(d, "severity") == "error"]


def test_unset_referenced_columns_defaults_to_primary_key(tmp_path):
    result = _compile(tmp_path, {"columns": ["customer_id"],
                                 "references": "ref('customer')"})
    assert result.ok, [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert list(field(fks[0], "referenced_columns")) == ["id"]
    assert field(fks[0], "ref_unique_id") == "entity.shop.customer"


def test_referenced_columns_matching_unique_key_is_accepted(tmp_path):
    result = _compile(tmp_path, {"columns": ["customer_email"],
                                 "references": "ref('customer')",
                                 "referenced_columns": ["email"]})
    assert result.ok, [str(d) for d in field(result, "diagnostics")]
    assert "E208" not in _codes(result)
    assert "E209" not in _codes(result)
    manifest = field(result, "manifest")
    orders = field(manifest, "nodes")["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert [c.lower() for c in field(fks[0], "referenced_columns")] == ["email"]


def test_referenced_columns_not_a_key_gives_e208(tmp_path):
    result = _compile(tmp_path, {"columns": ["customer_name"],
                                 "references": "ref('customer')",
                                 "referenced_columns": ["name"]})
    assert not result.ok
    assert field(result, "manifest") is None
    assert "E208" in _codes(result)


def test_column_count_mismatch_gives_e209(tmp_path):
    result = _compile(tmp_path, {"columns": ["a", "b"],
                                 "references": "ref('customer')",
                                 "referenced_columns": ["id"]})
    assert not result.ok
    assert field(result, "manifest") is None
    assert "E209" in _codes(result)