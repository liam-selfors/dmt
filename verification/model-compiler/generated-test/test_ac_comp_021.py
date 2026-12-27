# hotdocs-criterion: sha256:86cc6b90db21524a0ff4b27c01b9aa1f5d972ff723f1dc17a701b36aa1ed7ffe
"""AC-COMP-021: the manifest's nodes are in ascending unique-id order (R-COMP-020)."""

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
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

A_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: zeta\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "  - name: alpha\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "  - name: mid\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "sources:\n"
    "  - name: raw\n"
    "    schema: raw\n"
    "    tables:\n"
    "      - name: t\n"
    "        columns: []\n"
)

DIMS_PROJECT_YML = "name: dims\nconfig-version: 1\n"

DIMS_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: beta\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
)


def test_ac_comp_021_nodes_sorted_by_unique_id(tmp_path):
    project_dir = tmp_path / "shop"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(PROJECT_YML)
    (project_dir / "profiles.yml").write_text(PROFILES_YML)
    (project_dir / "models" / "a.yml").write_text(A_YML)

    dims_dir = project_dir / "dmt_packages" / "dims"
    (dims_dir / "models").mkdir(parents=True)
    (dims_dir / "dmt_project.yml").write_text(DIMS_PROJECT_YML)
    (dims_dir / "models" / "b.yml").write_text(DIMS_YML)

    project_config = _load_dependency("project-config")
    project = project_config.load_project(str(project_dir))
    target = project_config.load_target(project, profiles_dir=str(project_dir))

    result = model_compiler.compile_project(project, target)

    diagnostics = field(result, "diagnostics")
    assert field(result, "ok"), [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    assert list(nodes) == [
        "entity.dims.beta",
        "entity.shop.alpha",
        "entity.shop.mid",
        "entity.shop.zeta",
        "source.shop.raw.t",
    ]