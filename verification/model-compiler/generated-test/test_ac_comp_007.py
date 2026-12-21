# hotdocs-criterion: sha256:68e80bd927ff59947c2b6b9837f6a3452fa170379772ae6ed27e39071d327eee
import importlib.util
import os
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


def _gen_dir():
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def load_dep(slug):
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


def make_project(project_config, project_dir):
    return project_config.ProjectConfig(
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


def make_target(project_config):
    return project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def make_doc(loader, project_dir, entities):
    models = Path(project_dir) / "models"
    models.mkdir(parents=True, exist_ok=True)
    file_path = models / "m.yml"
    file_path.write_text("version: 1\n")
    ref = loader.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/m.yml",
        model_path="models",
        rel_dir="",
    )
    data = {"version": 1, "entities": entities}
    positions = {"": 1, "/version": 1, "/entities": 2}
    return loader.RawDocument(ref=ref, data=data, positions=positions)


def compile_entities(tmp_path, entities):
    project_config = load_dep("project-config")
    loader = load_dep("model-file-loader")
    project = make_project(project_config, tmp_path)
    target = make_target(project_config)
    doc = make_doc(loader, tmp_path, entities)
    return model_compiler.compile_documents([doc], project, target)


def error_codes(result):
    return [
        field(d, "code")
        for d in field(result, "diagnostics")
        if field(d, "severity") == "error"
    ]


def get_node(manifest, uid):
    nodes = field(manifest, "nodes")
    return nodes[uid]


def test_ac_comp_007_primary_key_forms(tmp_path):
    entities = [
        {
            "name": "a",
            "columns": [
                {"name": "id", "type": "integer", "primary_key": True},
                {"name": "label", "type": "string"},
            ],
        },
        {
            "name": "b",
            "columns": [
                {"name": "x", "type": "integer"},
                {"name": "y", "type": "integer"},
                {"name": "z", "type": "string"},
            ],
            "primary_key": {"columns": ["x", "y"], "name": "pk_bee"},
        },
    ]
    result = compile_entities(tmp_path / "ok", entities)
    assert error_codes(result) == [], [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None

    a = get_node(manifest, "entity.shop.a")
    pk_a = field(a, "primary_key")
    assert pk_a is not None
    assert field(pk_a, "name") == "pk_a"
    assert list(field(pk_a, "columns")) == ["id"]
    id_col = next(c for c in field(a, "columns") if field(c, "name") == "id")
    assert field(id_col, "nullable") is False

    b = get_node(manifest, "entity.shop.b")
    pk_b = field(b, "primary_key")
    assert pk_b is not None
    assert field(pk_b, "name") == "pk_bee"
    assert list(field(pk_b, "columns")) == ["x", "y"]


def test_ac_comp_007_both_forms_is_e214(tmp_path):
    entities = [
        {
            "name": "c",
            "columns": [
                {"name": "id", "type": "integer", "primary_key": True},
                {"name": "v", "type": "string"},
            ],
            "primary_key": ["id"],
        },
    ]
    result = compile_entities(tmp_path / "c", entities)
    assert "E214" in error_codes(result), [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_ac_comp_007_nullable_key_column_is_e212(tmp_path):
    entities = [
        {
            "name": "d",
            "columns": [
                {"name": "k", "type": "integer", "nullable": True},
                {"name": "v", "type": "string"},
            ],
            "primary_key": ["k"],
        },
    ]
    result = compile_entities(tmp_path / "d", entities)
    assert "E212" in error_codes(result), [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None