# hotdocs-criterion: sha256:36109866f73bec6ba6511fb1027bdc497ed02dade0f41c407b9929b8f9948eb5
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


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _project(tmp_path):
    pc = _dep("project-config")
    return pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path.resolve()),
        profile="shop",
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "main",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "main",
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


def _doc(tmp_path, data):
    loader = _dep("model-file-loader")
    ref = loader.ModelFileRef(
        package="shop",
        path=str((tmp_path / "models" / "shop.yml").resolve()),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    return loader.RawDocument(ref=ref, data=data, positions={"": 1})


def test_column_references_adds_single_column_fk(tmp_path):
    data = {
        "version": 1,
        "entities": [
            {
                "name": "customer",
                "columns": [{"name": "id", "type": "bigint"}],
                "primary_key": ["id"],
            },
            {
                "name": "orders",
                "columns": [
                    {"name": "order_id", "type": "bigint"},
                    {
                        "name": "customer_id",
                        "type": "bigint",
                        "references": 'ref("customer")',
                    },
                ],
                "primary_key": ["order_id"],
            },
        ],
    }
    result = model_compiler.compile_documents(
        [_doc(tmp_path, data)], _project(tmp_path), _target()
    )
    diags = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    matching = [fk for fk in fks if field(fk, "name") == "fk_orders_customer"]
    assert len(matching) == 1, [field(fk, "name") for fk in fks]
    fk = matching[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "entity.shop.customer"
    assert list(field(fk, "referenced_columns")) == ["id"]


def test_column_references_to_composite_pk_is_e219(tmp_path):
    data = {
        "version": 1,
        "entities": [
            {
                "name": "pair",
                "columns": [
                    {"name": "a", "type": "integer"},
                    {"name": "b", "type": "integer"},
                ],
                "primary_key": ["a", "b"],
            },
            {
                "name": "line_item",
                "columns": [
                    {"name": "id", "type": "bigint"},
                    {"name": "x", "type": "integer", "references": 'ref("pair")'},
                ],
                "primary_key": ["id"],
            },
        ],
    }
    result = model_compiler.compile_documents(
        [_doc(tmp_path, data)], _project(tmp_path), _target()
    )
    diags = field(result, "diagnostics")
    codes = [field(d, "code") for d in diags]
    assert "E219" in codes, [str(d) for d in diags]
    e219 = [d for d in diags if field(d, "code") == "E219"]
    assert all(field(d, "severity") == "error" for d in e219)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None