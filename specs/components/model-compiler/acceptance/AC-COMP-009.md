# AC-COMP-009

Covers: R-COMP-009
Kind: generated-test

```gherkin
Given customer with primary key [id], orders with column customer_id references ref("customer"), and line_item with column x references ref("pair") where pair has primary key [a, b]
When compile_documents runs
Then orders has a foreign key fk_orders_customer [customer_id] -> entity.shop.customer [id]; line_item gives E219
```
