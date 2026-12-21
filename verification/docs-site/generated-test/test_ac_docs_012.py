# hotdocs-criterion: sha256:02bf0027b951289cb5981ad47cf52b794cfd4fc1e91fbe8dbc80b3af072a0ce0
import importlib.util
import os
import sys
import time
from pathlib import Path

import docs_site


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _col(name, type_, nullable=True):
    return {
        "name": name,
        "type": type_,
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


def _pk(name, cols):
    return {"name": name, "columns": cols, "enforcement": "auto"}


def _fk(name, cols, ref, ref_cols):
    return {
        "name": name,
        "columns": cols,
        "ref_unique_id": ref,
        "referenced_columns": ref_cols,
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, schema, columns, *, subject_area=None, tags=None, pk=None, fks=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": subject_area,
        "tags": list(tags or []),
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": pk,
        "unique_keys": [],
        "foreign_keys": list(fks or []),
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    mt = _dependency("manifest-types")
    nodes = {
        "entity.shop.customer": _node(
            "customer",
            "core",
            [_col("id", "bigint", False), _col("email", "string", False), _col("name", "string")],
            subject_area="sales",
            tags=["pii"],
            pk=_pk("pk_customer", ["id"]),
        ),
        "entity.shop.orders": _node(
            "orders",
            "core",
            [
                _col("id", "bigint", False),
                _col("customer_id", "bigint", False),
                _col("amount", "decimal(12,2)"),
            ],
            subject_area="sales",
            pk=_pk("pk_orders", ["id"]),
            fks=[_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
        ),
        "entity.shop.payment": _node(
            "payment",
            "sales",
            [_col("id", "bigint", False), _col("order_id", "bigint", False)],
            pk=_pk("pk_payment", ["id"]),
            fks=[_fk("fk_payment_orders", ["order_id"], "entity.shop.orders", ["id"])],
        ),
        "entity.shop.country": _node(
            "country",
            "ref",
            [_col("code", "string(2)", False), _col("label", "string")],
            pk=_pk("pk_country", ["code"]),
        ),
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def test_ac_docs_012_dictionary_filter_and_export(browser, tmp_path):
    out_dir = tmp_path / "docs"
    docs_site.generate(_manifest(), str(out_dir))

    page = browser.open(out_dir / "index.html", width=1280, height=800)

    page.find(role="button", name="Dictionary").click()
    assert page.find(css="#tab-dictionary").visible() is True
    assert page.find(css="#tab-diagram").visible() is False

    page.find(css="#dmt-dictionary-filter").fill("email")
    rows = page.find(css="#dmt-dictionary-body tr")
    n = rows.count()
    assert n > 1
    visible_texts = []
    for i in range(n):
        row = rows.nth(i)
        if row.visible():
            visible_texts.append(row.text())
    assert len(visible_texts) == 1, visible_texts
    assert "entity.shop.customer" in visible_texts[0]
    assert "email" in visible_texts[0]

    page.find(role="button", name="Diagram").click()
    page.find(role="button", name="Export SVG").click()

    downloads = page.downloads()
    deadline = time.time() + 5
    while not downloads and time.time() < deadline:
        time.sleep(0.1)
        downloads = page.downloads()
    assert len(downloads) == 1, downloads
    path = Path(downloads[0])
    assert path.name == "erd.svg"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("<svg xmlns=\"http://www.w3.org/2000/svg\"")
    assert text.count("class=\"dmt-node") == 4
    assert text.count("class=\"dmt-edge") == 2

    assert page.console_errors() == []
    assert page.dialogs() == []