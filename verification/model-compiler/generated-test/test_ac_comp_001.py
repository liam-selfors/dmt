# hotdocs-criterion: sha256:72e43992b3d8729f294111226ae5e5409b4d9098659ea714309bc3f55ff8f149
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


BAD_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        nullable: \"yes\"\n"
)
BAD_NULLABLE_LINE = 7

GOOD_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: full_name\n"
    "        type: string\n"
)

PROFILES_YAML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)


def test_ac_comp_001_schema_issue_becomes_e102_and_other_docs_unaffected(tmp_path):
    project_config = _dependency("project-config")
    model_file_loader = _dependency("model-file-loader")

    project_dir = tmp_path / "proj"
    models = project_dir / "models"
    models.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "profiles.yml").write_text(PROFILES_YAML)
    (models / "bad.yml").write_text(BAD_YAML)
    (models / "good.yml").write_text(GOOD_YAML)

    project = project_config.load_project(str(project_dir))
    target = project_config.load_target(project, profiles_dir=str(project_dir))

    docs = model_file_loader.load_all(project, target=target)
    assert len(docs) == 2

    rel_paths = [field(field(d, "ref"), "rel_path") for d in docs]
    assert "models/bad.yml" in rel_paths
    assert "models/good.yml" in rel_paths

    bad_doc = docs[rel_paths.index("models/bad.yml")]
    pointer = "/entities/0/columns/0/nullable"
    assert model_file_loader.line_of(bad_doc, pointer) == BAD_NULLABLE_LINE

    result = model_compiler.compile_documents(docs, project, target)

    assert field(result, "ok") is False
    assert field(result, "manifest") is None

    diagnostics = list(field(result, "diagnostics"))
    e102 = [d for d in diagnostics if field(d, "code") == "E102"]
    assert len(e102) == 1, [str(d) for d in diagnostics]
    diag = e102[0]
    assert field(diag, "severity") == "error"
    assert field(diag, "line") == BAD_NULLABLE_LINE
    assert field(diag, "path") == "models/bad.yml"

    good_diags = [d for d in diagnostics if field(d, "path") == "models/good.yml"]
    assert good_diags == [], [str(d) for d in good_diags]