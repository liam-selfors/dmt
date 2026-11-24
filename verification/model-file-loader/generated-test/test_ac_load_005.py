# hotdocs-criterion: sha256:0b427ba2129bddce8ffd01bf1f52c1e62ddbc1c090921023088b7c43b2d9f9f9
import importlib.util
import sys
from pathlib import Path

import pytest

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
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_ac_load_005_duplicate_key_and_empty_file(tmp_path):
    project_dir = tmp_path / "proj"
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")

    dup_text = (
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    name: orders_again\n"
        "    columns: []\n"
    )
    _write(project_dir / "models" / "dup.yml", dup_text)
    _write(project_dir / "models" / "empty.yml", "")

    project_config = _project_config_module()
    project = project_config.load_project(str(project_dir))

    refs = model_file_loader.discover(project)
    by_rel = {field(r, "rel_path"): r for r in refs}
    assert "models/dup.yml" in by_rel
    assert "models/empty.yml" in by_rel

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(by_rel["models/dup.yml"], project)
    err = excinfo.value
    assert err.line == 4
    assert err.message == "duplicate key name"

    doc = model_file_loader.load_file(by_rel["models/empty.yml"], project)
    assert field(doc, "data") is None