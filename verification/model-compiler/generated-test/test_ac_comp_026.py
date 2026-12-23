# hotdocs-criterion: sha256:d3a320bdb8f82886ec321eb3c57a91ad4fbff6d4059cf4340440027f94dc2122
"""AC-COMP-026 (R-COMP-021): str() of a Diagnostic.

Given a project whose only model file models/h.yml holds
"description: '{{ lipsum }}'" on an entity, compile_project is not ok, the
diagnostics hold exactly one E101, and its str() is
"models/h.yml: error E101: 'lipsum' is undefined". The two other str()
forms of a Diagnostic are checked directly.
"""

import importlib.util
import os
import sys
from pathlib import Path

import model_compiler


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
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "project_config")


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    models = project_dir / "models"
    models.mkdir()
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: h\n"
        "    description: '" + "{{ lipsum }}" + "'\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
    )
    (models / "h.yml").write_text(text, encoding="utf-8")


def test_ac_comp_026_diagnostic_str(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write_project(project_dir)

    pc = _project_config_module()
    project = pc.load_project(str(project_dir))
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )

    result = model_compiler.compile_project(project, target)

    assert field(result, "ok") is False
    assert field(result, "manifest") is None

    diagnostics = list(field(result, "diagnostics"))
    e101 = [d for d in diagnostics if field(d, "code") == "E101"]
    assert len(e101) == 1, [str(d) for d in diagnostics]
    assert str(e101[0]) == "models/h.yml: error E101: 'lipsum' is undefined"

    d1 = model_compiler.Diagnostic("error", "E206", "m", "models/a.yml", 3, None)
    assert str(d1) == "models/a.yml:3: error E206: m"

    d2 = model_compiler.Diagnostic("warning", "W101", "m", None, None, None)
    assert str(d2) == "warning W101: m"