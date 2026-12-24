# hotdocs-criterion: sha256:cfe0d88d0f80c288e028bdd65ef588fcf39a644bf8bb9cad5de757213be90ce9
import importlib.util
import sys
from pathlib import Path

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
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_load_001_discover_order_and_fields(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")

    models = project_dir / "models"
    _write(models / "b.yml", "version: 1\nentities: []\n")
    _write(models / "a.yaml", "version: 1\nentities: []\n")
    _write(models / "sub" / "c.yml", "version: 1\nentities: []\n")
    _write(models / "notes.txt", "not a model file\n")
    _write(models / ".hidden" / "d.yml", "version: 1\nentities: []\n")

    project_config = _project_config_module()
    project = project_config.load_project(str(project_dir))

    refs = model_file_loader.discover(project)
    refs = list(refs)

    rel_paths = [field(r, "rel_path") for r in refs]
    assert rel_paths == ["models/a.yaml", "models/b.yml", "models/sub/c.yml"]

    for r in refs:
        assert field(r, "package") == "shop"

    assert field(refs[0], "rel_path") == "models/a.yaml"
    assert field(refs[2], "rel_dir") == "sub"