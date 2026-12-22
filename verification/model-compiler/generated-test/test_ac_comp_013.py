# hotdocs-criterion: sha256:89d63be82fadffc559f66d081e93a4f7cd52a08711508ea48122a4a641d49dda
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


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _positions(data):
    positions = {}
    counter = [1]

    def esc(seg):
        return str(seg).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        positions[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + esc(i))

    walk(data, "")
    return positions


def test_ac_comp_013_foreign_key_defaults(tmp_path):
    pc = _dep("project-config")
    mfl = _dep("model-file-loader")

    models_dir = tmp_path / "models"
    models_dir.mkdir()
    (tmp_path / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")

    data = {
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
                        "references": 'ref("customer")',
                    },
                ],
                "primary_key": ["customer_id"],
            },
        ],
    }
    model_path = models_dir / "shop.yml"
    model_path.write_text("version: 1\n")

    ref = mfl.ModelFileRef(
        package="shop",
        path=str(model_path),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    doc = mfl.RawDocument(ref=ref, data=data, positions=_positions(data))

    project = pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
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
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": ":memory:"},
    )

    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")

    orders = nodes["entity.shop.orders"]
    fks = list(field(orders, "foreign_keys"))
    assert len(fks) == 2
    assert [field(fk, "name") for fk in fks] == [
        "fk_orders_customer",
        "fk_orders_customer_2",
    ]
    assert [list(field(fk, "columns")) for fk in fks] == [
        ["billing_id"],
        ["shipping_id"],
    ]
    assert field(fks[0], "optional") is False
    assert field(fks[1], "optional") is True
    for fk in fks:
        assert field(fk, "cardinality") == "many_to_one"
        assert field(fk, "ref_unique_id") == "entity.shop.customer"
        assert field(fk, "on_delete") == "no_action"
        assert field(fk, "on_update") == "no_action"

    profile = nodes["entity.shop.customer_profile"]
    pfks = list(field(profile, "foreign_keys"))
    assert len(pfks) == 1
    assert field(pfks[0], "ref_unique_id") == "entity.shop.customer"
    assert field(pfks[0], "cardinality") == "one_to_one"