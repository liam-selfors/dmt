# AC-CTASK-011

Covers: R-CTASK-008
Kind: generated-test

The project is a minimal project "shop" with a duckdb profile and `models/shop.yml` holding entities `customer` (description, column `id` bigint, primary key) and `orders` (description, columns `id` bigint, primary key, and `customer_id` bigint, `references: "ref('customer')"`), so the compiled constraints are `pk_customer`, `pk_orders` and `fk_orders_customer`. Its `dmt_project.yml` also has `lint: {rules: {require-fixture: warn}}`, and `fixtures/orders.yml` holds version 1 and one fixture `orphan_order` inserting `{id: 1, customer_id: 99}` into `orders`, with `expect: caught` and `constraint: fk_orders_customer`.

```gherkin
Given that project
When main(["lint", "--project-dir", dir, "--profiles-dir", dir]) runs
Then it returns 0, prints a require-fixture line for pk_customer and for pk_orders, and none for fk_orders_customer
When fixtures/orders.yml is changed to "version: 2\nfixtures: []" and main runs again
Then it returns 3 and stderr contains "fixtures/orders.yml: version must be 1"
```
