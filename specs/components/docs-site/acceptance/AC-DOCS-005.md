# AC-DOCS-005

Covers: R-DOCS-005
Kind: generated-test

The manifest is a plain dict `{"metadata": {...}, "project_name": "shop", "target_name": "dev", "nodes": {...}}`; nodes, columns and keys are plain dicts. Entities: `entity.shop.customer` (schema core, tags ["pii"], subject_area "crm"; columns id bigint nullable false, email varchar(320) nullable true classification "pii" description `a "quoted" note`; primary_key pk_customer (id); unique_keys [uk_customer_email (email)]) and `entity.shop.orders` (schema core; columns id bigint nullable false, customer_id bigint nullable false, amount decimal(10,2) nullable true; primary_key pk_orders (id); foreign_keys [fk_orders_customer (customer_id) → ref_unique_id entity.shop.customer, referenced_columns (id)]; checks [ck_orders_1 expression "amount >= 0"]). Source: `source.shop.erp.regions` (resource_type source, schema erp, columns region_id bigint nullable false). Package "shop" throughout.

```gherkin
Given that manifest and no plan
When generate(manifest, <tmp>/docs) is called
Then index.html contains each of:
  '<span class="dmt-counts">2 entities, 1 sources, 1 relationships</span>'
  '<div class="dmt-filter-group" data-filter-group="tags"><h3>Tag</h3><label><input type="checkbox" data-filter="tags" value="pii"> pii</label></div>'
  '<label><input type="checkbox" data-filter="schemas" value="erp"> erp</label>'
  '<label><input type="checkbox" data-filter="subjectAreas" value="crm"> crm</label>'
  '<label><input type="checkbox" data-filter="packages" value="shop"> shop</label>'
  '<button class="dmt-tab-header active" data-tab="tab-diagram">Diagram</button><button class="dmt-tab-header" data-tab="tab-dictionary">Dictionary</button>'
  '<tr><td>entity.shop.customer</td><td>id</td><td>bigint</td><td>no</td><td>PK</td><td></td><td></td></tr>'
  '<tr><td>entity.shop.customer</td><td>email</td><td>varchar(320)</td><td>yes</td><td>UK</td><td>pii</td><td>a &quot;quoted&quot; note</td></tr>'
  '<tr><td>entity.shop.orders</td><td>customer_id</td><td>bigint</td><td>no</td><td>FK</td><td></td><td></td></tr>'
  '<tr><td>entity.shop.customer</td><td>pk_customer</td><td>primary_key</td><td>id</td><td></td><td>-</td></tr>'
  '<tr><td>entity.shop.customer</td><td>uk_customer_email</td><td>unique</td><td>email</td><td></td><td>-</td></tr>'
  '<tr><td>entity.shop.orders</td><td>fk_orders_customer</td><td>foreign_key</td><td>customer_id</td><td>entity.shop.customer</td><td>-</td></tr>'
  '<tr><td>entity.shop.orders</td><td>ck_orders_1</td><td>check</td><td>amount &gt;= 0</td><td></td><td>-</td></tr>'
And the markup before the first '<script' in index.html does not contain 'data-filter="changedOnly"', 'id="tab-changes"' or 'data-tab="tab-changes"' (the embedded scripts may mention them)

Given the same manifest and plan {"steps": [{"classification": "additive", "description": "create orders", "sql": "CREATE TABLE \"orders\" (id bigint)"}], "enforcement": {"entity.shop.orders": {"fk_orders_customer": "test"}}}
When generate is called with that plan
Then index.html contains '<tbody id="dmt-changes-body"><tr><td>1</td><td>additive</td><td>create orders</td><td><pre>CREATE TABLE &quot;orders&quot; (id bigint)</pre></td></tr></tbody>', 'data-filter="changedOnly"', the foreign key row ending '<td>entity.shop.customer</td><td>test</td></tr>', and the pk_orders row ending '<td></td><td>-</td></tr>'
```
