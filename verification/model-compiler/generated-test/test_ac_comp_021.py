# hotdocs-criterion: sha256:bd0469922a347651d712c31c35de8962a7cc49ecf0faf017c8198ae297d0ff2b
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


SHOP_PROJECT = "name: shop\nconfig-version: 1\n"
DIMS_PROJECT = "name: dims\nconfig-version: 1\n"

SHOP_MODELS = (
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

DIMS_MODELS = (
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
    (project_dir / "dmt_project.yml").write_text(SHOP_PROJECT)
    (project_dir / "models" / "a.yml").write_text(SHOP_MODELS)

    dims_dir = project_dir / "dmt_packages" / "dims"
    (dims_dir / "models").mkdir(parents=True)
    (dims_dir / "dmt_project.yml").write_text(DIMS_PROJECT)
    (dims_dir / "models" / "b.yml").write_text(DIMS_MODELS)

    project_config = _load_dependency("project-config")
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

    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "main"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "main"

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