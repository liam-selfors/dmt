# AC-DOCS-013

Covers: R-DOCS-006
Kind: generated-test

The manifest (manifest-types, project_name "shop") has entities `customer` (schema core, subject area sales, tags [pii], columns `id` bigint primary key, `email` string not null, `name` string), `orders` (schema core, subject area sales, columns `id` bigint primary key, `customer_id` bigint not null with foreign key `fk_orders_customer` to customer [id], `amount` decimal(12,2)), `payment` (schema sales, columns `id` bigint primary key, `order_id` bigint not null with foreign key `fk_payment_orders` to orders [id]) and `country` (schema ref, columns `code` string(2) primary key, `label` string); unique ids are `entity.shop.<name>`. `generate(manifest, <tmp>/docs)` writes the page and the browser fixture opens `<tmp>/docs/index.html` at 1280 by 800. A node is `css=.dmt-node[data-id="<unique id>"]`.

```gherkin
Given that manifest and a plan {"steps": [{"index": 1, "kind": "add_column", "classification": "additive", "unique_id": "entity.shop.orders", "relation_key": "core.orders", "description": "add column core.orders.note", "sql": ["ALTER TABLE core.orders ADD COLUMN note VARCHAR"]}], "enforcement": {"entity.shop.orders": {"fk_orders_customer": "test"}}, "summary": {"additive": 1, "safe": 0, "destructive": 0}, "warnings": []}, passed to generate as plan, and the page opened
When `role=button name="Changes"` is clicked
Then `css=#dmt-changes-body tr` count is 1 and its text contains "add column core.orders.note"
When `role=button name="Diagram"` is clicked and the checkbox `css=#dmt-filters input[data-filter="changedOnly"]` is checked
Then `css=#dmt-erd .dmt-node` count is 1, its data-id is entity.shop.orders, and its class attribute contains "chg-changed"
When it is unchecked and the customer node is clicked
Then `css=#dmt-detail` contains the text "fk_orders_customer ← orders (test)"
And console_errors() is []
```
