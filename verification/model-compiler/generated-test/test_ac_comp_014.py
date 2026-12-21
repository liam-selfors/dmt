# hotdocs-criterion: sha256:02d794653fbf945c9f2bf713c13f1a3c64ba85f040e1dcfb6086105c7f9d14cc
"""AC-COMP-014: constraint columns match case-insensitively, store the declared
spelling, and an unknown column gives E211 naming it."""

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


def _dep(slug):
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


MODEL_HEAD = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: Id\n"
    "        type: integer\n"
    "      - name: name\n"
    "        type: string\n"
    "    primary_key: [id]\n"
    "    unique_keys:\n"
    "      - columns: [NAME]\n"
)

MODEL_INDEX = (
    "    indexes:\n"
    "      - columns: [nme]\n"
)


def _compile(project_dir, model_text):
    project_config = _dep("project-config")
    model_file_loader = _dep("model-file-loader")

    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "customer.yml").write_text(model_text, encoding="utf-8")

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
    docs = model_file_loader.load_all(project)
    assert len(docs) == 1
    return model_compiler.compile_documents(docs, project, target)


def test_unknown_index_column_gives_e211_naming_it(tmp_path):
    result = _compile(tmp_path / "with_index", MODEL_HEAD + MODEL_INDEX)

    diagnostics = list(field(result, "diagnostics"))
    e211 = [d for d in diagnostics if field(d, "code") == "E211"]
    assert e211, [str(d) for d in diagnostics]
    for d in e211:
        assert field(d, "severity") == "error"
        # Only the index column is unknown: [id] and [NAME] match
        # case-insensitively and must not be reported.
        assert "nme" in field(d, "message"), field(d, "message")

    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_keys_store_declared_column_spelling(tmp_path):
    result = _compile(tmp_path / "without_index", MODEL_HEAD)

    diagnostics = list(field(result, "diagnostics"))
    assert not [d for d in diagnostics if field(d, "code") == "E211"], [
        str(d) for d in diagnostics
    ]
    assert field(result, "ok") is True, [str(d) for d in diagnostics]

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.customer"]

    primary_key = field(node, "primary_key")
    assert primary_key is not None
    assert list(field(primary_key, "columns")) == ["Id"]

    unique_keys = list(field(node, "unique_keys"))
    assert len(unique_keys) == 1
    assert list(field(unique_keys[0], "columns")) == ["name"]