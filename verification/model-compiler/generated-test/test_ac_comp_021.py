# hotdocs-criterion: sha256:c2461c9059c899ba11e229e77482e694810e5c6effdea79646b9b189bd1946c6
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
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_comp_021_nodes_sorted_by_unique_id(tmp_path):
    project_config = _load_dependency("project-config")

    proj = tmp_path / "shop"
    _write(proj / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        proj / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n",
    )
    _write(
        proj / "models" / "a.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: zeta\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "  - name: alpha\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "  - name: mid\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "sources:\n"
        "  - name: raw\n"
        "    schema: raw\n"
        "    tables:\n"
        "      - name: t\n"
        "        columns:\n"
        "          - name: id\n"
        "            type: bigint\n",
    )
    pkg = proj / "dmt_packages" / "dims"
    _write(pkg / "dmt_project.yml", "name: dims\nconfig-version: 1\n")
    _write(
        pkg / "models" / "b.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: beta\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n",
    )

    project = project_config.load_project(str(proj))
    target = project_config.load_target(project, profiles_dir=str(proj))

    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = field(target, "schema")
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = field(target, "schema")

    result = model_compiler.compile_project(project, target)

    diagnostics = field(result, "diagnostics")
    manifest = field(result, "manifest")
    assert manifest is not None, [str(d) for d in diagnostics]

    nodes = field(manifest, "nodes")
    assert list(nodes) == [
        "entity.dims.beta",
        "entity.shop.alpha",
        "entity.shop.mid",
        "entity.shop.zeta",
        "source.shop.raw.t",
    ]