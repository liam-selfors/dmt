# hotdocs-criterion: sha256:21c454d5fc75ea9d7b1fc8bc4b52c063afea0d66bd3a08e21ecec5e4b18d2fbd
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


MODEL_FILE = (
    "version: 1\n"
    "sources:\n"
    "  - name: raw\n"
    "    schema: raw\n"
    "    tables:\n"
    "      - name: events\n"
    "        columns:\n"
    "          - name: a\n"
    "            type: integer\n"
    "          - name: A\n"
    "            type: string\n"
)


def test_ac_comp_025_duplicate_source_column_is_e202(tmp_path):
    project_config = _load_dependency("project-config")

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "models" / "sources.yml").write_text(MODEL_FILE)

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

    assert field(result, "ok") is False
    assert field(result, "manifest") is None

    diagnostics = list(field(result, "diagnostics"))
    e202 = [d for d in diagnostics if field(d, "code") == "E202"]
    assert len(e202) == 1, [str(d) for d in diagnostics]
    assert field(e202[0], "node") == "source.shop.raw.events"
    assert field(e202[0], "severity") == "error"