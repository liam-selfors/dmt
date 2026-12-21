# hotdocs-criterion: sha256:fb4e4db7bbed6e98af71522e8f32c14d39c2df9146c3e380de73a1a50abf25a8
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


def _doc(loader, project_dir):
    models_dir = Path(project_dir) / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    text = (
        "version: 1\n"
        "sources:\n"
        "  - name: erp\n"
        "    database: lake\n"
        "    schema: erp_raw\n"
        "    tables:\n"
        "      - name: regions\n"
        "        columns:\n"
        "          - name: region_id\n"
        "            type: int\n"
        "          - name: name\n"
        "            type: varchar(50)\n"
        "        primary_key: [region_id]\n"
    )
    file_path = models_dir / "sources.yml"
    file_path.write_text(text)
    ref = loader.ModelFileRef(
        package="shop",
        path=str(file_path.resolve()),
        rel_path="models/sources.yml",
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "sources": [
            {
                "name": "erp",
                "database": "lake",
                "schema": "erp_raw",
                "tables": [
                    {
                        "name": "regions",
                        "columns": [
                            {"name": "region_id", "type": "int"},
                            {"name": "name", "type": "varchar(50)"},
                        ],
                        "primary_key": ["region_id"],
                    }
                ],
            }
        ],
    }
    positions = {
        "": 1,
        "/version": 1,
        "/sources": 3,
        "/sources/0": 3,
        "/sources/0/name": 3,
        "/sources/0/database": 4,
        "/sources/0/schema": 5,
        "/sources/0/tables": 7,
        "/sources/0/tables/0": 7,
        "/sources/0/tables/0/name": 7,
        "/sources/0/tables/0/columns": 9,
        "/sources/0/tables/0/columns/0": 9,
        "/sources/0/tables/0/columns/0/name": 9,
        "/sources/0/tables/0/columns/0/type": 10,
        "/sources/0/tables/0/columns/1": 11,
        "/sources/0/tables/0/columns/1/name": 11,
        "/sources/0/tables/0/columns/1/type": 12,
        "/sources/0/tables/0/primary_key": 13,
        "/sources/0/tables/0/primary_key/0": 13,
    }
    return loader.RawDocument(ref=ref, data=data, positions=positions)


def test_source_table_becomes_source_node(tmp_path):
    project_config = load_dep("project-config")
    loader = load_dep("model-file-loader")

    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")

    project = _project(project_config, project_dir.resolve())
    target = _target(project_config)
    docs = [_doc(loader, project_dir)]

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = field(result, "diagnostics")
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]

    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    uid = "source.shop.erp.regions"
    assert uid in nodes, list(nodes)
    node = nodes[uid]

    assert field(node, "unique_id") == uid
    assert field(node, "resource_type") == "source"
    assert field(node, "source_name") == "erp"
    assert field(node, "schema") == "erp_raw"
    assert field(node, "database") == "lake"

    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["region_id", "name"]
    assert [field(c, "type") for c in columns] == ["integer", "string(50)"]

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_regions"
    assert list(field(pk, "columns")) == ["region_id"]