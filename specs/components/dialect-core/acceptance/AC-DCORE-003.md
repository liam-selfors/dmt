# AC-DCORE-003

Covers: R-DCORE-003
Kind: generated-test

```gherkin
Given a node "orders" with columns status (accepted_values ["new", "it's"]), qty (accepted_values [1, 2.5]), flag (accepted_values [true]) and note (accepted_values null)
When accepted_value_checks is called
Then it returns checks ck_orders_status_values "status IN ('new', 'it''s')", ck_orders_qty_values "qty IN (1, 2.5)" and ck_orders_flag_values "flag IN (TRUE)"
```
