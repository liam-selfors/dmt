# hotdocs-criterion: sha256:7ce443764bcaa253866a89d190f73cf15f99d7c15b269aae20cf9ac12ef2ae2e
"""AC-COMP-018: source tables become `source` nodes with parsed column types
and their declared primary key."""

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
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _positions(data):
    positions = {}
    counter = [1]

    def escape(segment):
        return str(segment).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for key, child in value.items():
                counter[0] += 1
                walk(child, pointer + "/" + escape(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                counter[0] += 1
                walk(child, pointer + "/" + str(index))

    walk(data, "")
    return positions


def test_source_table_becomes_source_node(tmp_path):
    project_config = _dependency("project-config")
    model_file_loader = _dependency("model-file-loader")

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)

    project = project_config.ProjectConfig(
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
        postgres={"extensions": []},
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

    data = {
        "version": 1,
        "sources": [
            {
                "name": "erp",
                "schema": "erp_raw",
                "database": "lake",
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
    rel_path = "models/sources.yml"
    model_path = project_dir / "models" / "sources.yml"
    model_path.write_text(
        "version: 1\n"
        "sources:\n"
        "  - name: erp\n"
        "    schema: erp_raw\n"
        "    database: lake\n"
        "    tables:\n"
        "      - name: regions\n"
        "        columns:\n"
        "          - {name: region_id, type: int}\n"
        "          - {name: name, type: varchar(50)}\n"
        "        primary_key: [region_id]\n"
    )
    ref = model_file_loader.ModelFileRef(
        package="shop",
        path=str(model_path),
        rel_path=rel_path,
        model_path="models",
        rel_dir="",
    )
    doc = model_file_loader.RawDocument(
        ref=ref,
        data=data,
        positions=_positions(data),
        scalar_texts={},
    )

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    assert "source.shop.erp.regions" in nodes
    node = nodes["source.shop.erp.regions"]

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