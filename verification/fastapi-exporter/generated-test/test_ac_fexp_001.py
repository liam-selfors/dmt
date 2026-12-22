# hotdocs-criterion: sha256:05bf54937980268391bec66a616c829cd499ff310760cd0e4a2ea664282ad6b1
import importlib
import importlib.util
import os
import sys
from pathlib import Path

import fastapi_exporter


EXPECTED_NAMES = [
    "__init__.py",
    "app.py",
    "models.py",
    "resources.py",
    "routes.py",
    "runtime.py",
    "tables.py",
]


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
        p for p in Path(fastapi_exporter.__file__).resolve().parents if p.name == "gen"
    )


def load_dependency(slug):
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


def _column(name, type_text, nullable):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _build_manifest(manifest_types, api_types):
    endpoint = api_types.Endpoint(
        name="list_product",
        kind="list",
        method="get",
        path="/products",
        access="public",
        entity="entity.shop.product",
        columns=["product_id", "slug"],
        parent=None,
    )
    api = api_types.Api(
        title="shop",
        missing={"entity.shop.product": "unknown_product"},
        endpoints=[endpoint],
    )
    api_dict = api_types.api_to_dict(api)

    node = {
        "unique_id": "entity.shop.product",
        "resource_type": "entity",
        "package": "shop",
        "name": "product",
        "database": None,
        "schema": "main",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("product_id", "bigint", False),
            _column("slug", "string(80)", True),
        ],
        "primary_key": {
            "name": "pk_product",
            "columns": ["product_id"],
            "enforcement": "auto",
        },
        "unique_keys": [
            {
                "name": "uq_product_slug",
                "columns": ["slug"],
                "enforcement": "auto",
            }
        ],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/product.yml",
    }
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.product": node},
        "api": api_dict,
    }
    return manifest_types.manifest_from_dict(d)


def test_ac_fexp_001_export_twice_writes_package_that_serves_products(tmp_path):
    manifest_types = load_dependency("manifest-types")
    api_types = load_dependency("api-types")
    dialect_core = load_dependency("dialect-core")

    manifest = _build_manifest(manifest_types, api_types)
    dialect = dialect_core.BaseDialect()

    first = fastapi_exporter.export(manifest, dialect)
    second = fastapi_exporter.export(manifest, dialect)

    assert first == second
    assert list(first.keys()) == EXPECTED_NAMES
    for name, text in first.items():
        assert text.startswith(fastapi_exporter.FIRST_LINE), name
        compile(text, name, "exec")
        assert "import dmt" not in text, name

    package_dir = tmp_path / "shop_api"
    package_dir.mkdir()
    for name, text in first.items():
        with open(package_dir / name, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)

    # Run the dialect's DDL on a DuckDB file.
    import duckdb

    db_path = tmp_path / "shop.duckdb"
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.product"]
    ddl_dialect = dialect_core.BaseDialect()
    bound = ddl_dialect.bind(manifest)
    if bound is not None:
        ddl_dialect = bound
    resolved = dialect_core.resolve_enforcement(node, ddl_dialect.capabilities)
    modes = field(resolved, "modes")
    statements = ddl_dialect.create_table(node, modes)
    con = duckdb.connect(str(db_path))
    try:
        for sql in statements:
            con.execute(sql)
    finally:
        con.close()

    from fastapi.testclient import TestClient

    for key in list(sys.modules):
        if key == "shop_api" or key.startswith("shop_api."):
            del sys.modules[key]
    sys.path.insert(0, str(tmp_path))
    importlib.invalidate_caches()
    app = None
    try:
        shop_api = importlib.import_module("shop_api")
        app = shop_api.create_app("duckdb:///" + str(db_path))
        with TestClient(app) as client:
            response = client.get("/products")
        assert response.status_code == 200, response.text
        assert response.json() == []
    finally:
        if app is not None:
            engine = getattr(app.state, "engine", None)
            if engine is not None:
                engine.dispose()
        if sys.path and sys.path[0] == str(tmp_path):
            sys.path.pop(0)
        elif str(tmp_path) in sys.path:
            sys.path.remove(str(tmp_path))
        for key in list(sys.modules):
            if key == "shop_api" or key.startswith("shop_api."):
                del sys.modules[key]