# hotdocs-criterion: sha256:a92d7a986401d40eeedd93ca0519cc338afccc3a2eb05f9285be49587716227f
import importlib.util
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


def _load_project_config_module():
    gen = next(
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    path = (
        base / "project_config.py"
        if (base / "project_config.py").is_file()
        else base / "project_config" / "__init__.py"
    )
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_load_001_discover_order_and_skips(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")

    models = project_dir / "models"
    _write(models / "b.yml", "version: 1\n")
    _write(models / "a.yaml", "version: 1\n")
    _write(models / "sub" / "c.yml", "version: 1\n")
    _write(models / "notes.txt", "not a model file\n")
    _write(models / ".hidden" / "d.yml", "version: 1\n")

    project_config = _load_project_config_module()
    project = project_config.load_project(str(project_dir))

    refs = model_file_loader.discover(project)

    rel_paths = [field(r, "rel_path") for r in refs]
    assert rel_paths == ["models/a.yaml", "models/b.yml", "models/sub/c.yml"]

    for r in refs:
        assert field(r, "package") == "shop"

    assert field(refs[0], "rel_path") == "models/a.yaml"

    c_ref = refs[2]
    assert field(c_ref, "rel_path") == "models/sub/c.yml"
    assert field(c_ref, "rel_dir") == "sub"