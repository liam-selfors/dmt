# hotdocs-criterion: sha256:e4d80075f374d92f661a3d87fa3e33a80919e875f3ac45b6d800d8017c39a88a
"""AC-COMP-023: a repeated column name yields E202 and a bad type yields E205.

Covers: R-COMP-006
"""
import importlib.util
import sys
from pathlib import Path

import model_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: t\n"
    "    columns:\n"
    "      - name: a\n"
    "        type: int\n"
    "      - name: A\n"
    "        type: integr\n"
)
# Line of the second column's `type` value ("integr").
INTEGR_TYPE_LINE = 8


def _make_project(tmp_path):
    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    (project_dir / "models" / "m.yml").write_text(MODEL_YAML)

    profiles_dir = tmp_path / "profiles"
    profiles_dir.mkdir()
    (profiles_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n"
    )
    return project_dir, profiles_dir


def test_ac_comp_023_repeated_name_e202_and_bad_type_e205(tmp_path):
    project_config = _load_dependency("project-config")
    project_dir, profiles_dir = _make_project(tmp_path)

    project = project_config.load_project(str(project_dir))
    target = project_config.load_target(
        project, profiles_dir=str(profiles_dir), target="dev"
    )

    result = model_compiler.compile_project(project, target)

    diagnostics = list(field(result, "diagnostics"))
    rendered = [str(d) for d in diagnostics]

    e202 = [d for d in diagnostics if field(d, "code") == "E202"]
    assert e202, "expected an E202 for the repeated column name; got " + repr(rendered)

    e205 = [
        d
        for d in diagnostics
        if field(d, "code") == "E205" and "integr" in field(d, "message")
    ]
    assert e205, "expected an E205 for type 'integr'; got " + repr(rendered)

    d205 = e205[0]
    assert field(d205, "severity") == "error"
    assert field(d205, "line") == INTEGR_TYPE_LINE, repr(rendered)
    assert field(d205, "path") == "models/m.yml", repr(rendered)

    assert field(e202[0], "severity") == "error"

    assert result.ok is False
    assert field(result, "manifest") is None