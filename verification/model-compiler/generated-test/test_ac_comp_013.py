# hotdocs-criterion: sha256:77c9fa2395c5534f0e3525ae47b6397ad916cac1d221289965a509e7bca7396a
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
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


def _positions(data):
    positions = {}
    counter = [1]

    def esc(key):
        return str(key).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        positions[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _model_data():
    return {
        "version": 1,
        "entities": [
            {
                "name": "customer",
                "columns": [
                    {"name": "customer_id", "type": "bigint"},
                    {"name": "full_name", "type": "string"},
                ],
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
                    {"columns": ["billing_id"], "references": 'ref("customer")'},
                    {"columns": ["shipping_id"], "references": 'ref("customer")'},
                ],
            },
            {
                "name": "customer_profile",
                "columns": [
                    {
                        "name": "customer_id",
                        "type": "bigint",
                        "references": 'ref("customer")',
                    },
                    {"name": "bio", "type": "string"},
                ],
                "primary_key": ["customer_id"],
            },
        ],
    }


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "      - name: full_name\n"
    "        type: string\n"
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
    "        references: 'ref(\"customer\")'\n"
    "      - columns: [shipping_id]\n"
    "        references: 'ref(\"customer\")'\n"
    "  - name: customer_profile\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: 'ref(\"customer\")'\n"
    "      - name: bio\n"
    "        type: string\n"
    "    primary_key: [customer_id]\n"
)


def test_ac_comp_013_foreign_key_defaults(tmp_path):
    project_config = _load_dep("project-config")
    model_file_loader = _load_dep("model-file-loader")

    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    model_path = models_dir / "shop.yml"
    model_path.write_text(MODEL_YAML)

    project = project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir),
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

    data = _model_data()
    ref = model_file_loader.ModelFileRef(
        package="shop",
        path=str(model_path),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    doc = model_file_loader.RawDocument(ref=ref, data=data, positions=_positions(data))

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = field(result, "diagnostics")
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    fks = list(field(orders, "foreign_keys"))
    assert len(fks) == 2

    by_cols = {tuple(field(fk, "columns")): fk for fk in fks}
    billing = by_cols[("billing_id",)]
    shipping = by_cols[("shipping_id",)]

    assert field(billing, "name") == "fk_orders_customer"
    assert field(shipping, "name") == "fk_orders_customer_2"
    assert [field(fk, "name") for fk in fks] == [
        "fk_orders_customer",
        "fk_orders_customer_2",
    ]
    assert field(billing, "optional") is False
    assert field(shipping, "optional") is True
    assert field(billing, "cardinality") == "many_to_one"
    assert field(shipping, "cardinality") == "many_to_one"
    assert field(billing, "ref_unique_id") == "entity.shop.customer"
    assert field(shipping, "ref_unique_id") == "entity.shop.customer"

    profile = nodes["entity.shop.customer_profile"]
    profile_fks = list(field(profile, "foreign_keys"))
    assert len(profile_fks) == 1
    assert list(field(profile_fks[0], "columns")) == ["customer_id"]
    assert field(profile_fks[0], "ref_unique_id") == "entity.shop.customer"
    assert field(profile_fks[0], "cardinality") == "one_to_one"