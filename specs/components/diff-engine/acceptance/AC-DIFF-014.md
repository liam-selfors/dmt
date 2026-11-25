# AC-DIFF-014

Covers: R-DIFF-008
Kind: generated-test

```gherkin
Given desired entity orders with foreign key fk_orders_customer [customer_id] to customer [id] of mode test, and a catalog whose core.orders holds a matching foreign key "orders_customer_id_fkey" and a foreign key "stray_fk" [region_id] to core.region [id] that no desired foreign key matches
When diff is called with a dialect whose capabilities set drop_constraint false
Then there is exactly one drop_constraint change, for "stray_fk", and no add_constraint
And when diff is called with the same inputs and a dialect whose capabilities set drop_constraint true, there are drop_constraint changes for both "orders_customer_id_fkey" and "stray_fk"
```
