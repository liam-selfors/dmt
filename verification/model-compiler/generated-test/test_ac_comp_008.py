# hotdocs-criterion: sha256:807bc570e045b2d11a0cdfb446df57c969758ba4378868473e988762bf970cd0
import importlib.util
import os
import sys
from pathlib import Path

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
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _project_and_target(tmp_path):
    project_config = _dependency("project-config")
    project = project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
        profile="shop",
        model_paths=["models"],
        fixture_paths=["fixtures"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "public",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "public",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="d",
        threads=4,
        credentials={"host": "localhost", "user": "u", "port": 5432, "dbname": "d"},
    )
    return project, target


def _document(tmp_path):
    loader = _dependency("model-file-loader")
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    file_path = models_dir / "orders.yml"
    file_path.write_text("version: 1\n")
    ref = loader.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "entities": [
            {
                "name": "orders",
                "columns": [
                    {"name": "a", "type": "integer"},
                    {"name": "b", "type": "integer"},
                    {"name": "c", "type": "integer"},
                    {"name": "code", "type": "string", "unique": True},
                ],
                "unique_keys": [{"columns": ["a", "b"]}],
                "indexes": [{"columns": ["c"]}],
                "checks": [
                    {"expression": "a > 0"},
                    {"name": "ck_named", "expression": "b > 0"},
                    {"expression": "c > 0"},
                ],
            }
        ],
    }
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 2,
        "/entities/0": 2,
        "/entities/0/name": 2,
    }
    return loader.RawDocument(ref=ref, data=data, positions=positions)


def test_ac_comp_008_default_constraint_and_index_names(tmp_path):
    project, target = _project_and_target(tmp_path)
    doc = _document(tmp_path)

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = field(result, "diagnostics")
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in diagnostics]

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.orders" in nodes
    node = nodes["entity.shop.orders"]

    unique_names = [field(k, "name") for k in field(node, "unique_keys")]
    assert unique_names == ["uq_orders_a_b", "uq_orders_code"]

    unique_columns = [list(field(k, "columns")) for k in field(node, "unique_keys")]
    assert unique_columns == [["a", "b"], ["code"]]

    index_names = [field(i, "name") for i in field(node, "indexes")]
    assert index_names == ["ix_orders_c"]

    check_names = [field(c, "name") for c in field(node, "checks")]
    assert check_names == ["ck_orders_1", "ck_named", "ck_orders_2"]