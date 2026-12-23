# hotdocs-criterion: sha256:35de4cccdf86e2375e882a6a29a11e3d939be4528a803a0bd685e7bf8943fe96
import importlib.util
import sys
from pathlib import Path

import pytest

import model_file_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _project_config_module():
    gen = next(
        p for p in Path(model_file_loader.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _make_project(tmp_path):
    project_dir = tmp_path / "proj"
    models = project_dir / "models"
    models.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    dup_text = (
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    name: orders_again\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
    )
    (models / "dup.yml").write_text(dup_text, encoding="utf-8")
    (models / "empty.yml").write_text("", encoding="utf-8")
    project_config = _project_config_module()
    project = project_config.load_project(str(project_dir))
    return project


def _ref_for(refs, rel_path):
    matches = [r for r in refs if field(r, "rel_path") == rel_path]
    assert len(matches) == 1, [field(r, "rel_path") for r in refs]
    return matches[0]


def test_ac_load_005_duplicate_key_and_empty_file(tmp_path):
    project = _make_project(tmp_path)
    refs = model_file_loader.discover(project)

    dup_ref = _ref_for(refs, "models/dup.yml")
    empty_ref = _ref_for(refs, "models/empty.yml")

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(dup_ref, project)
    err = excinfo.value
    assert err.line == 4
    assert err.message == "duplicate key name"

    doc = model_file_loader.load_file(empty_ref, project)
    assert field(doc, "data") is None