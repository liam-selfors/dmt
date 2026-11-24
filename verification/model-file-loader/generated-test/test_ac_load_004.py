# hotdocs-criterion: sha256:523d1c8dc0c579ad2553da1dacadb1cd7a4ddda60592ba8b1dbcb5934b5b9296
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


def _load_project_config():
    gen = next(
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _make_project(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    project_dir = repo_root / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    models = project_dir / "models"
    models.mkdir()
    good_lines = [
        "version: 1",
        "entities:",
        "  - name: customer",
        "    columns:",
        "      - name: id",
        "        type: bigint",
    ]
    (models / "good.yml").write_text("\n".join(good_lines) + "\n", encoding="utf-8")
    (models / "bad.yml").write_text("entities: [unclosed\n", encoding="utf-8")
    return repo_root, project_dir


def _ref_named(refs, filename):
    for ref in refs:
        if Path(field(ref, "path")).name == filename:
            return ref
    raise AssertionError("no discovered ref for " + repr(filename))


def test_ac_load_004_positions_and_syntax_error(tmp_path):
    repo_root, project_dir = _make_project(tmp_path)
    project_config = _load_project_config()
    project = project_config.load_project(str(project_dir))

    refs = model_file_loader.discover(project, repo_root=str(repo_root))
    good_ref = _ref_named(refs, "good.yml")
    bad_ref = _ref_named(refs, "bad.yml")

    doc = model_file_loader.load_file(good_ref, project, repo_root=str(repo_root))
    positions = field(doc, "positions")

    assert positions["/version"] == 1
    assert positions["/entities/0/name"] == 3
    assert positions["/entities/0/columns/0/type"] == 6
    assert positions[""] == 1

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(bad_ref, project, repo_root=str(repo_root))

    err = excinfo.value
    line = field(err, "line")
    assert isinstance(line, int) and not isinstance(line, bool)
    assert line >= 1
    message = field(err, "message")
    assert isinstance(message, str) and message
    assert (":" + str(line) + ":") in str(err)