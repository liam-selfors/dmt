# hotdocs-criterion: sha256:ecc865c48ea2e66f2f01ba7f9121d0a5f89f51e9fdc3deaf6fbc64008b6d6256
import importlib
import importlib.util
import sys
import types
from pathlib import Path

import pytest
import sqlalchemy
from fastapi import Header
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

import fastapi_routes


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _add(seen, p):
    try:
        p = Path(p).resolve()
    except (OSError, RuntimeError):
        return
    if p.is_dir() and p not in seen:
        seen.append(p)


def gen_dirs():
    seen = []
    starts = [Path(fastapi_routes.__file__).resolve(), Path.cwd().resolve()]
    for entry in sys.path:
        if entry:
            try:
                starts.append(Path(entry).resolve())
            except (OSError, RuntimeError):
                pass
    for start in starts:
        chain = [start] + list(start.parents)
        for p in chain:
            if p.name == "gen":
                _add(seen, p)
            _add(seen, p / "gen")
    return seen


def dep_path(slug):
    module_name = slug.replace("-", "_")
    for g in gen_dirs():
        base = g / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _find_loaded(module_name):
    # A copy the component under test already loaded (shared classes).
    mod = sys.modules.get(module_name)
    if isinstance(mod, types.ModuleType) and getattr(mod, "__file__", None):
        return mod
    # Walk module attributes reachable from fastapi_routes.
    stack = [fastapi_routes]
    visited = set()
    while stack:
        m = stack.pop()
        if id(m) in visited:
            continue
        visited.add(id(m))
        for value in list(vars(m).values()):
            if isinstance(value, types.ModuleType):
                if getattr(value, "__name__", None) == module_name:
                    return value
                f = getattr(value, "__file__", None)
                if f and "site-packages" not in f and "lib/python" not in f:
                    stack.append(value)
    return None


def load_dep(slug):
    module_name = slug.replace("-", "_")
    found = _find_loaded(module_name)
    path = dep_path(slug)
    if found is not None:
        return found
    if path is None:
        pytest.fail(
            "dependency " + slug + " not found; searched "
            + repr([str(g) for g in gen_dirs()])
        )
    return load_module(str(path), module_name)


HANDLERS_MODULE = "frte001_handlers"


def build_manifest_and_api(mt, at):
    app_user = mt.Node(
        unique_id="entity.shop.app_user", resource_type="entity", package="shop",
        name="app_user", schema="main",
        columns=[
            mt.Column(name="user_id", type="bigint", nullable=False),
            mt.Column(name="handle", type="string(40)", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_app_user", columns=["user_id"]),
        original_file_path="models/app_user.yml",
    )
    product = mt.Node(
        unique_id="entity.shop.product", resource_type="entity", package="shop",
        name="product", schema="main",
        columns=[
            mt.Column(name="product_id", type="bigint", nullable=False),
            mt.Column(name="slug", type="string(80)", nullable=False),
            mt.Column(name="name", type="string(200)", nullable=False),
            mt.Column(name="kind", type="string(20)", nullable=True),
        ],
        primary_key=mt.KeyConstraint(name="pk_product", columns=["product_id"]),
        unique_keys=[mt.KeyConstraint(name="uq_product_slug", columns=["slug"])],
        original_file_path="models/product.yml",
    )
    price = mt.Node(
        unique_id="entity.shop.price", resource_type="entity", package="shop",
        name="price", schema="main",
        columns=[
            mt.Column(name="product_id", type="bigint", nullable=False),
            mt.Column(name="day", type="date", nullable=False),
            mt.Column(name="amount", type="decimal(10,0)", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_price", columns=["product_id", "day"]),
        foreign_keys=[mt.ForeignKey(
            name="fk_price_product", columns=["product_id"],
            ref_unique_id="entity.shop.product", referenced_columns=["product_id"],
        )],
        original_file_path="models/price.yml",
    )

    shapes = [
        at.Shape(name="Top", fields=[
            at.Field(name="slug", type="string(80)"),
            at.Field(name="rank", type="integer"),
        ]),
        at.Shape(name="OrderIn", fields=[
            at.Field(name="slug", type="string(80)"),
            at.Field(name="quantity", type="integer"),
        ]),
        at.Shape(name="Placed", fields=[
            at.Field(name="order_id", type="integer"),
        ]),
    ]

    endpoints = [
        at.Endpoint(
            name="about", kind="bound", method="get", path="/about",
            access="public", handler=HANDLERS_MODULE + ":about",
        ),
        at.Endpoint(
            name="top", kind="bound", method="get", path="/products/top",
            access="public", handler=HANDLERS_MODULE + ":top",
            response={"shape": "Top", "list": False},
        ),
        at.Endpoint(
            name="get_product", kind="get", method="get",
            path="/products/{product_slug}",
            lookups=[at.Lookup(
                entity="entity.shop.product", missing="unknown_product",
                columns=[{"column": "slug", "param": "product_slug"}],
            )],
            access="public", entity="entity.shop.product",
            columns=["slug", "name", "kind"],
        ),
        at.Endpoint(
            name="order", kind="bound", method="post", path="/orders",
            access="public", handler=HANDLERS_MODULE + ":order",
            body="OrderIn",
            query=[at.Field(name="copies", type="integer")],
            response={"shape": "Placed", "list": False},
            status=201,
            refusals={"sold_out": 409, "gone": 410},
        ),
    ]

    api = at.Api(
        title="Shop",
        user={"entity": "entity.shop.app_user", "key": "user_id"},
        max_body_bytes=50,
        missing={
            "entity.shop.app_user": "unknown_user",
            "entity.shop.product": "unknown_product",
            "entity.shop.price": "unknown_price",
        },
        shapes=shapes,
        endpoints=endpoints,
    )

    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.app_user": app_user,
            "entity.shop.product": product,
            "entity.shop.price": price,
        },
        api=at.api_to_dict(api),
    )
    return api, manifest


def current_user(x_user: str = Header(default=None)):
    if x_user is None or x_user == "":
        return None
    return int(x_user)


@pytest.fixture
def shop(tmp_path):
    api_types = load_dep("api-types")
    manifest_types = load_dep("manifest-types")
    fastapi_models = load_dep("fastapi-models")
    fastapi_runtime = load_dep("fastapi-runtime")
    dialect_core = load_dep("dialect-core")

    api, manifest = build_manifest_and_api(manifest_types, api_types)
    dialect = dialect_core.BaseDialect()

    pkg_parent = tmp_path / "pkgs"
    pkg = pkg_parent / "shop"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "runtime.py").write_text(fastapi_runtime.runtime_source())
    (pkg / "models.py").write_text(fastapi_models.models_source(api, manifest))
    (pkg / "tables.py").write_text(fastapi_models.tables_source(api, manifest, dialect))
    (pkg / "resources.py").write_text(fastapi_routes.resources_source(api, manifest))
    (pkg / "routes.py").write_text(fastapi_routes.routes_source(api, manifest))
    (pkg / "app.py").write_text(fastapi_routes.app_source(api, manifest))

    handlers_dir = tmp_path / "handlers"
    handlers_dir.mkdir()
    src = (
        "def about(ctx):\n"
        "    return None\n"
        "\n"
        "def top(ctx):\n"
        "    return " + repr({"slug": "fan", "rank": 1}) + "\n"
        "\n"
        "def order(ctx):\n"
        "    return " + repr({"order_id": 1}) + "\n"
    )
    (handlers_dir / (HANDLERS_MODULE + ".py")).write_text(src)

    def purge():
        for name in list(sys.modules):
            mod = sys.modules.get(name)
            if name == "shop" or name.startswith("shop.") or name == HANDLERS_MODULE:
                sys.modules.pop(name, None)
                continue
            f = getattr(mod, "__file__", None)
            if f:
                try:
                    Path(f).resolve().relative_to(tmp_path.resolve())
                except (ValueError, OSError):
                    continue
                sys.modules.pop(name, None)

    purge()
    added = [str(pkg_parent), str(handlers_dir), str(pkg)]
    for p in added:
        sys.path.insert(0, p)
    importlib.invalidate_caches()
    try:
        app_module = importlib.import_module("shop.app")
        yield app_module
    finally:
        for p in added:
            while p in sys.path:
                sys.path.remove(p)
        purge()


EXPECTED_ROUTES = [
    ("/about", {"GET"}, "about", "about"),
    ("/products/top", {"GET"}, "top", "top"),
    ("/products/{product_slug}", {"GET"}, "get_product", "get_product"),
    ("/orders", {"POST"}, "order", "order"),
]


def api_routes(app):
    return [
        (r.path, set(r.methods), r.name, r.operation_id)
        for r in app.routes
        if isinstance(r, APIRoute)
    ]


def body_of_51_bytes():
    data = b'{"slug": "' + b"a" * 39 + b'"}'
    assert len(data) == 51
    return data


def exercise_common(app, db_path):
    assert app.title == "Shop"
    assert api_routes(app) == EXPECTED_ROUTES
    assert isinstance(app.state.engine, sqlalchemy.engine.Engine)
    # Nothing connected yet: DuckDB creates the file on first connection.
    assert not db_path.exists()

    with TestClient(app) as client:
        r = client.get("/about")
        assert r.status_code == 204
        assert r.content == b""

        r = client.get("/products/top")
        assert r.status_code == 200
        assert r.json() == {"slug": "fan", "rank": 1}

        r = client.post(
            "/orders",
            content=body_of_51_bytes(),
            headers={"content-type": "application/json"},
        )
        assert r.status_code == 413


def test_create_app_routes_docs_and_runtime(shop, tmp_path):
    db1 = tmp_path / "shop1.duckdb"
    db2 = tmp_path / "shop2.duckdb"

    app1 = shop.create_app("duckdb:///" + str(db1), current_user=current_user, docs=False)
    try:
        exercise_common(app1, db1)
        with TestClient(app1) as client:
            assert client.get("/docs").status_code == 404
            assert client.get("/openapi.json").status_code == 404
    finally:
        app1.state.engine.dispose()

    app2 = shop.create_app("duckdb:///" + str(db2), current_user=current_user, docs=True)
    try:
        exercise_common(app2, db2)
        with TestClient(app2) as client:
            r = client.get("/openapi.json")
            assert r.status_code == 200
            doc = r.json()
    finally:
        app2.state.engine.dispose()

    paths = doc["paths"]
    op_ids = []
    for path_item in paths.values():
        for op in path_item.values():
            if isinstance(op, dict) and "operationId" in op:
                op_ids.append(op["operationId"])
    for name in ["about", "top", "get_product", "order"]:
        assert name in op_ids

    order_op = paths["/orders"]["post"]
    assert order_op["operationId"] == "order"
    assert "requestBody" in order_op
    assert order_op["requestBody"].get("content")

    query_names = [
        p["name"] for p in order_op.get("parameters", []) if p.get("in") == "query"
    ]
    assert "copies" in query_names

    responses = order_op["responses"]
    assert "201" in responses
    schema_201 = responses["201"]["content"]["application/json"]["schema"]
    assert schema_201

    assert "409" in responses
    assert "410" in responses
    assert "sold_out" in responses["409"]["description"]
    assert "gone" in responses["410"]["description"]