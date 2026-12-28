# hotdocs-criterion: sha256:d2e8aae448794fe16c2530c892c509d01f88270246ff6c4e737f95b8ccb08305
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_comp_019_manifest_header_and_original_file_path(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()

    _write(
        project_dir / "dmt_project.yml",
        "name: shop\n"
        "config-version: 1\n"
        "defaults:\n"
        "  strict_constraints: true\n",
    )
    _write(
        project_dir / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n",
    )
    _write(
        project_dir / "models" / "a.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: integer\n"
        "      - name: note\n"
        "        type: string\n",
    )

    project_config = _load_dependency("project-config")
    project = project_config.load_project(str(project_dir))
    target = project_config.load_target(
        project, profiles_dir=str(project_dir), target="dev"
    )

    result = model_compiler.compile_project(project, target)

    diagnostics = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diagnostics]

    manifest = field(result, "manifest")
    assert manifest is not None

    assert field(manifest, "project_name") == "shop"
    assert field(manifest, "target_name") == "dev"
    assert field(manifest, "adapter_type") == "duckdb"
    assert dict(field(manifest, "defaults")) == {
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