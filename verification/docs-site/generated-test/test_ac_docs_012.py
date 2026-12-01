# hotdocs-criterion: sha256:4036c61f7ec1b2f95d16ee1608b802268f95ff948fc3f4269a01556b556c1e74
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


def _manifest_types():
    gen = next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable=True):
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


def _pk(name, columns):
    return {"name": name, "columns": columns, "enforcement": "auto"}


def _fk(name, columns, ref, ref_cols):
    return {
        "name": name,
        "columns": columns,
        "ref_unique_id": ref,
        "referenced_columns": ref_cols,
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, schema, columns, primary_key, *, subject_area=None, tags=None, foreign_keys=None):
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
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": list(foreign_keys or []),
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest():
    mt = _manifest_types()
    nodes = {
        "entity.shop.customer": _node(
            "customer",
            "core",
            [
                _column("id", "bigint", False),
                _column("email", "string", False),
                _column("name", "string", True),
            ],
            _pk("pk_customer", ["id"]),
            subject_area="sales",
            tags=["pii"],
        ),
        "entity.shop.orders": _node(
            "orders",
            "core",
            [
                _column("id", "bigint", False),
                _column("customer_id", "bigint", False),
                _column("amount", "decimal(12,2)", True),
            ],
            _pk("pk_orders", ["id"]),
            subject_area="sales",
            foreign_keys=[_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
        ),
        "entity.shop.payment": _node(
            "payment",
            "sales",
            [
                _column("id", "bigint", False),
                _column("order_id", "bigint", False),
            ],
            _pk("pk_payment", ["id"]),
            foreign_keys=[_fk("fk_payment_orders", ["order_id"], "entity.shop.orders", ["id"])],
        ),
        "entity.shop.country": _node(
            "country",
            "ref",
            [
                _column("code", "string(2)", False),
                _column("label", "string", True),
            ],
            _pk("pk_country", ["code"]),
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


def test_ac_docs_012_dictionary_filter_and_svg_export(browser, tmp_path):
    manifest = _build_manifest()
    out_dir = tmp_path / "docs"
    docs_site.generate(manifest, str(out_dir))

    page = browser.open(out_dir / "index.html", width=1280, height=800)

    page.find(role="button", name="Dictionary").click()
    assert page.find(css="#tab-dictionary").visible() is True
    assert page.find(css="#tab-diagram").visible() is False

    page.find(css="#dmt-dictionary-filter").fill("email")
    rows = page.find(css="#dmt-dictionary-body tr")
    n = rows.count()
    assert n == 10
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
    svg_path = Path(downloads[0])
    assert svg_path.name == "erd.svg"
    text = svg_path.read_text(encoding="utf-8")
    assert text.startswith('<svg xmlns="http://www.w3.org/2000/svg"')
    assert text.count('class="dmt-node') == 4
    assert text.count('class="dmt-edge') == 2

    assert page.console_errors() == []
    assert page.dialogs() == []