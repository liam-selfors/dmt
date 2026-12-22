# hotdocs-criterion: sha256:e84ebcd28bef21afc2ee72803de87971d996416bdc49a7a259e06faafba0c07d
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


def test_ac_comp_019_manifest_top_level_fields_and_original_file_path(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
        "defaults:\n"
        "  strict_constraints: true\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "a.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "      - name: note\n"
        "        type: string\n"
    )

    project_config = _load_dependency("project-config")
    project = project_config.load_project(str(project_dir))
    target = project_config.load_target(project, profiles_dir=str(project_dir), target="dev")

    result = model_compiler.compile_project(project, target)

    diags = field(result, "diagnostics")
    assert result.ok is True, [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None

    assert field(manifest, "project_name") == "shop"
    assert field(manifest, "target_name") == "dev"
    assert field(manifest, "adapter_type") == "duckdb"

    defaults = field(manifest, "defaults")
    assert dict(defaults) == {
        "enforcement": "auto",
        "strict_constraints": True,
        "constraint_validation": "immediate",
    }

    metadata = field(manifest, "metadata")
    assert field(metadata, "dmt_schema_version") == 1

    nodes = field(manifest, "nodes")
    assert "entity.shop.orders" in nodes, list(nodes)
    node = nodes["entity.shop.orders"]
    assert field(node, "original_file_path") == "models/a.yml"