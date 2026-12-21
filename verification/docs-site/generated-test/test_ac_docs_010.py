# hotdocs-criterion: sha256:c7199324b052f35a9a53552a8ad24d617d29081a1c3826e38897dc0ec16766b8
import importlib.util
import sys
from pathlib import Path

import docs_site


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(path, module_name)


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


def _node(name, schema, columns, pk_col, subject_area=None, tags=None, fks=None):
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
        "primary_key": {"name": "pk_" + name, "columns": [pk_col], "enforcement": "auto"},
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
    mt = _load_dep("manifest-types")
    nodes = {
        "entity.shop.customer": _node(
            "customer",
            "core",
            [
                _column("id", "bigint", False),
                _column("email", "string", False),
                _column("name", "string", True),
            ],
            "id",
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
            "id",
            subject_area="sales",
            fks=[_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
        ),
        "entity.shop.payment": _node(
            "payment",
            "sales",
            [
                _column("id", "bigint", False),
                _column("order_id", "bigint", False),
            ],
            "id",
            fks=[_fk("fk_payment_orders", ["order_id"], "entity.shop.orders", ["id"])],
        ),
        "entity.shop.country": _node(
            "country",
            "ref",
            [
                _column("code", "string(2)", False),
                _column("label", "string", True),
            ],
            "code",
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


def test_ac_docs_010_detail_panel_and_shift_click_path(tmp_path, browser):
    out_dir = tmp_path / "docs"
    docs_site.generate(_manifest(), str(out_dir))
    page = browser.open(out_dir / "index.html", width=1280, height=800)

    page.find(css='.dmt-node[data-id="entity.shop.customer"]').click()

    assert page.find(css="#dmt-detail h2").text() == "customer"
    detail = page.find(css="#dmt-detail")
    assert "fk_orders_customer ← orders (-)" in detail.text()
    dbox = detail.box()
    assert dbox["width"] == 360
    tbox = page.find(css="#dmt-detail table.dmt-cols").box()
    assert tbox["x"] + tbox["width"] <= dbox["x"] + dbox["width"]

    ths = page.find(css="#dmt-detail table.dmt-cols th")
    assert ths.count() == 5
    assert ths.texts() == ["column", "type", "nullable", "keys", "classification"]
    for i in range(5):
        assert ths.nth(i).style("white-space") == "nowrap"

    td0 = page.find(css="#dmt-detail table.dmt-cols td").nth(0)
    assert td0.style("overflow-wrap") == "anywhere"
    assert td0.style("font-size") == "12px"

    page.find(css='.dmt-node[data-id="entity.shop.payment"]').click(modifiers=("Shift",))

    hl = page.find(css=".dmt-node.dmt-highlight")
    n = hl.count()
    ids = [hl.nth(i).attribute("data-id") for i in range(n)]
    assert ids == ["entity.shop.customer", "entity.shop.orders", "entity.shop.payment"]
    assert page.url().endswith(
        "#path=entity.shop.customer,entity.shop.orders,entity.shop.payment"
    )
    assert page.console_errors() == []