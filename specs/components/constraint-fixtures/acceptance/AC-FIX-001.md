# AC-FIX-001

Covers: R-FIX-001
Kind: generated-test

The manifest `M` (`manifest-types`, project_name "shop") has entity nodes `customer` (unique id `entity.shop.customer`, schema `core`, columns `id` integer and `email` string) and `orders` (`entity.shop.orders`, schema `core`, columns `id` integer, `customer_id` integer and `amount` decimal(12,2)).

```gherkin
Given a project directory holding fixtures/z.yml with "version: 1" and fixtures [{name: z1, insert: {customer: [{id: 1, email: "a@b.c"}]}, expect: accepted}], fixtures/sub/a.yaml with fixtures [{name: a1, setup: [z1], insert: {core.Orders: [{ID: 1, customer_id: 99, amount: 5}, {id: 2, customer_id: null, amount: 1.5}]}, expect: caught, constraint: fk_orders_customer, description: Orphan}] and fixtures/notes.txt holding "not yaml: ["
When load_fixtures(dir, ["fixtures", "missing"], M) is called
Then it returns two fixtures, a1 then z1; a1 has path "fixtures/sub/a.yaml", description "Orphan", setup ["z1"], inserts [{"unique_id": "entity.shop.orders", "rows": [{"id": 1, "customer_id": 99, "amount": 5}, {"id": 2, "customer_id": None, "amount": 1.5}]}], expect "caught" and constraint "fk_orders_customer"; z1 has description "", setup [] and constraint None

Given an empty project directory
When load_fixtures(dir, ["fixtures"], M) is called
Then it returns []
```
