# AC-DOCS-008

Covers: R-DOCS-006
Kind: generated-test

The manifest (manifest-types, project_name "shop") has entities `customer` (schema core, subject area sales, tags [pii], columns `id` bigint primary key, `email` string not null, `name` string), `orders` (schema core, subject area sales, columns `id` bigint primary key, `customer_id` bigint not null with foreign key `fk_orders_customer` to customer [id], `amount` decimal(12,2)), `payment` (schema sales, columns `id` bigint primary key, `order_id` bigint not null with foreign key `fk_payment_orders` to orders [id]) and `country` (schema ref, columns `code` string(2) primary key, `label` string); unique ids are `entity.shop.<name>`. `generate(manifest, <tmp>/docs)` writes the page and the browser fixture opens `<tmp>/docs/index.html` at 1280 by 800. A node is `css=.dmt-node[data-id="<unique id>"]`.

```gherkin
Given that page opened
When nothing else is done
Then console_errors() and blocked_requests() are []
And `css=.dmt-counts` text is "4 entities, 0 sources, 2 relationships"
And `css=#dmt-erd` box width is at least 400 and height at least 300
And `css=#dmt-erd .dmt-node` count is 4, `css=#dmt-erd .dmt-edge` count is 2, and `css=.dmt-minimap rect` count is 5 (four nodes and the view rectangle)
And the box of each of the 4 `css=#dmt-erd .dmt-node` elements (`nth(i).box()`) and the box of `css=.dmt-minimap` lie inside the box of `css=#dmt-erd` (x ≥ host x, y ≥ host y, x + width ≤ host x + host width, y + height ≤ host y + host height, each within 1 pixel)
When set_size(1000, 700) is called
Then the same five boxes lie inside the new box of `css=#dmt-erd`
And with column mode keys (the initial mode) `css=.dmt-node[data-id="entity.shop.customer"] .dmt-col` count is 1
```
