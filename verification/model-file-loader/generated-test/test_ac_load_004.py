# hotdocs-criterion: sha256:1c5772cd2996dca3d32a5a2609f77f527d5ae6aece2154fac65cfa29cd8d2f4d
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
    gen = next(p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen")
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


def _make_project(tmp_path):
    project_dir = tmp_path / "proj"
    models = project_dir / "models"
    models.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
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
    return project_dir


def _ref_for(refs, rel_path):
    for ref in refs:
        if field(ref, "rel_path") == rel_path:
            return ref
    raise AssertionError("no ref for " + repr(rel_path))


def test_ac_load_004_positions_and_syntax_error(tmp_path):
    project_config = _project_config_module()
    project_dir = _make_project(tmp_path)
    project = project_config.load_project(str(project_dir))

    refs = model_file_loader.discover(project)
    good_ref = _ref_for(refs, "models/good.yml")
    bad_ref = _ref_for(refs, "models/bad.yml")

    doc = model_file_loader.load_file(good_ref, project)
    data = field(doc, "data")
    assert data["version"] == 1
    assert data["entities"][0]["name"] == "customer"
    assert data["entities"][0]["columns"][0]["type"] == "bigint"

    positions = field(doc, "positions")
    assert positions["/version"] == 1
    assert positions["/entities/0/name"] == 3
    assert positions["/entities/0/columns/0/type"] == 6
    assert positions[""] == 1

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(bad_ref, project)
    err = excinfo.value
    line = getattr(err, "line")
    assert isinstance(line, int) and not isinstance(line, bool)
    assert line >= 1
    message = getattr(err, "message")
    assert isinstance(message, str) and message
    assert (":" + str(line) + ": ") in str(err)