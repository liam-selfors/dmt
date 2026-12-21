# hotdocs-criterion: sha256:fee21c150f7b75e84aae098f84d2869929636c1bf70dd91f4c4df2d56aecbd4c
import importlib.util
import sys
from pathlib import Path

import api_compiler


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
    gen = next(
        p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen"
    )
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


def _shop_manifest():
    mt = _load_dependency("manifest-types")
    Column = mt.Column
    KeyConstraint = mt.KeyConstraint
    ForeignKey = mt.ForeignKey
    Node = mt.Node
    Manifest = mt.Manifest

    app_user = Node(
        unique_id="entity.shop.app_user",
        resource_type="entity",
        package="shop",
        name="app_user",
        columns=[
            Column(name="user_id", type="bigint"),
            Column(name="handle", type="string(40)"),
            Column(name="email", type="string(320)", classification="pii"),
            Column(name="is_admin", type="boolean"),
        ],
        primary_key=KeyConstraint(name="pk_app_user", columns=["user_id"]),
        unique_keys=[
            KeyConstraint(name="uq_app_user_handle", columns=["handle"]),
            KeyConstraint(name="uq_app_user_email", columns=["email"]),
        ],
    )
    price = Node(
        unique_id="entity.shop.price",
        resource_type="entity",
        package="shop",
        name="price",
        columns=[
            Column(name="product_id", type="bigint"),
            Column(name="day", type="date"),
            Column(name="amount", type="decimal(10,0)"),
        ],
        primary_key=KeyConstraint(name="pk_price", columns=["product_id", "day"]),
        foreign_keys=[
            ForeignKey(
                name="fk_price_product",
                columns=["product_id"],
                ref_unique_id="entity.shop.product",
                referenced_columns=["product_id"],
            )
        ],
    )
    product = Node(
        unique_id="entity.shop.product",
        resource_type="entity",
        package="shop",
        name="product",
        columns=[
            Column(name="product_id", type="bigint"),
            Column(name="slug", type="string(80)"),
            Column(name="name", type="string(200)"),
            Column(name="kind", type="string(20)", accepted_values=["book", "record"]),
        ],
        primary_key=KeyConstraint(name="pk_product", columns=["product_id"]),
        unique_keys=[KeyConstraint(name="uq_product_slug", columns=["slug"])],
    )
    return Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.app_user": app_user,
            "entity.shop.price": price,
            "entity.shop.product": product,
        },
    )


def _section(resource):
    return {
        "current_user": {"entity": "ref('app_user')"},
        "resources": [resource],
    }


def _triples(result):
    return [
        (field(i, "code"), field(i, "pointer"), field(i, "message"))
        for i in field(result, "issues")
    ]


def test_unsupported_operations_owner_and_owner_access_are_e409():
    manifest = _shop_manifest()

    first = api_compiler.compile_api(
        _section(
            {
                "entity": "ref('product')",
                "path": "/products",
                "access": "public",
                "operations": {
                    "list": {},
                    "create": {"columns": ["colour"]},
                    "update": {"columns": ["name"]},
                    "delete": {},
                },
            }
        ),
        manifest,
        "shop",
    )
    issues = _triples(first)
    expected = {
        ("E409", "/api/resources/0/operations/create", "create is not supported yet"),
        ("E409", "/api/resources/0/operations/update", "update is not supported yet"),
        ("E409", "/api/resources/0/operations/delete", "delete is not supported yet"),
    }
    e409 = [t for t in issues if t[0] == "E409"]
    assert len(e409) == 3, issues
    assert set(e409) == expected, issues
    assert len(issues) == 3, issues
    assert field(first, "api") is None

    second = api_compiler.compile_api(
        _section(
            {
                "entity": "ref('product')",
                "path": "/products",
                "access": "public",
                "owner": "product_id",
                "operations": {"list": {}},
            }
        ),
        manifest,
        "shop",
    )
    issues2 = _triples(second)
    assert ("E409", "/api/resources/0/owner", "owner is not supported yet") in issues2, issues2
    assert field(second, "api") is None

    third = api_compiler.compile_api(
        _section(
            {
                "entity": "ref('product')",
                "path": "/products",
                "access": "owner",
                "operations": {"list": {}},
            }
        ),
        manifest,
        "shop",
    )
    issues3 = _triples(third)
    assert (
        "E409",
        "/api/resources/0/access",
        "access: owner is not supported yet",
    ) in issues3, issues3
    assert field(third, "api") is None