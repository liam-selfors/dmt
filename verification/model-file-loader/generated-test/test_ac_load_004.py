# hotdocs-criterion: sha256:d008ed3491e66d97193f25ca033d3e3d4be234765475fdca01fcf49841b9c989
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
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _make_project(project_dir, model_text):
    project_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "customer.yml").write_text(model_text, encoding="utf-8")
    pc = _project_config_module()
    return pc.load_project(str(project_dir))


def _only_ref(project, repo_root):
    refs = model_file_loader.discover(project, repo_root=repo_root)
    matches = [r for r in refs if str(field(r, "path")).endswith("customer.yml")]
    assert len(matches) == 1
    return matches[0]


def test_ac_load_004_positions_and_syntax_error(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    repo_root_s = str(repo_root)

    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
    )
    project = _make_project(tmp_path / "proj_ok", text)
    ref = _only_ref(project, repo_root_s)
    doc = model_file_loader.load_file(ref, project, repo_root=repo_root_s)

    positions = field(doc, "positions")
    assert positions["/version"] == 1
    assert positions["/entities/0/name"] == 3
    assert positions["/entities/0/columns/0/type"] == 6
    assert positions[""] == 1

    bad_project = _make_project(tmp_path / "proj_bad", "entities: [unclosed\n")
    bad_ref = _only_ref(bad_project, repo_root_s)
    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(bad_ref, bad_project, repo_root=repo_root_s)
    err = excinfo.value
    assert isinstance(err.line, int)
    assert not isinstance(err.line, bool)
    assert err.line >= 1
    assert err.message
    assert (":" + str(err.line) + ": ") in str(err)