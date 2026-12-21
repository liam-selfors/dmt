# AC-LINT-006

Covers: R-LINT-005
Kind: generated-test

The manifest has one entity `orders` (unique id `entity.shop.orders`, a description, columns `id` bigint, `number` string and `customer_id` bigint) with primary key `pk_orders` [`id`], unique key `uq_orders_number` [`number`], foreign key `fk_orders_customer` [`customer_id`] to `entity.shop.customer` (`id` bigint, primary key `pk_customer`, a description) and check `ck_orders_1`. `F` is three objects whose `constraint` attributes are `"FK_ORDERS_CUSTOMER"`, `None` and `"ck_orders_1"`.

```gherkin
Given that manifest and F
When lint is called with config None and fixtures F
Then there is no require-fixture finding
When lint is called with config {"rules": {"require-fixture": "warn"}} and fixtures F
Then the require-fixture findings are exactly, in this order, (warn, entity.shop.customer, column None, "constraint pk_customer of entity customer has no fixture"), (warn, entity.shop.orders, column None, "constraint pk_orders of entity orders has no fixture") and (warn, entity.shop.orders, column None, "constraint uq_orders_number of entity orders has no fixture")
When lint is called with config {"rules": {"require-fixture": "error"}} and fixtures None
Then entity.shop.orders has 4 require-fixture findings, with severity error, for pk_orders, uq_orders_number, fk_orders_customer and ck_orders_1 in that order
And rules() ends with ("require-owner", "off"), ("require-fixture", "off")
```
