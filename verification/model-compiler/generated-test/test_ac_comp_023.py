# hotdocs-criterion: sha256:03e89e0cf69bb4a97a769de77912bbc1fd8b03221cceb003fcfd42afe32cf85e
import importlib.util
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


MODEL_TEXT = (
    "version: 1\n"
    "entities:\n"
    "  - name: t\n"
    "    columns:\n"
    "      - name: a\n"
    "        type: int\n"
    "      - name: A\n"
    "        type: integr\n"
)


def test_ac_comp_023_repeated_column_name_and_bad_type(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(str(tmp_path / "dev.duckdb")) + "\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "t.yml").write_text(MODEL_TEXT)

    project_config = _load_dependency("project-config")
    project = project_config.load_project(str(project_dir))
    target = project_config.load_target(project, profiles_dir=str(project_dir))

    result = model_compiler.compile_project(project, target)

    diagnostics = list(field(result, "diagnostics"))
    codes = [field(d, "code") for d in diagnostics]

    e202 = [d for d in diagnostics if field(d, "code") == "E202"]
    assert e202, "expected an E202 for the repeated column name, got " + repr(
        [str(d) for d in diagnostics]
    )

    e205 = [
        d
        for d in diagnostics
        if field(d, "code") == "E205" and "integr" in field(d, "message")
    ]
    assert e205, "expected an E205 for type 'integr', got " + repr(
        [str(d) for d in diagnostics]
    )
    for d in e205:
        assert field(d, "severity") == "error"
        assert field(d, "line") == 8
        assert field(d, "path") == "models/t.yml"

    assert "E202" in codes and "E205" in codes
    assert field(result, "manifest") is None