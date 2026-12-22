# hotdocs-criterion: sha256:dca7f4c64a4b9f163871f295786a4ea6ce66cd937ee9a32ac639882705f701b7
import asyncio
import importlib
import importlib.util
import json
import os
import sys
import types
from pathlib import Path
from typing import Optional

import pytest

import fastapi_routes


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _chain(path):
    try:
        p = Path(path).resolve()
    except Exception:
        return []
    return [p] + list(p.parents)


def _start_points():
    starts = []
    f = getattr(fastapi_routes, "__file__", None)
    if f:
        starts.append(f)
    for value in list(vars(fastapi_routes).values()):
        if isinstance(value, types.ModuleType):
            vf = getattr(value, "__file__", None)
            if vf:
                starts.append(vf)
    starts.append(__file__)
    starts.append(os.getcwd())
    for entry in list(sys.path):
        if entry:
            starts.append(entry)
    for mod in list(sys.modules.values()):
        mf = getattr(mod, "__file__", None)
        if mf and (os.sep + "gen" + os.sep) in mf:
            starts.append(mf)
    return starts


def _candidate_gen_dirs():
    seen = []
    for start in _start_points():
        for p in _chain(start):
            for cand in (p, p / "gen"):
                if cand.name == "gen" and cand.is_dir() and cand not in seen:
                    seen.append(cand)
    return seen


def _module_path(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def dep_path(slug):
    module_name = slug.replace("-", "_")
    for g in _candidate_gen_dirs():
        path = _module_path(g / slug, module_name)
        if path is not None:
            return path
    raise RuntimeError("dependency " + slug + " not found in any gen directory")


def dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path = dep_path(slug)
    return load_module(str(path), module_name)


def asgi_request(app, method, path, headers=None):
    """Call an ASGI app directly; returns (status, body bytes)."""
    headers = headers or {}

    async def run():
        done = asyncio.Event()
        sent = {"body": False}
        result = {"status": None, "body": b""}

        async def receive():
            if not sent["body"]:
                sent["body"] = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await done.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start":
                result["status"] = message["status"]
            elif message["type"] == "http.response.body":
                result["body"] = result["body"] + message.get("body", b"")
                if not message.get("more_body", False):
                    done.set()

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "root_path": "",
            "query_string": b"",
            "headers": [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()]
            + [(b"host", b"testserver")],
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
            "state": {},
        }
        await app(scope, receive, send)
        done.set()
        return result["status"], result["body"]

    return asyncio.run(run())


def build_api_and_manifest():
    at = dep("api-types")
    mt = dep("manifest-types")

    info_shape = at.Shape(
        name="Info",
        fields=[
            at.Field(name="settings", type="string(40)"),
            at.Field(name="slugs", type="string(80)", list=True),
        ],
    )
    buy = at.Endpoint(
        name="buy",
        kind="bound",
        method="post",
        path="/buy",
        access="signed_in",
        guard="rules:may_buy",
        handler="rules:buy",
        response={"shape": "Info", "list": False},
    )
    info = at.Endpoint(
        name="info",
        kind="bound",
        method="get",
        path="/info",
        access="public",
        handler="rules:info",
        response={"shape": "Info", "list": False},
    )
    api = at.Api(
        title="shop",
        user={"entity": "entity.shop.app_user", "key": "user_id"},
        missing={
            "entity.shop.app_user": "unknown_user",
            "entity.shop.product": "unknown_product",
            "entity.shop.price": "unknown_price",
        },
        shapes=[info_shape],
        endpoints=[buy, info],
    )

    app_user = mt.Node(
        unique_id="entity.shop.app_user",
        resource_type="entity",
        package="shop",
        name="app_user",
        schema="main",
        columns=[
            mt.Column(name="user_id", type="bigint", nullable=False),
            mt.Column(name="handle", type="string(40)"),
        ],
        primary_key=mt.KeyConstraint(name="pk_app_user", columns=["user_id"]),
        original_file_path="models/shop.yml",
    )
    product = mt.Node(
        unique_id="entity.shop.product",
        resource_type="entity",
        package="shop",
        name="product",
        schema="main",
        columns=[
            mt.Column(name="product_id", type="bigint", nullable=False),
            mt.Column(name="slug", type="string(80)", nullable=False),
            mt.Column(name="name", type="string(200)", nullable=False),
            mt.Column(name="kind", type="string(20)", nullable=True),
        ],
        primary_key=mt.KeyConstraint(name="pk_product", columns=["product_id"]),
        unique_keys=[mt.KeyConstraint(name="uq_product_slug", columns=["slug"])],
        original_file_path="models/shop.yml",
    )
    price = mt.Node(
        unique_id="entity.shop.price",
        resource_type="entity",
        package="shop",
        name="price",
        schema="main",
        columns=[
            mt.Column(name="product_id", type="bigint", nullable=False),
            mt.Column(name="day", type="date", nullable=False),
            mt.Column(name="amount", type="decimal(10,0)", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_price", columns=["product_id", "day"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_price_product",
                columns=["product_id"],
                ref_unique_id="entity.shop.product",
                referenced_columns=["product_id"],
            )
        ],
        original_file_path="models/shop.yml",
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


@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    api, manifest = build_api_and_manifest()
    fm = dep("fastapi-models")
    fr = dep("fastapi-runtime")
    dc = dep("dialect-core")
    dialect = dc.BaseDialect()

    root = tmp_path_factory.mktemp("pkg")
    pkg = root / "shop"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "runtime.py").write_text(fr.runtime_source())
    (pkg / "models.py").write_text(fm.models_source(api, manifest))
    (pkg / "tables.py").write_text(fm.tables_source(api, manifest, dialect))
    (pkg / "resources.py").write_text(fastapi_routes.resources_source(api, manifest))
    (pkg / "routes.py").write_text(fastapi_routes.routes_source(api, manifest))
    (pkg / "app.py").write_text(fastapi_routes.app_source(api, manifest))

    for name in list(sys.modules):
        if name == "shop" or name.startswith("shop."):
            del sys.modules[name]
    sys.path.insert(0, str(root))
    importlib.invalidate_caches()
    try:
        app_mod = importlib.import_module("shop.app")
        runtime_mod = importlib.import_module("shop.runtime")
        tables_mod = importlib.import_module("shop.tables")
        yield {"app": app_mod, "runtime": runtime_mod, "tables": tables_mod}
    finally:
        if str(root) in sys.path:
            sys.path.remove(str(root))
        for name in list(sys.modules):
            if name == "shop" or name.startswith("shop."):
                del sys.modules[name]


def make_current_user():
    from fastapi import Header

    def current_user(x_user: Optional[str] = Header(default=None)):
        return int(x_user) if x_user else None

    return current_user


def write_rules(directory, names):
    directory.mkdir(parents=True, exist_ok=True)
    bodies = {
        "buy": (
            "def buy(ctx):\n"
            "    return {" + repr("settings") + ": str(ctx.settings), "
            + repr("slugs") + ": []}\n"
        ),
        "may_buy": "def may_buy(ctx):\n    return None\n",
        "info": (
            "def info(ctx):\n"
            "    t = ctx.tables[" + repr("product") + "]\n"
            "    rows = ctx.connection.execute(sqlalchemy.select(t.c.slug).order_by(t.c.slug)).scalars().all()\n"
            "    return {" + repr("settings") + ": str(ctx.settings), "
            + repr("slugs") + ": list(rows)}\n"
        ),
    }
    source = "import sqlalchemy\n\n"
    for name in names:
        source = source + bodies[name] + "\n"
    (directory / "rules.py").write_text(source)


def use_rules(monkeypatch, directory, names):
    write_rules(directory, names)
    sys.modules.pop("rules", None)
    monkeypatch.syspath_prepend(str(directory))
    importlib.invalidate_caches()


def make_db(path, tables_mod, slugs):
    import sqlalchemy

    engine = sqlalchemy.create_engine("duckdb:///" + str(path))
    try:
        tables_mod.metadata.create_all(engine)
        with engine.begin() as conn:
            rows = []
            for i, slug in enumerate(slugs, start=1):
                rows.append({"product_id": i, "slug": slug, "name": "N" + slug, "kind": None})
            if rows:
                conn.execute(tables_mod.TABLES["product"].insert(), rows)
    finally:
        engine.dispose()
    return "duckdb:///" + str(path)


def test_create_app_configuration_errors(shop, tmp_path, monkeypatch):
    import fastapi

    create_app = shop["app"].create_app
    ConfigurationError = shop["runtime"].ConfigurationError
    current_user = make_current_user()
    url = make_db(tmp_path / "cfg.duckdb", shop["tables"], [])

    try:
        # Both present
        use_rules(monkeypatch, tmp_path / "r_full", ["buy", "may_buy", "info"])
        app = create_app(url, current_user=current_user)
        try:
            assert isinstance(app, fastapi.FastAPI)
        finally:
            app.state.engine.dispose()

        # Module lacking buy
        use_rules(monkeypatch, tmp_path / "r_no_buy", ["may_buy", "info"])
        with pytest.raises(ConfigurationError) as excinfo:
            create_app(url, current_user=current_user)
        message = str(excinfo.value)
        assert "buy" in message
        assert "rules:buy" in message

        # Module lacking may_buy
        use_rules(monkeypatch, tmp_path / "r_no_guard", ["buy", "info"])
        with pytest.raises(ConfigurationError) as excinfo:
            create_app(url, current_user=current_user)
        message = str(excinfo.value)
        assert "buy" in message
        assert "rules:may_buy" in message

        # Without current_user
        use_rules(monkeypatch, tmp_path / "r_full2", ["buy", "may_buy", "info"])
        with pytest.raises(ConfigurationError) as excinfo:
            create_app(url)
        assert "buy" in str(excinfo.value)
    finally:
        sys.modules.pop("rules", None)


def test_two_apps_are_independent(shop, tmp_path, monkeypatch):
    create_app = shop["app"].create_app
    current_user = make_current_user()
    url_a = make_db(tmp_path / "a.duckdb", shop["tables"], ["apple", "avocado"])
    url_b = make_db(tmp_path / "b.duckdb", shop["tables"], ["banana"])

    use_rules(monkeypatch, tmp_path / "rules_ok", ["buy", "may_buy", "info"])
    app_a = None
    app_b = None
    try:
        app_a = create_app(url_a, current_user=current_user, settings="a")
        app_b = create_app(url_b, current_user=current_user, settings="b")

        status_a, body_a = asgi_request(app_a, "get", "/info")
        status_b, body_b = asgi_request(app_b, "get", "/info")
        assert status_a == 200, body_a
        assert status_b == 200, body_b
        assert json.loads(body_a) == {"settings": "a", "slugs": ["apple", "avocado"]}
        assert json.loads(body_b) == {"settings": "b", "slugs": ["banana"]}

        # Again, after the other app ran, to show neither took over the other.
        status_a2, body_a2 = asgi_request(app_a, "get", "/info")
        assert status_a2 == 200, body_a2
        assert json.loads(body_a2) == {"settings": "a", "slugs": ["apple", "avocado"]}
    finally:
        if app_a is not None:
            app_a.state.engine.dispose()
        if app_b is not None:
            app_b.state.engine.dispose()
        sys.modules.pop("rules", None)