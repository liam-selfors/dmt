import importlib.util
import os
import sys
from pathlib import Path

import pytest

import model_file_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = Path(os.path.abspath(model_file_loader.__file__)).parent
    for candidate in [here] + list(here.parents):
        if candidate.name == "gen":
            return candidate.parent
    raise RuntimeError("could not locate tool root above model_file_loader")


def _load_module_from_path(module_name, path):
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_project_config(tool_root):
    base = tool_root / "gen" / "project-config"
    flat = base / "project_config.py"
    pkg = base / "project_config" / "__init__.py"
    path = flat if flat.exists() else pkg
    assert path.exists(), "project-config implementation not found under tool root"
    return _load_module_from_path("_ac_load_003_project_config", path)


def _same_path(a, b):
    return os.path.realpath(str(a)) == os.path.realpath(str(b))


def test_load_file_renders_vars_and_wraps_env_var_error(tmp_path, monkeypatch):
    monkeypatch.delenv("MISSING_X", raising=False)

    tool_root = _tool_root()
    project_config = _load_project_config(tool_root)

    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\nvars:\n  prefix: dim\n", encoding="utf-8"
    )
    customer_file = models_dir / "customer.yml"
    customer_file.write_text(
        'version: 1\nentities:\n  - name: {{ var("prefix") }}_customer\n',
        encoding="utf-8",
    )
    env_file = models_dir / "envmodel.yml"
    env_file.write_text(
        'version: 1\nentities:\n  - name: {{ env_var("MISSING_X") }}\n',
        encoding="utf-8",
    )

    project = project_config.load_project(str(project_dir))
    assert field(project, "vars") == {"prefix": "dim"}

    repo_root = str(tool_root)
    refs = model_file_loader.discover(project, repo_root=repo_root)

    def find_ref(target):
        for ref in refs:
            if _same_path(field(ref, "path"), target):
                return ref
        raise AssertionError("discover did not return %s; got %r" % (target, refs))

    customer_ref = find_ref(customer_file)
    env_ref = find_ref(env_file)

    # First file: var() renders from project vars.
    doc = model_file_loader.load_file(customer_ref, project, repo_root=repo_root)
    data = field(doc, "data")
    assert data["entities"][0]["name"] == "dim_customer"

    # Second file: unset env_var raises LoadError with the file path.
    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(env_ref, project, repo_root=repo_root)
    err = excinfo.value
    assert _same_path(err.path, env_file) or _same_path(
        err.path, field(env_ref, "path")
    )
    assert "MISSING_X" in err.message