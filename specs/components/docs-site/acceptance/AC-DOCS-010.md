# AC-DOCS-010

Covers: R-DOCS-006
Kind: generated-test

The manifest (manifest-types, project_name "shop") has entities `customer` (schema core, subject area sales, tags [pii], columns `id` bigint primary key, `email` string not null, `name` string), `orders` (schema core, subject area sales, columns `id` bigint primary key, `customer_id` bigint not null with foreign key `fk_orders_customer` to customer [id], `amount` decimal(12,2)), `payment` (schema sales, columns `id` bigint primary key, `order_id` bigint not null with foreign key `fk_payment_orders` to orders [id]) and `country` (schema ref, columns `code` string(2) primary key, `label` string); unique ids are `entity.shop.<name>`. `generate(manifest, <tmp>/docs)` writes the page and the browser fixture opens `<tmp>/docs/index.html` at 1280 by 800. A node is `css=.dmt-node[data-id="<unique id>"]`.

```gherkin
Given that page opened
When the customer node is clicked
Then `css=#dmt-detail h2` text is "customer" and `css=#dmt-detail` contains the text "fk_orders_customer ← orders (-)", and the box of `css=#dmt-detail table.dmt-cols` has x + width at most the x + width of `css=#dmt-detail`'s box
When the payment node is clicked with modifiers ("Shift",)
Then the data-id attributes of `css=.dmt-node.dmt-highlight`, in document order, are entity.shop.customer, entity.shop.orders, entity.shop.payment, and url() ends with "#path=entity.shop.customer,entity.shop.orders,entity.shop.payment"
And console_errors() is []
```
