# hotdocs-criterion: sha256:83ea78480c645a019375b061891a42238b0bc75a510e487f344d7f25686d45c0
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
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def test_ac_comp_025_duplicate_source_column_is_e202(tmp_path):
    project_dir = tmp_path / "proj"
    models = project_dir / "models"
    models.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    (models / "sources.yml").write_text(
        "version: 1\n"
        + "sources:\n"
        + "  - name: raw\n"
        + "    schema: raw\n"
        + "    tables:\n"
        + "      - name: t\n"
        + "        columns:\n"
        + "          - name: a\n"
        + "            type: integer\n"
        + "          - name: A\n"
        + "            type: string\n"
    )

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
    diagnostics = list(field(result, "diagnostics"))
    e202 = [d for d in diagnostics if field(d, "code") == "E202"]
    assert len(e202) == 1, [str(d) for d in diagnostics]
    assert field(e202[0], "node") == "source.shop.raw.t"
    assert field(e202[0], "severity") == "error"