# hotdocs-criterion: sha256:ecd377ce48d34e3182f6191143330a46b292b66506111cf911936fbb988471c6
import os

import docs_site


def _column(name, type_, nullable, description="", classification=None):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": description,
        "classification": classification,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, name, schema, columns, source_name=None,
          subject_area=None, tags=None, primary_key=None, unique_keys=None,
          foreign_keys=None, checks=None, path="models/shop.yml"):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": source_name,
        "description": "",
        "subject_area": subject_area,
        "tags": list(tags or []),
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": list(unique_keys or []),
        "foreign_keys": list(foreign_keys or []),
        "checks": list(checks or []),
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def _manifest():
    customer = _node(
        "entity.shop.customer",
        "entity",
        "customer",
        "core",
        [
            _column("id", "bigint", False),
            _column("email", "varchar(320)", True,
                    description='a "quoted" note', classification="pii"),
        ],
        subject_area="crm",
        tags=["pii"],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        unique_keys=[{"name": "uk_customer_email", "columns": ["email"], "enforcement": "auto"}],
    )
    orders = _node(
        "entity.shop.orders",
        "entity",
        "orders",
        "core",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("amount", "decimal(10,2)", True),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        checks=[{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    regions = _node(
        "source.shop.erp.regions",
        "source",
        "regions",
        "erp",
        [_column("region_id", "bigint", False)],
        source_name="erp",
        path="models/sources.yml",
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
            "source.shop.erp.regions": regions,
        },
    }


def _read_index(out_dir):
    with open(os.path.join(out_dir, "index.html"), encoding="utf-8") as fh:
        return fh.read()


def test_ac_docs_005_without_plan(tmp_path):
    out_dir = str(tmp_path / "docs")
    docs_site.generate(_manifest(), out_dir)
    page = _read_index(out_dir)

    expected = [
        '<span class="dmt-counts">2 entities, 1 sources, 1 relationships</span>',
        '<div class="dmt-filter-group" data-filter-group="tags"><h3>Tag</h3><label><input type="checkbox" data-filter="tags" value="pii"> pii</label></div>',
        '<label><input type="checkbox" data-filter="schemas" value="erp"> erp</label>',
        '<label><input type="checkbox" data-filter="subjectAreas" value="crm"> crm</label>',
        '<label><input type="checkbox" data-filter="packages" value="shop"> shop</label>',
        '<button class="dmt-tab-header active" data-tab="tab-diagram">Diagram</button><button class="dmt-tab-header" data-tab="tab-dictionary">Dictionary</button>',
        '<tr><td>entity.shop.customer</td><td>id</td><td>bigint</td><td>no</td><td>PK</td><td></td><td></td></tr>',
        '<tr><td>entity.shop.customer</td><td>email</td><td>varchar(320)</td><td>yes</td><td>UK</td><td>pii</td><td>a &quot;quoted&quot; note</td></tr>',
        '<tr><td>entity.shop.orders</td><td>customer_id</td><td>bigint</td><td>no</td><td>FK</td><td></td><td></td></tr>',
        '<tr><td>entity.shop.customer</td><td>pk_customer</td><td>primary_key</td><td>id</td><td></td><td>-</td></tr>',
        '<tr><td>entity.shop.customer</td><td>uk_customer_email</td><td>unique</td><td>email</td><td></td><td>-</td></tr>',
        '<tr><td>entity.shop.orders</td><td>fk_orders_customer</td><td>foreign_key</td><td>customer_id</td><td>entity.shop.customer</td><td>-</td></tr>',
        '<tr><td>entity.shop.orders</td><td>ck_orders_1</td><td>check</td><td>amount &gt;= 0</td><td></td><td>-</td></tr>',
    ]
    for fragment in expected:
        assert fragment in page, fragment

    idx = page.find("<script")
    markup = page if idx < 0 else page[:idx]
    for forbidden in ('data-filter="changedOnly"', 'id="tab-changes"', 'data-tab="tab-changes"'):
        assert forbidden not in markup, forbidden


def test_ac_docs_005_with_plan(tmp_path):
    out_dir = str(tmp_path / "docs")
    plan = {
        "steps": [{
            "classification": "additive",
            "description": "create orders",
            "sql": 'CREATE TABLE "orders" (id bigint)',
        }],
        "enforcement": {"entity.shop.orders": {"fk_orders_customer": "test"}},
    }
    docs_site.generate(_manifest(), out_dir, plan=plan)
    page = _read_index(out_dir)

    assert (
        '<tbody id="dmt-changes-body"><tr><td>1</td><td>additive</td><td>create orders</td>'
        '<td><pre>CREATE TABLE &quot;orders&quot; (id bigint)</pre></td></tr></tbody>'
    ) in page
    assert 'data-filter="changedOnly"' in page
    assert (
        '<tr><td>entity.shop.orders</td><td>fk_orders_customer</td><td>foreign_key</td>'
        '<td>customer_id</td><td>entity.shop.customer</td><td>test</td></tr>'
    ) in page
    assert (
        '<tr><td>entity.shop.orders</td><td>pk_orders</td><td>primary_key</td>'
        '<td>id</td><td></td><td>-</td></tr>'
    ) in page