# hotdocs-criterion: sha256:2c5ccf1c4ddef1ff474440a1e623f6cc3b083103beb730f4f33c361c03585614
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


def _load_project_config_module():
    gen = next(
        p for p in Path(model_file_loader.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


DUPLICATE_TEXT = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    name: orders_again\n"
    "    columns: []\n"
)


def _make_project(tmp_path):
    project_dir = tmp_path / "proj"
    models = project_dir / "models"
    models.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    (models / "dup.yml").write_text(DUPLICATE_TEXT)
    (models / "empty.yml").write_text("")
    return project_dir


def _refs_by_name(project):
    refs = model_file_loader.discover(project)
    by_name = {}
    for ref in refs:
        rel_path = field(ref, "rel_path")
        by_name[rel_path.split("/")[-1]] = ref
    return by_name


def test_duplicate_key_raises_and_empty_file_yields_none(tmp_path):
    project_config = _load_project_config_module()
    project_dir = _make_project(tmp_path)
    project = project_config.load_project(str(project_dir))

    refs = _refs_by_name(project)
    assert "dup.yml" in refs
    assert "empty.yml" in refs

    # Sanity check on the fixture: line 4 is the repeated "name" key.
    assert DUPLICATE_TEXT.splitlines()[3].strip().startswith("name:")

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(refs["dup.yml"], project)
    err = excinfo.value
    assert field(err, "line") == 4
    assert field(err, "message") == "duplicate key name"

    doc = model_file_loader.load_file(refs["empty.yml"], project)
    assert field(doc, "data") is None