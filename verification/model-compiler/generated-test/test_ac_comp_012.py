# hotdocs-criterion: sha256:90718eea15438aa9ee5a7dc23008c250875eea4a6233a1b7135ad0567696f6c0
"""AC-COMP-012: foreign key column types must be fk_compatible with the
referenced column types, else E210 naming both types; the check is skipped
when the referenced source table declares no columns."""

import importlib.util
import sys
from pathlib import Path

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dep(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _project(project_dir):
    pc = _dep("project-config")
    return pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir),
        profile="shop",
        model_paths=["models"],
        fixture_paths=["fixtures"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "main",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "main",
            "constraint_validation": "immediate",
        },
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


def _doc(project_dir, data):
    mfl = _dep("model-file-loader")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(Path(project_dir) / "models" / "model.yml"),
        rel_path="models/model.yml",
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(ref=ref, data=data, positions={"": 1})


def _customer():
    return {
        "name": "customer",
        "columns": [
            {"name": "id", "type": "bigint"},
            {"name": "label", "type": "string"},
        ],
        "primary_key": ["id"],
    }


def _orders_with_fk_type(fk_type):
    return {
        "name": "orders",
        "columns": [
            {"name": "order_id", "type": "bigint"},
            {"name": "customer_id", "type": fk_type},
        ],
        "primary_key": ["order_id"],
        "foreign_keys": [
            {
                "columns": ["customer_id"],
                "references": "ref('customer')",
                "referenced_columns": ["id"],
            }
        ],
    }


def _compile(tmp_path, data):
    project = _project(tmp_path)
    target = _target()
    return model_compiler.compile_documents([_doc(tmp_path, data)], project, target)


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def _e210(result):
    return [d for d in field(result, "diagnostics") if field(d, "code") == "E210"]


def _error_codes(result):
    return [
        field(d, "code")
        for d in field(result, "diagnostics")
        if field(d, "severity") == "error"
    ]


def test_integer_fk_to_bigint_is_accepted(tmp_path):
    data = {"version": 1, "entities": [_customer(), _orders_with_fk_type("integer")]}
    result = _compile(tmp_path, data)
    assert _e210(result) == [], _codes(result)
    assert result.ok, _error_codes(result)
    assert field(result, "manifest") is not None


def test_string_fk_to_bigint_gives_e210_naming_both_types(tmp_path):
    data = {"version": 1, "entities": [_customer(), _orders_with_fk_type("string")]}
    result = _compile(tmp_path, data)
    e210 = _e210(result)
    assert len(e210) == 1, _codes(result)
    diag = e210[0]
    assert field(diag, "severity") == "error"
    message = field(diag, "message")
    assert "string" in message
    assert "bigint" in message
    assert not result.ok
    assert field(result, "manifest") is None


def test_decimal_fk_to_bigint_gives_e210_naming_both_types(tmp_path):
    data = {
        "version": 1,
        "entities": [_customer(), _orders_with_fk_type("decimal(10,2)")],
    }
    result = _compile(tmp_path, data)
    e210 = _e210(result)
    assert len(e210) == 1, _codes(result)
    diag = e210[0]
    assert field(diag, "severity") == "error"
    message = field(diag, "message")
    assert "decimal" in message
    assert "10" in message and "2" in message
    assert "bigint" in message
    assert not result.ok
    assert field(result, "manifest") is None


def test_fk_to_source_table_without_columns_is_accepted(tmp_path):
    data = {
        "version": 1,
        "sources": [
            {
                "name": "geo",
                "schema": "raw",
                "tables": [
                    {"name": "region", "columns": [], "primary_key": ["region_id"]}
                ],
            }
        ],
        "entities": [
            {
                "name": "store",
                "columns": [
                    {"name": "store_id", "type": "bigint"},
                    {"name": "region_id", "type": "string"},
                ],
                "primary_key": ["store_id"],
                "foreign_keys": [
                    {
                        "columns": ["region_id"],
                        "references": "source('geo', 'region')",
                        "referenced_columns": ["region_id"],
                    }
                ],
            }
        ],
    }
    result = _compile(tmp_path, data)
    assert _e210(result) == [], _codes(result)
    assert result.ok, _error_codes(result)
    assert field(result, "manifest") is not None