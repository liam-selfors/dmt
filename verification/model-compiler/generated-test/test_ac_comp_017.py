# hotdocs-criterion: sha256:93a150931c5a683a56f18b46e1a0edfcc7b11c4c9e71fa8f2418b1881a69341b
import importlib.util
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
            if Path(existing_file).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _entity_yaml(name, schema, index_name):
    return (
        "  - name: " + name + "\n"
        "    schema: " + schema + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "    indexes:\n"
        "      - name: " + index_name + "\n"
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
    for name, schema, index_name in entities:
        text = text + _entity_yaml(name, schema, index_name)
    (models_dir / "model.yml").write_text(text, encoding="utf-8")

    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    docs = model_file_loader.load_all(project, target=target)
    assert len(docs) == 1
    return model_compiler.compile_documents(docs, project, target)


def _e217(result):
    return [d for d in field(result, "diagnostics") if field(d, "code") == "E217"]


def _describe(result):
    return [str(d) for d in field(result, "diagnostics")]


def test_same_schema_shared_index_name_gives_one_e217(tmp_path):
    result = _compile(
        tmp_path,
        [
            ("orders", "core", "ix_shared"),
            ("customers", "core", "ix_shared"),
        ],
    )
    found = _e217(result)
    assert len(found) == 1, _describe(result)
    assert field(found[0], "severity") == "error"
    assert field(result, "manifest") is None


def test_different_schemas_shared_index_name_gives_no_e217(tmp_path):
    result = _compile(
        tmp_path,
        [
            ("orders", "core", "ix_shared"),
            ("customers", "staging", "ix_shared"),
        ],
    )
    assert _e217(result) == [], _describe(result)