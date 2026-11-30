# AC-DOCS-011

Covers: R-DOCS-006
Kind: generated-test

The manifest (manifest-types, project_name "shop") has entities `customer` (schema core, subject area sales, tags [pii], columns `id` bigint primary key, `email` string not null, `name` string), `orders` (schema core, subject area sales, columns `id` bigint primary key, `customer_id` bigint not null with foreign key `fk_orders_customer` to customer [id], `amount` decimal(12,2)), `payment` (schema sales, columns `id` bigint primary key, `order_id` bigint not null with foreign key `fk_payment_orders` to orders [id]) and `country` (schema ref, columns `code` string(2) primary key, `label` string); unique ids are `entity.shop.<name>`. `generate(manifest, <tmp>/docs)` writes the page and the browser fixture opens `<tmp>/docs/index.html` at 1280 by 800. A node is `css=.dmt-node[data-id="<unique id>"]`.

```gherkin
Given that page opened
When the checkbox `css=#dmt-filters input[data-filter="schemas"][value="sales"]` is checked
Then `css=#dmt-erd .dmt-node` count is 1, its data-id is entity.shop.payment, and `css=#dmt-erd .dmt-edge` count is 0
When it is unchecked
Then `css=#dmt-erd .dmt-node` count is 4 and `css=#dmt-erd .dmt-edge` count is 2
When `css=#dmt-column-mode` selects "all"
Then `css=#dmt-erd .dmt-col` count is 10
When it selects "none"
Then `css=#dmt-erd .dmt-col` count is 0
And console_errors() is []
```
