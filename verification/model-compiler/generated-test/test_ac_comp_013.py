# hotdocs-criterion: sha256:60f46756335fe9a79fa834921a8ddc044df5a101e50ead5e4fb69795d7317c95
import importlib.util
import os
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


def _gen_dir():
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "    primary_key: [customer_id]\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "      - name: billing_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "      - name: shipping_id\n"
    "        type: bigint\n"
    "        nullable: true\n"
    "    primary_key: [order_id]\n"
    "    foreign_keys:\n"
    "      - columns: [billing_id]\n"
    "        references: ref(\"customer\")\n"
    "      - columns: [shipping_id]\n"
    "        references: ref(\"customer\")\n"
    "  - name: customer_profile\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "      - name: bio\n"
    "        type: string\n"
    "    primary_key: [customer_id]\n"
    "    foreign_keys:\n"
    "      - columns: [customer_id]\n"
    "        references: ref(\"customer\")\n"
)


def _find_node(nodes, name):
    if "entity.shop." + name in nodes:
        return nodes["entity.shop." + name]
    for node in nodes.values():
        if field(node, "name") == name:
            return node
    raise AssertionError("node " + repr(name) + " not in manifest")


def test_ac_comp_013_foreign_key_defaults(tmp_path):
    project_config = _load_dependency("project-config")
    model_file_loader = _load_dependency("model-file-loader")

    project_dir = tmp_path / "shop"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "models" / "shop.yml").write_text(MODEL_YAML, encoding="utf-8")

    project = project_config.load_project(str(project_dir))
    defaults = field(project, "defaults")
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

    docs = model_file_loader.load_all(project, target=target)
    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = field(result, "diagnostics")
    assert field(result, "ok"), [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")

    orders = _find_node(nodes, "orders")
    fks = list(field(orders, "foreign_keys"))
    assert [field(fk, "name") for fk in fks] == [
        "fk_orders_customer",
        "fk_orders_customer_2",
    ]
    assert [list(field(fk, "columns")) for fk in fks] == [["billing_id"], ["shipping_id"]]
    assert [field(fk, "optional") for fk in fks] == [False, True]
    assert [field(fk, "cardinality") for fk in fks] == ["many_to_one", "many_to_one"]

    profile = _find_node(nodes, "customer_profile")
    profile_fks = list(field(profile, "foreign_keys"))
    assert len(profile_fks) == 1
    assert field(profile_fks[0], "cardinality") == "one_to_one"