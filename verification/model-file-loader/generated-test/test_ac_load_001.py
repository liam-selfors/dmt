# hotdocs-criterion: sha256:bf1ea204a91319d52afcf777bd3455c914e88ee9171d6b31545db10d864a08db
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


def _load_project_config():
    gen = next(
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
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


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_load_001_discover_order_and_filtering(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")

    models = project_dir / "models"
    _write(models / "b.yml", "version: 1\n")
    _write(models / "a.yaml", "version: 1\n")
    _write(models / "sub" / "c.yml", "version: 1\n")
    _write(models / "notes.txt", "not a model file\n")
    _write(models / ".hidden" / "d.yml", "version: 1\n")

    project_config = _load_project_config()
    project = project_config.load_project(str(project_dir))

    refs = model_file_loader.discover(project)
    refs = list(refs)

    rel_paths = [field(r, "rel_path") for r in refs]
    assert rel_paths == ["models/a.yaml", "models/b.yml", "models/sub/c.yml"]

    for r in refs:
        assert field(r, "package") == "shop"
        assert field(r, "model_path") == "models"

    a_ref, b_ref, c_ref = refs
    assert field(a_ref, "rel_path") == "models/a.yaml"
    assert field(a_ref, "rel_dir") == ""
    assert field(b_ref, "rel_dir") == ""
    assert field(c_ref, "rel_dir") == "sub"

    expected_files = [models / "a.yaml", models / "b.yml", models / "sub" / "c.yml"]
    for r, expected in zip(refs, expected_files):
        p = field(r, "path")
        assert os.path.isabs(p)
        assert Path(p).resolve() == expected.resolve()