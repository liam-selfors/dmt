# hotdocs-criterion: sha256:cae89f0fa8b1ced5baa373ee5cb36db97fc1125461bd2ced519fd39441b3adfd
import html
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import docs_site


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(uid, name, columns, primary_key, foreign_keys, checks):
    return {
        "unique_id": uid, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": "sales", "tags": [], "owner": None,
        "meta": {}, "columns": columns, "primary_key": primary_key,
        "unique_keys": [], "foreign_keys": foreign_keys, "checks": checks,
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    mt = _manifest_types()
    customer = _node(
        "entity.shop.customer", "customer",
        [_column("id", "bigint", False), _column("name", "string", True)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [], [],
    )
    orders = _node(
        "entity.shop.orders", "orders",
        [_column("id", "bigint", False), _column("customer_id", "bigint", False),
         _column("amount", "decimal(12,2)", True)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [{"name": "fk_orders_customer", "columns": ["customer_id"],
          "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
          "on_delete": "no_action", "on_update": "no_action",
          "cardinality": "many_to_one", "optional": False, "enforcement": "auto"}],
        [{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    d = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "inv-1"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders},
    }
    return mt.manifest_from_dict(d)


def _plan():
    return {
        "steps": [
            {"kind": "create_table", "unique_id": "entity.shop.orders",
             "relation_key": "core.orders", "classification": "additive",
             "description": "create table core.orders",
             "sql": "create table core.orders (id bigint not null)"},
        ],
        "enforcement": {
            "entity.shop.orders": {
                "pk_orders": "native",
                "fk_orders_customer": "test",
                "ck_orders_1": "native",
            }
        },
    }


def _cells(row_html):
    return [html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
            for c in re.findall(r"<td[^>]*>(.*?)</td>", row_html, re.S)]


def test_ac_docs_004_constraints_with_plan(tmp_path):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    plan = _plan()
    paths = docs_site.generate(_manifest(), str(out_dir), plan=plan)
    assert any(os.path.basename(str(p)) == "index.html" for p in paths)

    page = (out_dir / "index.html").read_text(encoding="utf-8")

    # Changes tab present with a plan
    assert ('id="tab-changes"' in page) or ('data-tab="tab-changes"' in page)
    assert 'data-tab="tab-changes"' in page
    assert 'id="tab-changes"' in page

    # Embedded plan
    m = re.search(r'<script type="application/json" id="dmt-data">(.*?)</script>', page, re.S)
    assert m is not None
    data = json.loads(m.group(1))
    assert data["plan"] is not None
    assert data["plan"]["enforcement"] == plan["enforcement"]
    assert len(data["plan"]["steps"]) == 1

    # Constraint rows
    idx = page.find('id="dmt-constraints"')
    assert idx >= 0
    tb_start = page.find("<tbody", idx)
    tb_end = page.find("</tbody>", tb_start)
    assert tb_start >= 0 and tb_end > tb_start
    tbody = page[tb_start:tb_end]
    rows = [_cells(r) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", tbody, re.S)]

    expected_orders = [
        ["entity.shop.orders", "pk_orders", "primary_key", "id", "", "native"],
        ["entity.shop.orders", "fk_orders_customer", "foreign_key", "customer_id",
         "entity.shop.customer", "test"],
        ["entity.shop.orders", "ck_orders_1", "check", "amount >= 0", "", "native"],
    ]
    for exp in expected_orders:
        assert exp in rows, (exp, rows)

    orders_rows = [r for r in rows if r and r[0] == "entity.shop.orders"]
    assert orders_rows == expected_orders

    customer_rows = [r for r in rows if r and r[0] == "entity.shop.customer"]
    assert customer_rows == [
        ["entity.shop.customer", "pk_customer", "primary_key", "id", "", "-"],
    ]
    # entities by sorted unique id
    assert rows.index(customer_rows[0]) < rows.index(orders_rows[0])