# hotdocs-criterion: sha256:b63377c0a9ef680aab1360154bf0eead2f79c2ef0d0192116508a36298c65d80
import importlib.util
import json
import re
import sys
from html.parser import HTMLParser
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


def _manifest_types():
    gen = next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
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


def _node(uid, name, columns, primary_key, foreign_keys, checks):
    return {
        "unique_id": uid,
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


def _manifest():
    mt = _manifest_types()
    customer = _node(
        "entity.shop.customer",
        "customer",
        [_column("id", "bigint", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
        [],
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("amount", "decimal(10,2)", True),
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
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "inv-1",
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
    return mt.manifest_from_dict(d)


class _RowParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag == "td" and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag == "td" and self._cell is not None:
            self._row.append("".join(self._cell))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _constraint_rows(text):
    i = text.find('id="dmt-constraints"')
    assert i >= 0, "no #dmt-constraints in index.html"
    start = text.find("<tbody", i)
    assert start >= 0
    end = text.find("</tbody>", start)
    assert end >= 0
    parser = _RowParser()
    parser.feed(text[start:end + len("</tbody>")])
    parser.close()
    return parser.rows


def _embedded_data(text):
    m = re.search(
        r'<script type="application/json" id="dmt-data">(.*?)</script>',
        text,
        re.S,
    )
    assert m is not None, "no #dmt-data script"
    return json.loads(m.group(1))


def test_ac_docs_004_constraints_with_plan_modes(tmp_path):
    manifest = _manifest()
    plan = {
        "steps": [
            {
                "kind": "create_table",
                "unique_id": "entity.shop.orders",
                "relation_key": "core.orders",
                "classification": "additive",
                "description": "create table core.orders",
                "sql": "CREATE TABLE core.orders (id BIGINT NOT NULL)",
            }
        ],
        "enforcement": {
            "entity.shop.orders": {
                "pk_orders": "native",
                "fk_orders_customer": "test",
                "ck_orders_1": "native",
            }
        },
    }
    out_dir = tmp_path / "docs"
    result = docs_site.generate(manifest, str(out_dir), plan=plan)
    index_path = out_dir / "index.html"
    assert str(index_path) in [str(p) for p in result]
    assert index_path.is_file()
    text = index_path.read_text(encoding="utf-8")

    # Changes tab present
    assert 'id="tab-changes"' in text
    assert 'data-tab="tab-changes"' in text

    # Embedded plan
    data = _embedded_data(text)
    assert data["plan"] == plan

    # Constraint rows
    rows = _constraint_rows(text)
    assert rows == [
        ["entity.shop.customer", "pk_customer", "primary_key", "id", "", "-"],
        ["entity.shop.orders", "pk_orders", "primary_key", "id", "", "native"],
        [
            "entity.shop.orders",
            "fk_orders_customer",
            "foreign_key",
            "customer_id",
            "entity.shop.customer",
            "test",
        ],
        ["entity.shop.orders", "ck_orders_1", "check", "amount >= 0", "", "native"],
    ]