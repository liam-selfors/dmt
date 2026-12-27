# hotdocs-criterion: sha256:1f0fe52649abdc1538e38a059f9ebb50a359a8b88f5a42b48a86d44b0ebbab7a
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


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    models = project_dir / "models"
    models.mkdir()
    text = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: h\n"
        + "    description: '" + "{{" + " lipsum " + "}}" + "'\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: integer\n"
    )
    (models / "h.yml").write_text(text)


def test_ac_comp_026_diagnostic_str_forms(tmp_path):
    project_config = _load_dependency("project-config")

    project_dir = tmp_path / "proj"
    _write_project(project_dir)

    project = project_config.load_project(str(project_dir))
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