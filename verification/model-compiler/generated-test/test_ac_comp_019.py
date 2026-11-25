# hotdocs-criterion: sha256:a0511485dc301a7b25aec03c67ce0cbeacea8ec4cd05f8e085daa4f751df37e7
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
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def test_ac_comp_019_manifest_top_level_fields(tmp_path):
    project_config = _load_dependency("project-config")

    proj = tmp_path / "shop"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
        "defaults:\n"
        "  strict_constraints: true\n"
    )
    models = proj / "models"
    models.mkdir()
    (models / "a.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: a\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
    )

    project = project_config.load_project(str(proj))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "main"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "main"
    assert defaults["strict_constraints"] is True

    result = model_compiler.compile_project(project, target)

    diagnostics = field(result, "diagnostics")
    assert result.ok is True, [str(d) for d in diagnostics]

    manifest = field(result, "manifest")
    assert manifest is not None
    assert field(manifest, "project_name") == "shop"
    assert field(manifest, "target_name") == "dev"
    assert field(manifest, "adapter_type") == "duckdb"
    assert dict(field(manifest, "defaults")) == {
        "enforcement": "auto",
        "strict_constraints": True,
    }

    metadata = field(manifest, "metadata")
    assert field(metadata, "dmt_schema_version") == 1

    nodes = field(manifest, "nodes")
    assert "entity.shop.a" in nodes
    node = nodes["entity.shop.a"]
    assert field(node, "original_file_path") == "models/a.yml"