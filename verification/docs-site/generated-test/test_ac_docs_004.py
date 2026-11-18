# hotdocs-criterion: sha256:4983e2aba612ef0bd0d717ea1c5608187aabcc925896defdd3dc59552ce15ae6
import importlib.util
import json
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


def _load_manifest_types():
    gen = next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable):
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


def _node(name, columns, primary_key, foreign_keys, checks):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": checks,
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict():
    customer = _node(
        "customer",
        [_column("id", "bigint", False), _column("name", "text", True)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
        [],
    )
    orders = _node(
        "orders",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("amount", "decimal(12,2)", True),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.shop.customer",
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        [{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }


ENFORCEMENT = {
    "entity.shop.orders": {
        "pk_orders": "native",
        "fk_orders_customer": "test",
        "ck_orders_1": "native",
    }
}


def _plan():
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000001",
        },
        "steps": [
            {
                "index": 0,
                "kind": "create_table",
                "unique_id": "entity.shop.orders",
                "relation_key": "core.orders",
                "classification": "additive",
                "description": "create table core.orders",
                "sql": "create table core.orders (id bigint not null)",
            }
        ],
        "enforcement": json.loads(json.dumps(ENFORCEMENT)),
    }


def _strip_tags(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", text)).strip()


def _static_rows(html):
    body = re.sub(r"<script\b[^>]*>.*?</script>", "", html, flags=re.S | re.I)
    body = re.sub(r"<style\b[^>]*>.*?</style>", "", body, flags=re.S | re.I)
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", body, flags=re.S | re.I)
    return [_strip_tags(r) for r in rows]


def _cells_rows(html):
    body = re.sub(r"<script\b[^>]*>.*?</script>", "", html, flags=re.S | re.I)
    body = re.sub(r"<style\b[^>]*>.*?</style>", "", body, flags=re.S | re.I)
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", body, flags=re.S | re.I)
    out = []
    for r in rows:
        cells = re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", r, flags=re.S | re.I)
        out.append([_strip_tags(c) for c in cells])
    return out


def _rows_with(html, name):
    return [cells for cells in _cells_rows(html) if name in cells]


def test_ac_docs_004_constraints_with_plan(tmp_path):
    mt = _load_manifest_types()
    manifest = mt.manifest_from_dict(_manifest_dict())
    plan = _plan()
    out_dir = tmp_path / "docs"
    out_dir.mkdir()

    written = docs_site.generate(manifest, str(out_dir), plan=plan)
    written_list = [str(p) for p in written]
    assert any(Path(p).name == "index.html" for p in written_list)

    html = (out_dir / "index.html").read_text(encoding="utf-8")

    # #tab-changes is present with a plan
    assert re.search(r"id\s*=\s*[\"']tab-changes[\"']", html), "missing #tab-changes"

    # the embedded plan
    m = re.search(
        r"<script\b[^>]*id\s*=\s*[\"']dmt-data[\"'][^>]*>(.*?)</script>",
        html,
        flags=re.S | re.I,
    )
    assert m, "missing #dmt-data script"
    data = json.loads(m.group(1))
    embedded = data["plan"]
    assert embedded is not None
    assert embedded["enforcement"] == ENFORCEMENT
    assert len(embedded["steps"]) == 1
    assert embedded["steps"][0]["unique_id"] == "entity.shop.orders"
    assert embedded["steps"][0]["kind"] == "create_table"

    # constraint rows
    pk_rows = _rows_with(html, "pk_orders")
    assert pk_rows, "no constraint row for pk_orders"
    assert any("native" in cells for cells in pk_rows), pk_rows

    fk_rows = _rows_with(html, "fk_orders_customer")
    assert fk_rows, "no constraint row for fk_orders_customer"
    assert any(
        "test" in cells and any("customer" in c and c != "fk_orders_customer" for c in cells)
        for cells in fk_rows
    ), fk_rows

    ck_rows = _rows_with(html, "ck_orders_1")
    assert ck_rows, "no constraint row for ck_orders_1"
    assert any("native" in cells for cells in ck_rows), ck_rows