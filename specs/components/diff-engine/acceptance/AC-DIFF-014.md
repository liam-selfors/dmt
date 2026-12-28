# AC-DIFF-014

Covers: R-DIFF-008
Kind: generated-test

```gherkin
Given desired entity orders with foreign key fk_orders_customer [customer_id] to customer [id] of mode test, and a catalog whose core.orders holds a matching foreign key "orders_customer_id_fkey" and a foreign key "stray_fk" [region_id] to core.region [id] that no desired foreign key matches
When diff is called with the fake dialect (testing.md, name duckdb) whose capabilities set drop_constraint false
Then there are exactly two drop_constraint changes, for "orders_customer_id_fkey" and "stray_fk", no add_constraint, and no warning
And when core.orders also holds a check "ck_orders_amount" "amount > 0" that the desired check ck_orders_amount "amount > 0" of mode test matches by name, that check has no change and the warnings are exactly ["keeping check ck_orders_amount on core.orders: the model sets its enforcement to test, but duckdb can't drop it without rebuilding the table, so the database still enforces it"]
And when diff is called with the same inputs and a dialect whose capabilities set drop_constraint true, there are drop_constraint changes for both "orders_customer_id_fkey" and "stray_fk"
```
