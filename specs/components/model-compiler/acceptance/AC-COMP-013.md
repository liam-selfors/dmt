# AC-COMP-013

Covers: R-COMP-013
Kind: generated-test

```gherkin
Given orders with two foreign keys to customer (columns billing_id and shipping_id, billing_id nullable false and shipping_id nullable) and customer_profile whose primary key customer_id references ref("customer")
When compile_documents runs
Then the orders keys are named fk_orders_customer and fk_orders_customer_2 with optional false then true, both many_to_one;
  customer_profile foreign key cardinality is one_to_one
```
