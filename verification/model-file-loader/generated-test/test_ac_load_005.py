import importlib.util
import os
import sys

import pytest

import model_file_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = os.path.dirname(os.path.abspath(model_file_loader.__file__))
    cur = here
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    # Fallback: assume <root>/gen/<slug>/<module>
    return os.path.dirname(os.path.dirname(here))


def _load_module_from_path(module_name, path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_project_config_module():
    root = _tool_root()
    base = os.path.join(root, "gen", "project-config")
    flat = os.path.join(base, "project_config.py")
    pkg = os.path.join(base, "project_config", "__init__.py")
    if os.path.isfile(flat):
        return _load_module_from_path("project_config", flat)
    if os.path.isfile(pkg):
        return _load_module_from_path("project_config", pkg)
    pytest.skip("project-config component not available under tool root")


DUP_CONTENT = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    name: orders_again\n"
    "    columns: []\n"
)


@pytest.fixture
def project(tmp_path):
    proj = tmp_path / "proj"
    models = proj / "models"
    models.mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (models / "dup.yml").write_text(DUP_CONTENT)
    (models / "empty.yml").write_text("")
    project_config = _load_project_config_module()
    cfg = project_config.load_project(str(proj))
    return cfg, str(proj)


def _ref_for(refs, rel_path):
    for r in refs:
        if field(r, "rel_path") == rel_path:
            return r
    raise AssertionError(
        "no ref for %s among %r" % (rel_path, [field(r, "rel_path") for r in refs])
    )


def test_duplicate_key_raises_and_empty_file_yields_none(project):
    cfg, proj_dir = project
    refs = model_file_loader.discover(cfg)
    dup_ref = _ref_for(refs, "models/dup.yml")
    empty_ref = _ref_for(refs, "models/empty.yml")

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(dup_ref, cfg)
    err = excinfo.value
    assert err.line == 4
    assert err.message == "duplicate key name"

    doc = model_file_loader.load_file(empty_ref, cfg)
    assert field(doc, "data") is None