import dataclasses
import importlib.util
import os
import sys

import model_file_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass
class _ProjectConfigReplica:
    name: str
    version: str
    project_dir: str
    profile: str
    model_paths: list
    target_path: str
    packages_install_path: str
    vars: dict
    cli_vars: dict
    defaults: dict
    models: dict
    lint: dict
    quoting: dict
    on_apply_start: list
    on_apply_end: list


def _tool_root():
    path = os.path.abspath(model_file_loader.__file__)
    d = os.path.dirname(path)
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_real_project_config():
    root = _tool_root()
    if root is None:
        return None
    base = os.path.join(root, "gen", "project-config")
    candidates = [
        os.path.join(base, "project_config.py"),
        os.path.join(base, "project_config", "__init__.py"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            module_name = "project_config_for_ac_load_001"
            spec = importlib.util.spec_from_file_location(module_name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            try:
                spec.loader.exec_module(module)
            except Exception:
                sys.modules.pop(module_name, None)
                return None
            return module
    return None


def _make_project(project_dir):
    pc = _load_real_project_config()
    if pc is not None and hasattr(pc, "load_project"):
        try:
            return pc.load_project(project_dir)
        except Exception:
            pass
    return _ProjectConfigReplica(
        name="shop",
        version="0.1.0",
        project_dir=project_dir,
        profile="shop",
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def test_discover_returns_sorted_model_refs(tmp_path):
    project_dir = str(tmp_path.resolve() / "shop")
    os.makedirs(project_dir)
    _write(os.path.join(project_dir, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")

    models = os.path.join(project_dir, "models")
    _write(os.path.join(models, "b.yml"), "version: 1\nentities: []\n")
    _write(os.path.join(models, "a.yaml"), "version: 1\nentities: []\n")
    _write(os.path.join(models, "sub", "c.yml"), "version: 1\nentities: []\n")
    _write(os.path.join(models, "notes.txt"), "not a model\n")
    _write(os.path.join(models, ".hidden", "d.yml"), "version: 1\nentities: []\n")

    project = _make_project(project_dir)

    refs = list(model_file_loader.discover(project))

    rel_paths = [field(r, "rel_path") for r in refs]
    assert rel_paths == ["models/a.yaml", "models/b.yml", "models/sub/c.yml"]

    for r in refs:
        assert field(r, "package") == "shop"

    assert field(refs[0], "rel_path") == "models/a.yaml"
    assert field(refs[2], "rel_dir") == "sub"