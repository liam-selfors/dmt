import dataclasses
import os

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(frozen=True)
class ModelFileRef:
    package: str
    path: str
    rel_path: str
    model_path: str
    rel_dir: str


@dataclasses.dataclass
class RawDocument:
    ref: ModelFileRef
    data: dict
    positions: dict


@dataclasses.dataclass
class ProjectConfig:
    name: str = "shop"
    version: str = "0.1.0"
    project_dir: str = "/tmp/shop"
    profile: str = "shop"
    model_paths: list = dataclasses.field(default_factory=lambda: ["models"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = dataclasses.field(default_factory=dict)
    cli_vars: dict = dataclasses.field(default_factory=dict)
    defaults: dict = dataclasses.field(
        default_factory=lambda: {
            "schema": "main",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "main",
        }
    )
    models: dict = dataclasses.field(default_factory=dict)
    lint: dict = dataclasses.field(default_factory=dict)
    quoting: dict = dataclasses.field(default_factory=lambda: {"identifier": False})
    on_apply_start: list = dataclasses.field(default_factory=list)
    on_apply_end: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class TargetConfig:
    profile_name: str = "shop"
    target_name: str = "dev"
    type: str = "duckdb"
    schema: str = "main"
    database: object = None
    threads: int = 4
    credentials: dict = dataclasses.field(default_factory=lambda: {"path": "dev.duckdb"})


def _build_doc(project_dir):
    data = {
        "version": 1,
        "entities": [
            {
                "name": "customer",
                "columns": [
                    {"name": "customer_id", "type": "bigint"},
                    {"name": "email", "type": "string"},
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
    path = os.path.join(project_dir, "models", "shop.yml")
    ref = ModelFileRef(
        package="shop",
        path=path,
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    positions = {"": 1, "/version": 1, "/entities": 2}
    return RawDocument(ref=ref, data=data, positions=positions)


def _node(manifest, uid):
    nodes = field(manifest, "nodes")
    return nodes[uid]


def test_fk_defaults_names_optional_cardinality(tmp_path):
    project_dir = str(tmp_path / "shop")
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    project = ProjectConfig(project_dir=project_dir)
    target = TargetConfig()
    doc = _build_doc(project_dir)

    result = model_compiler.compile_documents([doc], project, target)

    diags = field(result, "diagnostics")
    manifest = field(result, "manifest")
    assert manifest is not None, "compile failed: %s" % [str(d) for d in diags]
    assert result.ok

    orders = _node(manifest, "entity.shop.orders")
    fks = list(field(orders, "foreign_keys"))
    assert len(fks) == 2

    names = [field(fk, "name") for fk in fks]
    assert names == ["fk_orders_customer", "fk_orders_customer_2"]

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

    profile = _node(manifest, "entity.shop.customer_profile")
    pfks = list(field(profile, "foreign_keys"))
    assert len(pfks) == 1
    assert list(field(pfks[0], "columns")) == ["customer_id"]
    assert field(pfks[0], "ref_unique_id") == "entity.shop.customer"
    assert field(pfks[0], "cardinality") == "one_to_one"