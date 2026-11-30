# AC-DOCS-012

Covers: R-DOCS-006
Kind: generated-test

The manifest (manifest-types, project_name "shop") has entities `customer` (schema core, subject area sales, tags [pii], columns `id` bigint primary key, `email` string not null, `name` string), `orders` (schema core, subject area sales, columns `id` bigint primary key, `customer_id` bigint not null with foreign key `fk_orders_customer` to customer [id], `amount` decimal(12,2)), `payment` (schema sales, columns `id` bigint primary key, `order_id` bigint not null with foreign key `fk_payment_orders` to orders [id]) and `country` (schema ref, columns `code` string(2) primary key, `label` string); unique ids are `entity.shop.<name>`. `generate(manifest, <tmp>/docs)` writes the page and the browser fixture opens `<tmp>/docs/index.html` at 1280 by 800. A node is `css=.dmt-node[data-id="<unique id>"]`.

```gherkin
Given that page opened
When `role=button name="Dictionary"` is clicked
Then `css=#tab-dictionary` is visible and `css=#tab-diagram` is not visible
When "email" is filled into `css=#dmt-dictionary-filter`
Then the visible rows of `css=#dmt-dictionary-body tr` are exactly one, whose text contains "entity.shop.customer" and "email"
When `role=button name="Diagram"` is clicked and then `role=button name="Export SVG"` is clicked
Then downloads() is one file named erd.svg whose text starts with "<svg xmlns=\"http://www.w3.org/2000/svg\"" and contains 4 occurrences of "class=\"dmt-node" and 2 of "class=\"dmt-edge"
And console_errors() and dialogs() are []
```
