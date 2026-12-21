# hotdocs-criterion: sha256:6a1adf20a74c9e07963752e6483b8f2fbf9ce94cea0cc3a36848356b18650237
"""AC-LOAD-003: load_file renders a model file with project-config's
render_text before parsing, and re-raises a rendering ConfigError as
LoadError carrying the file path and the same message.

Covers: R-LOAD-003
"""
import importlib.util
import os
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


GOOD_TEXT = (
    "version: 1\n"
    "entities:\n"
    "  - name: {{ var(\"prefix\") }}_customer"
)

BAD_TEXT = (
    "version: 1\n"
    "entities:\n"
    "  - name: {{ env_var(\"MISSING_X\") }}_customer"
)


@pytest.fixture
def project_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("MISSING_X", raising=False)
    proj = tmp_path / "proj"
    models = proj / "models"
    models.mkdir(parents=True)
    project_yml = (
        "name: shop\n"
        "config-version: 1\n"
        "vars:\n"
        "  prefix: dim\n"
    )
    (proj / "dmt_project.yml").write_text(project_yml, encoding="utf-8")
    (models / "good.yml").write_text(GOOD_TEXT, encoding="utf-8")
    (models / "bad.yml").write_text(BAD_TEXT, encoding="utf-8")
    return proj


def _load_project(project_dir):
    project_config = _project_config_module()
    return project_config.load_project(str(project_dir))


def _ref_for(project, filename):
    refs = model_file_loader.discover(project)
    matches = [
        ref for ref in refs if os.path.basename(field(ref, "path")) == filename
    ]
    assert len(matches) == 1, "expected exactly one discovered ref for " + repr(
        filename
    )
    return matches[0]


def test_var_is_rendered_before_parsing(project_dir):
    project = _load_project(project_dir)
    assert field(project, "vars") == {"prefix": "dim"}

    ref = _ref_for(project, "good.yml")
    doc = model_file_loader.load_file(ref, project)

    data = field(doc, "data")
    assert data["version"] == 1
    assert data["entities"][0]["name"] == "dim_customer"


def test_missing_env_var_raises_load_error_with_file_path(project_dir):
    project = _load_project(project_dir)
    ref = _ref_for(project, "bad.yml")
    ref_path = field(ref, "path")

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(ref, project)

    err = excinfo.value
    assert err.path is not None
    assert os.path.realpath(str(err.path)) == os.path.realpath(str(ref_path))
    assert os.path.realpath(str(err.path)) == os.path.realpath(
        str(project_dir / "models" / "bad.yml")
    )
    assert "MISSING_X" in err.message
    assert "MISSING_X" in str(err)