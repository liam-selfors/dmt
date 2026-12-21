# hotdocs-criterion: sha256:ce66f32eb4a6346a498cfdc39200eb0cf57c61273b57e8fb713dd970631b82cd
"""AC-LOAD-001: discover returns the root project's model files, sorted by rel_path.

Covers: R-LOAD-001
"""

import importlib.util
import os
import sys
from pathlib import Path

import model_file_loader


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _project_config_module():
    gen = next(
        p
        for p in Path(model_file_loader.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    existing_file = getattr(existing, "__file__", None) if existing else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(
        str(path)
    ):
        return existing
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    model_text = "version: 1\nentities: []\n"
    models = project_dir / "models"
    _write(models / "b.yml", model_text)
    _write(models / "a.yaml", model_text)
    _write(models / "sub" / "c.yml", model_text)
    _write(models / "notes.txt", "just some notes\n")
    _write(models / ".hidden" / "d.yml", model_text)
    return project_dir


def test_ac_load_001_discover_returns_sorted_refs_for_root_project(tmp_path):
    project_dir = _make_project(tmp_path)
    project_config = _project_config_module()
    project = project_config.load_project(str(project_dir))

    refs = model_file_loader.discover(project)

    assert isinstance(refs, list)
    rel_paths = [field(ref, "rel_path") for ref in refs]
    assert rel_paths == ["models/a.yaml", "models/b.yml", "models/sub/c.yml"]

    assert [field(ref, "package") for ref in refs] == ["shop", "shop", "shop"]

    assert field(refs[0], "rel_path") == "models/a.yaml"
    assert field(refs[2], "rel_dir") == "sub"