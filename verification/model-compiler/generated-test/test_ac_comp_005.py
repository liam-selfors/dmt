# hotdocs-criterion: sha256:76a34ed6d80ba0123878b6183c62c75d9653aef710b0371af92403c87152b62c
"""AC-COMP-005: template columns are appended after the entity's own, in list
order; a template column clashing with an existing column is E218."""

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
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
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


def _project(project_config, project_dir):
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


def _target(project_config):
    return project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


TEMPLATE = {
    "name": "audit",
    "columns": [
        {"name": "created_at", "type": "timestamp"},
        {"name": "updated_at", "type": "timestamp"},
    ],
}

FIRST = {
    "name": "orders",
    "schema": "main",
    "templates": ["audit"],
    "columns": [{"name": "id", "type": "bigint"}],
}

SECOND = {
    "name": "events",
    "schema": "main",
    "templates": ["audit"],
    "columns": [{"name": "created_at", "type": "timestamp"}],
}


def _positions(n_entities):
    positions = {
        "": 1,
        "/version": 1,
        "/templates": 2,
        "/templates/0": 3,
        "/templates/0/name": 3,
        "/templates/0/columns": 4,
        "/templates/0/columns/0": 5,
        "/templates/0/columns/0/name": 5,
        "/templates/0/columns/0/type": 6,
        "/templates/0/columns/1": 7,
        "/templates/0/columns/1/name": 7,
        "/templates/0/columns/1/type": 8,
        "/entities": 9,
    }
    line = 10
    for i in range(n_entities):
        prefix = "/entities/" + str(i)
        positions[prefix] = line
        positions[prefix + "/name"] = line
        positions[prefix + "/schema"] = line + 1
        positions[prefix + "/templates"] = line + 2
        positions[prefix + "/templates/0"] = line + 3
        positions[prefix + "/columns"] = line + 4
        positions[prefix + "/columns/0"] = line + 5
        positions[prefix + "/columns/0/name"] = line + 5
        positions[prefix + "/columns/0/type"] = line + 6
        line += 7
    return positions


def _doc(model_file_loader, project_dir, entities):
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    file_path = models / "shop.yml"
    file_path.write_text("version: 1\n")
    ref = model_file_loader.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "templates": [TEMPLATE],
        "entities": entities,
    }
    return model_file_loader.RawDocument(
        ref=ref, data=data, positions=_positions(len(entities))
    )


def test_ac_comp_005_template_columns_appended_in_order(tmp_path):
    project_config = _load_dependency("project-config")
    model_file_loader = _load_dependency("model-file-loader")
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    project = _project(project_config, project_dir)
    target = _target(project_config)

    # First entity alone: column order id, created_at, updated_at.
    doc = _doc(model_file_loader, project_dir, [dict(FIRST)])
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    names = [field(c, "name") for c in field(node, "columns")]
    assert names == ["id", "created_at", "updated_at"]


def test_ac_comp_005_template_column_clash_is_e218(tmp_path):
    project_config = _load_dependency("project-config")
    model_file_loader = _load_dependency("model-file-loader")
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    project = _project(project_config, project_dir)
    target = _target(project_config)

    doc = _doc(model_file_loader, project_dir, [dict(FIRST), dict(SECOND)])
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    e218 = [d for d in diags if field(d, "code") == "E218"]
    assert e218, [str(d) for d in diags]
    assert all(field(d, "severity") == "error" for d in e218)
    # The clash belongs to the second entity, never the first.
    assert not any(field(d, "node") == "entity.shop.orders" for d in e218)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None