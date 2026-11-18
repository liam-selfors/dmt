# hotdocs-criterion: sha256:edcd8328c073e8e7561b79c59e1f78c81bbf0115bed46539d60c818976cc72c8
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
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _setup(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    proj = repo_root / "proj"
    models = proj / "models"
    models.mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    good_lines = [
        "version: 1",
        "entities:",
        "  - name: customer",
        "    columns:",
        "      - name: id",
        "        type: bigint",
    ]
    (models / "good.yml").write_text("\n".join(good_lines) + "\n")
    (models / "bad.yml").write_text("entities: [unclosed\n")

    project_config = _project_config_module()
    project = project_config.load_project(str(proj))
    refs = model_file_loader.discover(project, repo_root=str(repo_root))
    by_rel = {field(r, "rel_path"): r for r in refs}
    return repo_root, project, by_rel


def test_ac_load_004_positions_and_syntax_error(tmp_path):
    repo_root, project, by_rel = _setup(tmp_path)
    assert "models/good.yml" in by_rel
    assert "models/bad.yml" in by_rel

    doc = model_file_loader.load_file(
        by_rel["models/good.yml"], project, repo_root=str(repo_root)
    )
    positions = field(doc, "positions")
    assert positions["/version"] == 1
    assert positions["/entities/0/name"] == 3
    assert positions["/entities/0/columns/0/type"] == 6
    assert positions[""] == 1

    data = field(doc, "data")
    assert data["version"] == 1
    assert data["entities"][0]["name"] == "customer"
    assert data["entities"][0]["columns"][0]["type"] == "bigint"

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(
            by_rel["models/bad.yml"], project, repo_root=str(repo_root)
        )
    err = excinfo.value
    assert isinstance(err.line, int)
    assert not isinstance(err.line, bool)
    assert err.line >= 1
    assert err.message
    assert (":" + str(err.line) + ": ") in str(err)