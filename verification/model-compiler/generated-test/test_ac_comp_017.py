# hotdocs-criterion: sha256:5fa71e1b626c612eb374f5c898a28014187bfcd60882f1771a37919471614fe2
"""AC-COMP-017: index names are unique per schema (R-COMP-017).

Given two entities in schema core each with an index named ix_shared, and
two in different schemas with that index name, when compile_documents runs,
then the first pair gives one E217 and the second pair none.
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


def _entity_yaml(name, schema):
    return (
        "  - name: " + name + "\n"
        "    schema: " + schema + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "    primary_key: [id]\n"
        "    indexes:\n"
        "      - name: ix_shared\n"
        "        columns: [id]\n"
    )


def _compile(tmp_path, entities):
    project_config = _dependency("project-config")
    model_file_loader = _dependency("model-file-loader")

    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    text = "version: 1\nentities:\n"
    for name, schema in entities:
        text = text + _entity_yaml(name, schema)
    (models_dir / "tables.yml").write_text(text, encoding="utf-8")

    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": os.path.join(str(tmp_path), "dev.duckdb")},
    )
    docs = model_file_loader.load_all(project, target=target)
    assert len(docs) == 1
    return model_compiler.compile_documents(docs, project, target)


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def test_same_schema_index_names_collide_once(tmp_path):
    result = _compile(tmp_path, [("alpha", "core"), ("beta", "core")])
    diags = [d for d in field(result, "diagnostics") if field(d, "code") == "E217"]
    assert len(diags) == 1, _codes(result)
    assert field(diags[0], "severity") == "error"
    assert result.ok is False
    assert field(result, "manifest") is None


def test_different_schema_index_names_do_not_collide(tmp_path):
    result = _compile(tmp_path, [("gamma", "sales"), ("delta", "finance")])
    codes = _codes(result)
    assert "E217" not in codes, codes
    assert result.ok is True, codes
    assert field(result, "manifest") is not None