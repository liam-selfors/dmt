# hotdocs-criterion: sha256:5e0d8841d350c068a50856cbe743e440bfddb2a03c43bbb14189bcc2453c6e18
"""AC-DOCS-005: index.html carries the server-rendered counts, filters, tabs,
dictionary, constraints and (with a plan) changes markup."""

import docs_site


def _column(name, type_, nullable, classification=None, description=""):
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


def _node(unique_id, resource_type, name, schema, **extra):
    node = {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }
    node.update(extra)
    return node


def _manifest():
    customer = _node(
        "entity.shop.customer",
        "entity",
        "customer",
        "core",
        tags=["pii"],
        subject_area="crm",
        columns=[
            _column("id", "bigint", False),
            _column(
                "email",
                "varchar(320)",
                True,
                classification="pii",
                description='a "quoted" note',
            ),
        ],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        unique_keys=[
            {"name": "uk_customer_email", "columns": ["email"], "enforcement": "auto"}
        ],
    )
    orders = _node(
        "entity.shop.orders",
        "entity",
        "orders",
        "core",
        columns=[
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("amount", "decimal(10,2)", True),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[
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
        checks=[
            {"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}
        ],
    )
    regions = _node(
        "source.shop.erp.regions",
        "source",
        "regions",
        "erp",
        source_name="erp",
        columns=[_column("region_id", "bigint", False)],
    )
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "source.shop.erp.regions": regions,
        },
    }


def _read_index(out_dir):
    return (out_dir / "index.html").read_text(encoding="utf-8")


def test_index_markup_without_plan(tmp_path):
    out_dir = tmp_path / "docs"
    docs_site.generate(_manifest(), str(out_dir))
    html = _read_index(out_dir)

    expected = [
        '<span class="dmt-counts">2 entities, 1 sources, 1 relationships</span>',
        '<div class="dmt-filter-group" data-filter-group="tags"><h3>Tag</h3><label><input type="checkbox" data-filter="tags" value="pii"> pii</label></div>',
        '<label><input type="checkbox" data-filter="schemas" value="erp"> erp</label>',
        '<label><input type="checkbox" data-filter="subjectAreas" value="crm"> crm</label>',
        '<label><input type="checkbox" data-filter="packages" value="shop"> shop</label>',
        '<button class="dmt-tab-header active" data-tab="tab-diagram">Diagram</button><button class="dmt-tab-header" data-tab="tab-dictionary">Dictionary</button>',
        "<tr><td>entity.shop.customer</td><td>id</td><td>bigint</td><td>no</td><td>PK</td><td></td><td></td></tr>",
        "<tr><td>entity.shop.customer</td><td>email</td><td>varchar(320)</td><td>yes</td><td>UK</td><td>pii</td><td>a &quot;quoted&quot; note</td></tr>",
        "<tr><td>entity.shop.orders</td><td>customer_id</td><td>bigint</td><td>no</td><td>FK</td><td></td><td></td></tr>",
        "<tr><td>entity.shop.customer</td><td>pk_customer</td><td>primary_key</td><td>id</td><td></td><td>-</td></tr>",
        "<tr><td>entity.shop.customer</td><td>uk_customer_email</td><td>unique</td><td>email</td><td></td><td>-</td></tr>",
        "<tr><td>entity.shop.orders</td><td>fk_orders_customer</td><td>foreign_key</td><td>customer_id</td><td>entity.shop.customer</td><td>-</td></tr>",
        "<tr><td>entity.shop.orders</td><td>ck_orders_1</td><td>check</td><td>amount &gt;= 0</td><td></td><td>-</td></tr>",
    ]
    for fragment in expected:
        assert fragment in html, "missing from index.html: " + fragment

    script_at = html.find("<script")
    markup = html if script_at < 0 else html[:script_at]
    for absent in ('data-filter="changedOnly"', 'id="tab-changes"', 'data-tab="tab-changes"'):
        assert absent not in markup, "unexpected without a plan: " + absent


def test_index_markup_with_plan(tmp_path):
    plan = {
        "steps": [
            {
                "classification": "additive",
                "description": "create orders",
                "sql": 'CREATE TABLE "orders" (id bigint)',
            }
        ],
        "enforcement": {"entity.shop.orders": {"fk_orders_customer": "test"}},
    }
    out_dir = tmp_path / "docs"
    docs_site.generate(_manifest(), str(out_dir), plan=plan)
    html = _read_index(out_dir)

    changes = (
        '<tbody id="dmt-changes-body"><tr><td>1</td><td>additive</td>'
        "<td>create orders</td><td><pre>CREATE TABLE &quot;orders&quot; (id bigint)</pre></td></tr></tbody>"
    )
    assert changes in html
    assert 'data-filter="changedOnly"' in html

    fk_row = (
        "<tr><td>entity.shop.orders</td><td>fk_orders_customer</td><td>foreign_key</td>"
        "<td>customer_id</td><td>entity.shop.customer</td><td>test</td></tr>"
    )
    assert fk_row in html

    pk_row = (
        "<tr><td>entity.shop.orders</td><td>pk_orders</td><td>primary_key</td>"
        "<td>id</td><td></td><td>-</td></tr>"
    )
    assert pk_row in html