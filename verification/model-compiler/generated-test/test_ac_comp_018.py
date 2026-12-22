# hotdocs-criterion: sha256:df6e2693e0ce0fafb8a0222e88f5b1a29c46504ea47d14ded731072917978c19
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
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _positions(value, pointer, out, counter):
    out[pointer] = counter[0]
    counter[0] += 1
    if isinstance(value, dict):
        for k, v in value.items():
            esc = str(k).replace("~", "~0").replace("/", "~1")
            _positions(v, pointer + "/" + esc, out, counter)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _positions(v, pointer + "/" + str(i), out, counter)
    return out


def test_ac_comp_018_source_table_becomes_source_node(tmp_path):
    project_config = _dep("project-config")
    loader = _dep("model-file-loader")

    project_dir = str(tmp_path.resolve())
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)

    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    project = project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=project_dir,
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
    abs_path = os.path.join(project_dir, "models", "sources.yml")
    ref = loader.ModelFileRef(
        package="shop",
        path=abs_path,
        rel_path="models/sources.yml",
        model_path="models",
        rel_dir="",
    )
    doc = loader.RawDocument(
        ref=ref, data=data, positions=_positions(data, "", {}, [1])
    )

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = field(result, "diagnostics")
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    uid = "source.shop.erp.regions"
    assert uid in nodes, list(nodes)
    node = nodes[uid]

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

    assert list(field(node, "foreign_keys")) == []