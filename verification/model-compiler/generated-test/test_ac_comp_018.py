# hotdocs-criterion: sha256:f4808c4b3f01f734dd5d9b991b0d70075483d9b428ffc4d39f38a3b295928c3c
"""AC-COMP-018: source tables become source nodes in the manifest.

Given source erp (schema erp_raw, database lake) with table regions
(columns region_id int, name varchar(50); primary_key [region_id])
When compile_documents runs
Then the manifest has node source.shop.erp.regions with resource_type source,
source_name erp, schema erp_raw, database lake, column types integer and
string(50), and primary key pk_regions [region_id].
"""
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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file:
        try:
            if os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


MODEL_YAML_LINES = [
    "version: 1",
    "sources:",
    "  - name: erp",
    "    database: lake",
    "    schema: erp_raw",
    "    tables:",
    "      - name: regions",
    "        columns:",
    "          - name: region_id",
    "            type: int",
    "          - name: name",
    "            type: varchar(50)",
    "        primary_key: [region_id]",
]

MODEL_DATA = {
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

MODEL_POSITIONS = {
    "": 1,
    "/version": 1,
    "/sources": 2,
    "/sources/0": 3,
    "/sources/0/name": 3,
    "/sources/0/database": 4,
    "/sources/0/schema": 5,
    "/sources/0/tables": 6,
    "/sources/0/tables/0": 7,
    "/sources/0/tables/0/name": 7,
    "/sources/0/tables/0/columns": 8,
    "/sources/0/tables/0/columns/0": 9,
    "/sources/0/tables/0/columns/0/name": 9,
    "/sources/0/tables/0/columns/0/type": 10,
    "/sources/0/tables/0/columns/1": 11,
    "/sources/0/tables/0/columns/1/name": 11,
    "/sources/0/tables/0/columns/1/type": 12,
    "/sources/0/tables/0/primary_key": 13,
    "/sources/0/tables/0/primary_key/0": 13,
}


def _build_inputs(tmp_path):
    project_config = _dependency("project-config")
    model_file_loader = _dependency("model-file-loader")

    project_dir = tmp_path / "shop"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    model_path = models_dir / "sources.yml"
    model_path.write_text("\n".join(MODEL_YAML_LINES) + "\n", encoding="utf-8")

    project = project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir.resolve()),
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
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    ref = model_file_loader.ModelFileRef(
        package="shop",
        path=str(model_path.resolve()),
        rel_path="models/sources.yml",
        model_path="models",
        rel_dir="",
    )
    doc = model_file_loader.RawDocument(
        ref=ref,
        data=MODEL_DATA,
        positions=dict(MODEL_POSITIONS),
    )
    return [doc], project, target


def test_source_table_becomes_source_node(tmp_path):
    docs, project, target = _build_inputs(tmp_path)

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = list(field(result, "diagnostics"))
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]

    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    assert "source.shop.erp.regions" in nodes
    node = nodes["source.shop.erp.regions"]

    assert field(node, "unique_id") == "source.shop.erp.regions"
    assert field(node, "resource_type") == "source"
    assert field(node, "source_name") == "erp"
    assert field(node, "schema") == "erp_raw"
    assert field(node, "database") == "lake"

    columns = list(field(node, "columns"))
    assert [field(c, "name") for c in columns] == ["region_id", "name"]
    assert [field(c, "type") for c in columns] == ["integer", "string(50)"]

    primary_key = field(node, "primary_key")
    assert primary_key is not None
    assert field(primary_key, "name") == "pk_regions"
    assert list(field(primary_key, "columns")) == ["region_id"]

    # R-COMP-018: source tables are never given foreign keys.
    assert list(field(node, "foreign_keys")) == []