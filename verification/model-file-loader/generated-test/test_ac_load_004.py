# hotdocs-criterion: sha256:d233474108e63a4464932ae7de2681557295de691e1f56b91a37cf0e224f8d5f
"""AC-LOAD-004: load_file records positions and reports YAML syntax errors with a line.

Covers: R-LOAD-004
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
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    if (base / "project_config.py").is_file():
        path = base / "project_config.py"
    else:
        path = base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file:
        try:
            if Path(existing_file).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "project_config")


def _make_project(root, file_name, text):
    project_dir = root
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (models_dir / file_name).write_text(text, encoding="utf-8")
    project_config = _project_config_module()
    project = project_config.load_project(str(project_dir))
    refs = model_file_loader.discover(project)
    matching = [
        ref
        for ref in refs
        if os.path.basename(str(field(ref, "path"))) == file_name
    ]
    assert len(matching) == 1, "discover should find the one model file written"
    return project, matching[0]


GOOD_LINES = [
    "version: 1",
    "entities:",
    "  - name: customer",
    "    columns:",
    "      - name: id",
    "        type: bigint",
]


def test_positions_record_one_based_start_lines(tmp_path):
    project, ref = _make_project(
        tmp_path / "good", "customer.yml", "\n".join(GOOD_LINES) + "\n"
    )

    doc = model_file_loader.load_file(ref, project)

    positions = field(doc, "positions")
    assert positions["/version"] == 1
    assert positions["/entities/0/name"] == 3
    assert positions["/entities/0/columns/0/type"] == 6
    assert positions[""] == 1


def test_yaml_syntax_error_raises_load_error_with_line(tmp_path):
    project, ref = _make_project(
        tmp_path / "bad", "broken.yml", "entities: [unclosed\n"
    )

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(ref, project)

    line = excinfo.value.line
    assert isinstance(line, int) and not isinstance(line, bool)
    assert line >= 1