# AC-DOCS-009

Covers: R-DOCS-006
Kind: generated-test

The manifest (manifest-types, project_name "shop") has entities `customer` (schema core, subject area sales, tags [pii], columns `id` bigint primary key, `email` string not null, `name` string), `orders` (schema core, subject area sales, columns `id` bigint primary key, `customer_id` bigint not null with foreign key `fk_orders_customer` to customer [id], `amount` decimal(12,2)), `payment` (schema sales, columns `id` bigint primary key, `order_id` bigint not null with foreign key `fk_payment_orders` to orders [id]) and `country` (schema ref, columns `code` string(2) primary key, `label` string); unique ids are `entity.shop.<name>`. `generate(manifest, <tmp>/docs)` writes the page and the browser fixture opens `<tmp>/docs/index.html` at 1280 by 800. A node is `css=.dmt-node[data-id="<unique id>"]`.

```gherkin
Given that page opened
When "cust" is filled into `css=#dmt-search`
Then `css=#dmt-results .dmt-result` texts are ["customer", "orders customer_id"] (a name match scores above a column match, and the column is shown in `<small>`)
When the first of them is clicked
Then `css=#dmt-detail h2` text is "customer", url() ends with "#focus=entity.shop.customer&hops=1&q=cust", and the data-id attributes of `css=.dmt-node.dmt-highlight` are exactly entity.shop.customer and entity.shop.orders
When the page presses "Escape" after `css=.dmt-counts` is clicked
Then `css=.dmt-node.dmt-highlight` count is 0, `css=#dmt-search` value is "" and `css=#dmt-results .dmt-result` count is 0
And console_errors() is []
```
