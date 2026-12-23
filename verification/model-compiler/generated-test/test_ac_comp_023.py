# hotdocs-criterion: sha256:9d64017a3b3e9c358af778cc2ab8b9e70d7d5830984d375ccbcc0336a9468058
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


MODEL_TEXT = (
    "version: 1\n"
    "entities:\n"
    "  - name: things\n"
    "    columns:\n"
    "      - name: a\n"
    "        type: int\n"
    "      - name: A\n"
    "        type: integr\n"
)


def test_ac_comp_023_repeated_name_and_bad_type_both_reported(tmp_path):
    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "models" / "things.yml").write_text(MODEL_TEXT, encoding="utf-8")

    project_config = _load_dependency("project-config")
    project = project_config.load_project(str(project_dir))
    defaults = field(project, "defaults")
    if isinstance(defaults, dict):
        if defaults.get("schema") is None:
            defaults["schema"] = "main"
        if defaults.get("audit_schema") is None:
            defaults["audit_schema"] = "main"

    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )

    result = model_compiler.compile_project(project, target)
    diagnostics = list(field(result, "diagnostics"))
    rendered = [str(d) for d in diagnostics]

    e202 = [d for d in diagnostics if field(d, "code") == "E202"]
    assert e202, "expected an E202 for the repeated column name; got: " + repr(rendered)

    e205_integr = [
        d
        for d in diagnostics
        if field(d, "code") == "E205" and "integr" in str(field(d, "message"))
    ]
    assert e205_integr, "expected an E205 for type 'integr'; got: " + repr(rendered)
    for d in e205_integr:
        assert field(d, "severity") == "error"