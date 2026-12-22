# hotdocs-criterion: sha256:9c854d21896b79bd73a4d81d5457e101ea80b21362c180103e01f0233f22d467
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


def load_dep(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: code\n"
    "        type: integer\n"
    "        unique: true\n"
    "      - name: a\n"
    "        type: integer\n"
    "      - name: b\n"
    "        type: integer\n"
    "      - name: c\n"
    "        type: integer\n"
    "    unique_keys:\n"
    "      - columns: [a, b]\n"
    "    indexes:\n"
    "      - columns: [c]\n"
    "    checks:\n"
    "      - expression: \"a > 0\"\n"
    "      - name: ck_named\n"
    "        expression: \"b > 0\"\n"
    "      - expression: \"c > 0\"\n"
)


def test_ac_comp_008_default_constraint_names(tmp_path):
    project_config = load_dep("project-config")
    model_file_loader = load_dep("model-file-loader")

    proj_dir = tmp_path / "proj"
    (proj_dir / "models").mkdir(parents=True)
    (proj_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj_dir / "models" / "orders.yml").write_text(MODEL_YAML)

    project = project_config.load_project(str(proj_dir))
    defaults = field(project, "defaults")
    if isinstance(defaults, dict) and defaults.get("schema") is None:
        defaults["schema"] = "public"
    if isinstance(defaults, dict) and defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "public"

    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="shop",
        threads=4,
        credentials={"host": "localhost", "user": "dmt", "dbname": "shop"},
    )

    docs = model_file_loader.load_all(project, target=target)
    assert len(docs) == 1

    result = model_compiler.compile_documents(docs, project, target)
    diagnostics = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]

    unique_names = [field(k, "name") for k in field(node, "unique_keys")]
    assert unique_names == ["uq_orders_a_b", "uq_orders_code"]

    index_names = [field(i, "name") for i in field(node, "indexes")]
    assert index_names == ["ix_orders_c"]

    check_names = [field(c, "name") for c in field(node, "checks")]
    assert check_names == ["ck_orders_1", "ck_named", "ck_orders_2"]