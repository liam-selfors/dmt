# hotdocs-criterion: sha256:e73dc112663d29551c9d7a5e00bdc35233ed5ab55a0f284881ec2770b1ff5b91
import asyncio
import importlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

import fastapi_routes


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def gen_dir():
    for p in Path(fastapi_routes.__file__).resolve().parents:
        if p.name == "gen":
            return p
    raise AssertionError("no gen directory above fastapi_routes")


def dep(slug):
    name = slug.replace("-", "_")
    base = gen_dir() / slug
    path = base / (name + ".py")
    if not path.is_file():
        path = base / name / "__init__.py"
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(path, name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def mentions(value, text):
    if isinstance(value, str):
        return value == text
    if isinstance(value, dict):
        return any(mentions(k, text) or mentions(v, text) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(mentions(v, text) for v in value)
    return False


def has_code(response, code):
    try:
        return mentions(response.json(), code)
    except Exception:
        return code in response.text


class Answer:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self.content = body
        self.text = body.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content)


def asgi_call(app, method, url, json_body=None, headers=None):
    parts = urlsplit(url)
    hdrs = [(b"host", b"testserver")]
    body = b""
    if json_body is not None:
        body = json.dumps(json_body).encode("utf-8")
        hdrs.append((b"content-type", b"application/json"))
        hdrs.append((b"content-length", str(len(body)).encode("ascii")))
    for k, v in (headers or {}).items():
        hdrs.append((k.lower().encode("latin-1"), v.encode("latin-1")))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": parts.path,
        "raw_path": parts.path.encode("ascii"),
        "query_string": parts.query.encode("ascii"),
        "root_path": "",
        "headers": hdrs,
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
        "state": {},
    }

    async def main():
        done = asyncio.Event()
        sent = {"body": False}
        status = {"code": None}
        chunks = []

        async def receive():
            if not sent["body"]:
                sent["body"] = True
                return {"type": "http.request", "body": body, "more_body": False}
            await done.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                if not message.get("more_body", False):
                    done.set()

        try:
            await app(scope, receive, send)
        finally:
            done.set()
        return Answer(status["code"], b"".join(chunks))

    return asyncio.run(main())


def col(name, type_, nullable=True):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def node(name, columns, primary_key, unique_keys=None, foreign_keys=None):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
            "name": name, "database": None, "schema": "main", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": columns, "primary_key": primary_key,
            "unique_keys": unique_keys or [], "foreign_keys": foreign_keys or [],
            "checks": [], "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
            "original_file_path": "models/" + name + ".yml"}


def fld(name, type_=None, shape=None, required=True, nullable=False):
    return {"name": name, "type": type_, "shape": shape, "list": False,
            "nullable": nullable, "required": required, "accepted_values": None,
            "min": None, "max": None}


HANDLERS = "frte003_handlers"


def build_api_dict():
    product_lookup = {"entity": "entity.shop.product", "missing": "unknown_product",
                      "columns": [{"column": "slug", "param": "product_slug"}]}
    order = {"name": "order", "kind": "bound", "method": "post",
             "path": "/products/{product_slug}/orders", "lookups": [product_lookup],
             "access": "signed_in", "guard": None, "entity": None, "columns": [],
             "filters": [], "sort": [], "page_size": 50, "parent": None,
             "handler": HANDLERS + ":order", "lock": "entity.shop.product",
             "body": "OrderIn",
             "query": [fld("dry", "boolean", required=False), fld("n", "integer", required=False)],
             "response": {"shape": "Seen", "list": True}, "status": 201, "refusals": {}}
    peek = {"name": "peek", "kind": "bound", "method": "get",
            "path": "/products/{product_slug}/peek", "lookups": [dict(product_lookup)],
            "access": "signed_in", "guard": None, "entity": None, "columns": [],
            "filters": [], "sort": [], "page_size": 50, "parent": None,
            "handler": HANDLERS + ":peek", "lock": None, "body": None, "query": [],
            "response": {"shape": "Seen", "list": False}, "status": 200, "refusals": {}}
    return {"title": "shop", "user": {"entity": "entity.shop.app_user", "key": "user_id"},
            "max_body_bytes": 1048576,
            "missing": {"entity.shop.app_user": "unknown_user",
                        "entity.shop.product": "unknown_product",
                        "entity.shop.price": "unknown_price"},
            "shapes": [
                {"name": "OrderIn", "fields": [fld("class", "integer"),
                                               fld("note", "string(100)", required=False)]},
                {"name": "Seen", "fields": [fld("body", "json", nullable=True),
                                            fld("query", "json", nullable=True),
                                            fld("product", "string(200)", nullable=True),
                                            fld("user", "string(40)", nullable=True)]},
            ],
            "endpoints": [order, peek]}


def build_manifest_dict(manifest_types, api_dict):
    nodes = {
        "entity.shop.app_user": node(
            "app_user", [col("user_id", "bigint", False), col("handle", "string(40)")],
            {"name": "pk_app_user", "columns": ["user_id"], "enforcement": "auto"}),
        "entity.shop.product": node(
            "product", [col("product_id", "bigint", False), col("slug", "string(80)", False),
                        col("name", "string(200)", False), col("kind", "string(20)", True)],
            {"name": "pk_product", "columns": ["product_id"], "enforcement": "auto"},
            unique_keys=[{"name": "uk_product_slug", "columns": ["slug"], "enforcement": "auto"}]),
        "entity.shop.price": node(
            "price", [col("product_id", "bigint", False), col("day", "date", False),
                      col("amount", "decimal(10,0)", True)],
            {"name": "pk_price", "columns": ["product_id", "day"], "enforcement": "auto"},
            foreign_keys=[{"name": "fk_price_product", "columns": ["product_id"],
                           "ref_unique_id": "entity.shop.product",
                           "referenced_columns": ["product_id"], "on_delete": "no_action",
                           "on_update": "no_action", "cardinality": "many_to_one",
                           "optional": False, "enforcement": "auto"}]),
    }
    return {"metadata": manifest_types.new_metadata(), "project_name": "shop",
            "target_name": "dev", "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": nodes, "api": api_dict}


def create_database(db_path):
    import sqlalchemy
    engine = sqlalchemy.create_engine("duckdb:///" + str(db_path))
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "CREATE TABLE app_user (user_id BIGINT PRIMARY KEY, handle VARCHAR(40))")
            conn.exec_driver_sql(
                "CREATE TABLE product (product_id BIGINT PRIMARY KEY, "
                "slug VARCHAR(80) NOT NULL UNIQUE, name VARCHAR(200) NOT NULL, kind VARCHAR(20))")
            conn.exec_driver_sql(
                "CREATE TABLE price (product_id BIGINT NOT NULL REFERENCES product (product_id), "
                "day DATE NOT NULL, amount DECIMAL(10,0), PRIMARY KEY (product_id, day))")
            conn.exec_driver_sql("INSERT INTO app_user VALUES (1, 'ada')")
            conn.exec_driver_sql("INSERT INTO product VALUES (1, 'atlas', 'Atlas Lamp', 'lamp')")
    finally:
        engine.dispose()


def handler_source(log_path):
    return (
        "import json\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "\n"
        "def _seen(route, ctx):\n"
        "    path = ctx.path\n"
        "    product = path['product'] if 'product' in path else path['entity.shop.product']\n"
        "    user = None if ctx.user is None else ctx.user['handle']\n"
        "    query = dict(ctx.query)\n"
        "    entry = {'route': route, 'body': ctx.body, 'body_is_dict': type(ctx.body) is dict,\n"
        "             'query': query, 'product': product['name'], 'user': user}\n"
        "    with open(LOG, 'a') as f:\n"
        "        f.write(json.dumps(entry) + '\\n')\n"
        "    return {'body': ctx.body, 'query': query, 'product': product['name'], 'user': user}\n"
        "\n"
        "def order(ctx):\n"
        "    return [_seen('order', ctx)]\n"
        "\n"
        "def peek(ctx):\n"
        "    return _seen('peek', ctx)\n"
    )


def make_current_user():
    from fastapi import Header

    def current_user(x_user: Optional[str] = Header(default=None)):
        return int(x_user) if x_user is not None else None

    return current_user


def read_log(log_path):
    if not log_path.is_file():
        return []
    return [json.loads(line) for line in log_path.read_text().splitlines() if line.strip()]


GENERATED = ("models", "tables", "runtime", "routes", "resources", "app")


def purge(pkg_dir):
    for name in list(sys.modules):
        mod = sys.modules.get(name)
        if name == "shop" or name.startswith("shop.") or name == HANDLERS:
            del sys.modules[name]
            continue
        f = getattr(mod, "__file__", None)
        if f and name in GENERATED and Path(f).resolve().parent == pkg_dir.resolve():
            del sys.modules[name]


def test_ac_frte_003_route_dependencies_params_body_and_route(tmp_path, monkeypatch):
    api_types = dep("api-types")
    manifest_types = dep("manifest-types")
    fastapi_models = dep("fastapi-models")
    fastapi_runtime = dep("fastapi-runtime")
    dialect_core = dep("dialect-core")

    api_dict = build_api_dict()
    api = api_types.api_from_dict(api_dict)
    manifest = manifest_types.manifest_from_dict(
        build_manifest_dict(manifest_types, api_types.api_to_dict(api)))

    root = tmp_path / "pkgroot"
    pkg_dir = root / "shop"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "__init__.py").write_text("")
    (pkg_dir / "models.py").write_text(fastapi_models.models_source(api, manifest))
    (pkg_dir / "tables.py").write_text(
        fastapi_models.tables_source(api, manifest, dialect_core.BaseDialect()))
    (pkg_dir / "runtime.py").write_text(fastapi_runtime.runtime_source())
    (pkg_dir / "resources.py").write_text(fastapi_routes.resources_source(api, manifest))
    (pkg_dir / "routes.py").write_text(fastapi_routes.routes_source(api, manifest))
    (pkg_dir / "app.py").write_text(fastapi_routes.app_source(api, manifest))

    handlers_dir = tmp_path / "handlers"
    handlers_dir.mkdir()
    log_path = tmp_path / "handler_log.jsonl"
    (handlers_dir / (HANDLERS + ".py")).write_text(handler_source(log_path))

    db_path = tmp_path / "shop.duckdb"
    create_database(db_path)

    purge(pkg_dir)
    monkeypatch.syspath_prepend(str(handlers_dir))
    monkeypatch.syspath_prepend(str(root))
    sys.path.append(str(pkg_dir))
    importlib.invalidate_caches()

    app = None
    try:
        app_mod = importlib.import_module("shop.app")

        runtime_file = (pkg_dir / "runtime.py").resolve()
        seen_routes = []

        def wrap(orig):
            def run(self, route, *args, **kwargs):
                seen_routes.append(route)
                return orig(self, route, *args, **kwargs)
            return run

        patched = set()
        for mod in list(sys.modules.values()):
            f = getattr(mod, "__file__", None)
            if f and Path(f).resolve() == runtime_file and hasattr(mod, "Runtime"):
                cls = mod.Runtime
                if id(cls) in patched:
                    continue
                patched.add(id(cls))
                monkeypatch.setattr(cls, "run", wrap(cls.run))
        assert patched, "the generated runtime module was not imported"

        app = app_mod.create_app("duckdb:///" + str(db_path), current_user=make_current_user())

        r = asgi_call(app, "POST", "/products/atlas/orders?n=2", json_body={"class": 3},
                      headers={"X-User": "1"})
        assert r.status_code == 201, r.text
        answer = r.json()
        assert isinstance(answer, list) and len(answer) == 1
        assert field(answer[0], "product") == "Atlas Lamp"

        entries = [e for e in read_log(log_path) if e["route"] == "order"]
        assert len(entries) == 1
        saw = entries[0]
        assert saw["body"] == {"class": 3}
        assert saw["body_is_dict"] is True
        assert saw["query"] == {"n": 2}
        assert saw["product"] == "Atlas Lamp"
        assert saw["user"] == "ada"

        r = asgi_call(app, "POST", "/products/atlas/orders?n=x", json_body={"class": 3})
        assert r.status_code == 401, r.text
        assert has_code(r, "not_signed_in"), r.text

        r = asgi_call(app, "POST", "/products/atlas/orders?n=x", json_body={"class": 3},
                      headers={"X-User": "1"})
        assert r.status_code == 422, r.text
        assert has_code(r, "invalid_field"), r.text

        r = asgi_call(app, "POST", "/products/none/orders?n=2", json_body={"class": 3},
                      headers={"X-User": "1"})
        assert r.status_code == 404, r.text

        r = asgi_call(app, "GET", "/products/atlas/peek", headers={"X-User": "1"})
        assert r.status_code == 200, r.text
        assert field(r.json(), "body") is None
        peeks = [e for e in read_log(log_path) if e["route"] == "peek"]
        assert len(peeks) == 1
        assert peeks[0]["body"] is None

        by_name = {}
        for route in seen_routes:
            by_name[field(route, "name")] = route
        assert "order" in by_name and "peek" in by_name
        assert field(by_name["order"], "write") is True
        assert field(by_name["order"], "lock") == "product"
        assert field(by_name["peek"], "write") is False
    finally:
        if app is not None:
            app.state.engine.dispose()
        if str(pkg_dir) in sys.path:
            sys.path.remove(str(pkg_dir))
        purge(pkg_dir)