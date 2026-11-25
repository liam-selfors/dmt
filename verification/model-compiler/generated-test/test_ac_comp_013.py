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
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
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


def _make_project(pc, project_dir):
    return pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir),
        profile="shop",
        model_paths=["models"],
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


def _make_target(pc):
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def test_ac_comp_013_foreign_key_defaults(tmp_path):
    pc = _dep("project-config")
    mfl = _dep("model-file-loader")

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    file_path = project_dir / "models" / "shop.yml"
    file_path.write_text("version: 1\n")

    data = {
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
                        "references": 'ref("customer")',
                    },
                    {"name": "bio", "type": "string"},
                ],
            },
        ],
    }

    ref = mfl.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    doc = mfl.RawDocument(ref=ref, data=data, positions={"": 1, "/version": 1})

    project = _make_project(pc, project_dir)
    target = _make_target(pc)

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = field(result, "diagnostics")
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True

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
    by_name = {field(fk, "name"): fk for fk in fks}
    first = by_name["fk_orders_customer"]
    second = by_name["fk_orders_customer_2"]
    assert list(field(first, "columns")) == ["billing_id"]
    assert list(field(second, "columns")) == ["shipping_id"]
    assert field(first, "optional") is False
    assert field(second, "optional") is True
    assert field(first, "cardinality") == "many_to_one"
    assert field(second, "cardinality") == "many_to_one"
    for fk in fks:
        assert field(fk, "ref_unique_id") == "entity.shop.customer"
        assert field(fk, "on_delete") == "no_action"
        assert field(fk, "on_update") == "no_action"

    profile = nodes["entity.shop.customer_profile"]
    pfks = list(field(profile, "foreign_keys"))
    assert len(pfks) == 1
    assert field(pfks[0], "ref_unique_id") == "entity.shop.customer"
    assert field(pfks[0], "cardinality") == "one_to_one"