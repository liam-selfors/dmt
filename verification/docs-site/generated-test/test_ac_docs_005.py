# hotdocs-criterion: sha256:56c578a66ba6d87b42498a58338b7e153cd2ff5b8131ad23cf643f7adf48bb2c
import docs_site


def col(name, type_, nullable, description="", classification=None):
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


def key(name, columns):
    return {"name": name, "columns": list(columns), "enforcement": "auto"}


def node(unique_id, resource_type, name, schema, columns, *, source_name=None,
         tags=None, subject_area=None, primary_key=None, unique_keys=None,
         foreign_keys=None, checks=None):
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
        "original_file_path": "models/" + name + ".yml",
    }


def make_manifest():
    customer = node(
        "entity.shop.customer", "entity", "customer", "core",
        [
            col("id", "bigint", False),
            col("email", "varchar(320)", True,
                description='a "quoted" note', classification="pii"),
        ],
        tags=["pii"],
        subject_area="crm",
        primary_key=key("pk_customer", ["id"]),
        unique_keys=[key("uk_customer_email", ["email"])],
    )
    orders = node(
        "entity.shop.orders", "entity", "orders", "core",
        [
            col("id", "bigint", False),
            col("customer_id", "bigint", False),
            col("amount", "decimal(10,2)", True),
        ],
        primary_key=key("pk_orders", ["id"]),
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
        checks=[{"name": "ck_orders_1", "expression": "amount >= 0",
                 "enforcement": "auto"}],
    )
    regions = node(
        "source.shop.erp.regions", "source", "regions", "erp",
        [col("region_id", "bigint", False)],
        source_name="erp",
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


def read_index(out_dir):
    with open(out_dir / "index.html", encoding="utf-8") as fh:
        return fh.read()


EXPECTED_NO_PLAN = [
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


def test_markup_without_plan(tmp_path):
    out_dir = tmp_path / "docs"
    docs_site.generate(make_manifest(), str(out_dir))
    html_text = read_index(out_dir)
    for fragment in EXPECTED_NO_PLAN:
        assert fragment in html_text, fragment
    idx = html_text.find("<script")
    before = html_text if idx < 0 else html_text[:idx]
    assert 'data-filter="changedOnly"' not in before
    assert 'id="tab-changes"' not in before
    assert 'data-tab="tab-changes"' not in before


def test_markup_with_plan(tmp_path):
    out_dir = tmp_path / "docs"
    plan = {
        "steps": [{
            "classification": "additive",
            "description": "create orders",
            "sql": 'CREATE TABLE "orders" (id bigint)',
        }],
        "enforcement": {"entity.shop.orders": {"fk_orders_customer": "test"}},
    }
    docs_site.generate(make_manifest(), str(out_dir), plan=plan)
    html_text = read_index(out_dir)
    assert (
        '<tbody id="dmt-changes-body"><tr><td>1</td><td>additive</td>'
        '<td>create orders</td><td><pre>CREATE TABLE &quot;orders&quot; (id bigint)</pre>'
        '</td></tr></tbody>'
    ) in html_text
    assert 'data-filter="changedOnly"' in html_text
    assert (
        '<tr><td>entity.shop.orders</td><td>fk_orders_customer</td><td>foreign_key</td>'
        '<td>customer_id</td><td>entity.shop.customer</td><td>test</td></tr>'
    ) in html_text
    assert (
        '<tr><td>entity.shop.orders</td><td>pk_orders</td><td>primary_key</td>'
        '<td>id</td><td></td><td>-</td></tr>'
    ) in html_text