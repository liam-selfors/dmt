# hotdocs-criterion: sha256:1b8014623d4bf6979f10379a56f64e4a48d5142603b45b70b90980f18ce55005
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


def _gen_dir():
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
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
    "        references: ref('customer')\n"
    "      - columns: [shipping_id]\n"
    "        references: ref('customer')\n"
    "  - name: customer_profile\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "        references: ref('customer')\n"
    "      - name: bio\n"
    "        type: string\n"
)

MODEL_DATA = {
    "version": 1,
    "entities": [
        {
            "name": "customer",
            "columns": [{"name": "customer_id", "type": "bigint"}],
            "primary_key": ["customer_id"],
        },
        {
            "name": "orders",
            "columns": [
                {"name": "order_id", "type": "bigint"},
                {"name": "billing_id", "type": "bigint", "nullable": False},
                {"name": "shipping_id", "type": "bigint", "nullable": True},
            ],
            "primary_key": ["order_id"],
            "foreign_keys": [
                {"columns": ["billing_id"], "references": "ref('customer')"},
                {"columns": ["shipping_id"], "references": "ref('customer')"},
            ],
        },
        {
            "name": "customer_profile",
            "columns": [
                {
                    "name": "customer_id",
                    "type": "bigint",
                    "primary_key": True,
                    "references": "ref('customer')",
                },
                {"name": "bio", "type": "string"},
            ],
        },
    ],
}

POSITIONS = {
    "": 1,
    "/version": 1,
    "/entities": 3,
    "/entities/0": 3,
    "/entities/0/name": 3,
    "/entities/0/columns": 5,
    "/entities/0/columns/0": 5,
    "/entities/0/columns/0/name": 5,
    "/entities/0/columns/0/type": 6,
    "/entities/0/primary_key": 7,
    "/entities/0/primary_key/0": 7,
    "/entities/1": 8,
    "/entities/1/name": 8,
    "/entities/1/columns": 10,
    "/entities/1/columns/0": 10,
    "/entities/1/columns/0/name": 10,
    "/entities/1/columns/0/type": 11,
    "/entities/1/columns/1": 12,
    "/entities/1/columns/1/name": 12,
    "/entities/1/columns/1/type": 13,
    "/entities/1/columns/1/nullable": 14,
    "/entities/1/columns/2": 15,
    "/entities/1/columns/2/name": 15,
    "/entities/1/columns/2/type": 16,
    "/entities/1/columns/2/nullable": 17,
    "/entities/1/primary_key": 18,
    "/entities/1/primary_key/0": 18,
    "/entities/1/foreign_keys": 20,
    "/entities/1/foreign_keys/0": 20,
    "/entities/1/foreign_keys/0/columns": 20,
    "/entities/1/foreign_keys/0/columns/0": 20,
    "/entities/1/foreign_keys/0/references": 21,
    "/entities/1/foreign_keys/1": 22,
    "/entities/1/foreign_keys/1/columns": 22,
    "/entities/1/foreign_keys/1/columns/0": 22,
    "/entities/1/foreign_keys/1/references": 23,
    "/entities/2": 24,
    "/entities/2/name": 24,
    "/entities/2/columns": 26,
    "/entities/2/columns/0": 26,
    "/entities/2/columns/0/name": 26,
    "/entities/2/columns/0/type": 27,
    "/entities/2/columns/0/primary_key": 28,
    "/entities/2/columns/0/references": 29,
    "/entities/2/columns/1": 30,
    "/entities/2/columns/1/name": 30,
    "/entities/2/columns/1/type": 31,
}


def _build(tmp_path):
    project_config = _dep("project-config")
    loader = _dep("model-file-loader")

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    model_path = project_dir / "models" / "shop.yml"
    model_path.write_text(MODEL_YAML, encoding="utf-8")

    project = project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir.resolve()),
        profile="shop",
        model_paths=["models"],
        fixture_paths=["fixtures"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "main",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "main",
            "constraint_validation": "immediate",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    ref = loader.ModelFileRef(
        package="shop",
        path=str(model_path.resolve()),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    doc = loader.RawDocument(ref=ref, data=MODEL_DATA, positions=dict(POSITIONS))
    return [doc], project, target


def _node(manifest, uid):
    nodes = field(manifest, "nodes")
    assert uid in nodes, "missing node " + repr(uid) + " in " + repr(list(nodes))
    return nodes[uid]


def test_ac_comp_013_foreign_key_defaults(tmp_path):
    docs, project, target = _build(tmp_path)

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = field(result, "diagnostics")
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None

    orders = _node(manifest, "entity.shop.orders")
    fks = list(field(orders, "foreign_keys"))
    assert len(fks) == 2

    by_col = {tuple(field(fk, "columns")): fk for fk in fks}
    billing = by_col[("billing_id",)]
    shipping = by_col[("shipping_id",)]

    # Names follow declaration order: billing first, shipping second.
    assert [field(fk, "name") for fk in fks] == [
        "fk_orders_customer",
        "fk_orders_customer_2",
    ]
    assert field(billing, "name") == "fk_orders_customer"
    assert field(shipping, "name") == "fk_orders_customer_2"

    assert field(billing, "optional") is False
    assert field(shipping, "optional") is True
    assert field(billing, "cardinality") == "many_to_one"
    assert field(shipping, "cardinality") == "many_to_one"

    for fk in fks:
        assert field(fk, "ref_unique_id") == "entity.shop.customer"

    profile = _node(manifest, "entity.shop.customer_profile")
    pfks = list(field(profile, "foreign_keys"))
    assert len(pfks) == 1
    assert list(field(pfks[0], "columns")) == ["customer_id"]
    assert field(pfks[0], "cardinality") == "one_to_one"